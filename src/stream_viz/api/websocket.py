import asyncio  # Added for create_task
import hashlib
import json
import logging
from typing import Any, Set, Dict, Coroutine

from starlette.websockets import WebSocket, WebSocketDisconnect
from perspective import Server as PerspectiveServer  # Import for type hinting

from stream_viz.core.perspective_manager import PerspectiveManager as CustomPerspectiveManager
from stream_viz.core.timeplus_handler import TimeplusHandler

logger = logging.getLogger(__name__)


def _generate_query_id(sql: str) -> str:
    """Normalize SQL and generate a SHA-256 hash as query_id."""
    normalized_sql = " ".join(sql.strip().lower().split())
    return hashlib.sha256(normalized_sql.encode()).hexdigest()


async def _send_json_response(websocket: WebSocket, message_type: str, payload: Dict[str, Any]):
    """Send a JSON response to the client."""
    try:
        await websocket.send_json({"type": message_type, "payload": payload})
    except WebSocketDisconnect:
        logger.warning(f"Attempted to send {message_type} to a disconnected client.")
    except Exception as e:
        logger.error(f"Error sending JSON response {message_type}: {e!s}", exc_info=True)


async def _handle_start_query(websocket: WebSocket, data: Dict[str, Any]):
    """Handle a 'start_query' message from the client."""
    sql = data.get("payload", {}).get("sql")
    if not sql:
        await _send_json_response(websocket, "error", {"message": "No SQL query provided in payload"})
        return

    query_id = _generate_query_id(sql)
    logger.info(f"Received start_query for SQL (hash: {query_id}): {sql[:100]}...")

    # Access managers from application state
    timeplus_handler: TimeplusHandler = websocket.app.state.timeplus_handler
    perspective_manager: CustomPerspectiveManager = websocket.app.state.perspective_manager
    # Add perspective server instance
    perspective_server: PerspectiveServer = websocket.app.state.perspective_library_manager

    if not timeplus_handler or not perspective_manager or not perspective_server:
        logger.error("Server handlers or perspective server not found in app state during start_query")
        await _send_json_response(websocket, "error", {"message": "Server not properly initialized"})
        return

    try:
        # Step 1: Define the callbacks

        # Callback executed once when the schema is received from Timeplus
        # This callback runs SYNCHRONOUSLY within the TimeplusHandler's task event loop.
        def schema_received_callback(schema: Dict[str, str]):
            nonlocal perspective_manager, query_id, websocket  # Capture necessary variables
            logger.info(f"[{query_id}] Received schema: {schema}. Creating/Getting Perspective table.")
            try:
                # Get the perspective server instance from app state
                perspective_server: PerspectiveServer = websocket.app.state.perspective_library_manager
                if not perspective_server:
                    logger.error(f"[{query_id}] Perspective server not found in app state during schema callback.")
                    raise RuntimeError("Perspective server not initialized")

                # Create/get table (Synchronous call)
                table_name, new_table_instance, created_new = perspective_manager.create_or_get_table(query_id, schema)

                # Log whether table was created or joined
                if created_new:
                    # Table creation implies it's hosted by the server via the manager
                    logger.info(f"[{query_id}] Perspective table '{table_name}' created successfully.")
                else:
                    logger.info(f"[{query_id}] Joined existing Perspective table '{table_name}'.")

                # Notify the client that the table is ready (Asynchronously)
                async def send_ready_message():
                    await _send_json_response(
                        websocket,
                        "table_ready",
                        {
                            "query_id": query_id,
                            "table_name": table_name,  # Same as query_id
                            "message": f"Perspective table '{table_name}' is ready for data.",
                        },
                    )

                # Schedule the async send operation in the event loop
                asyncio.create_task(send_ready_message())

            except Exception as e:
                logger.error(
                    f"[{query_id}] Error in schema_received_callback creating/getting table: {e!s}", exc_info=True
                )
                # Send error to client (Asynchronously)
                error_message_str = f"Failed to prepare Perspective table: {e!s}"  # Capture error message

                async def send_error_message(msg: str):
                    await _send_json_response(
                        websocket,
                        "error",
                        {
                            "query_id": query_id,
                            "message": msg,  # Use passed message
                        },
                    )

                asyncio.create_task(send_error_message(error_message_str))
                # Re-raise the exception to stop the Timeplus _run_query task
                raise

        # Callback executed for each batch of data rows
        def data_received_callback(stream_data: list[dict[str, Any]]):
            nonlocal perspective_manager, query_id  # Capture necessary variables
            try:
                perspective_manager.update_table(query_id, stream_data)
            except Exception as e:
                logger.error(f"[{query_id}] Error in data_received_callback: {e!s}", exc_info=True)
                # Log error, but don't stop the stream for data update errors unless critical

        # Step 2: Track the active query for this connection *before* starting the stream
        # Ensures cleanup happens even if start_or_join_query fails immediately
        if not hasattr(websocket.state, "active_query_ids"):
            websocket.state.active_query_ids = set()
        websocket.state.active_query_ids.add(query_id)
        logger.info(
            f"Added query {query_id} to active queries for connection before starting stream. Count: {len(websocket.state.active_query_ids)}"
        )

        # Step 3: Start or join the Timeplus query stream, passing both callbacks
        logger.info(f"[{query_id}] Calling start_or_join_query...")
        await timeplus_handler.start_or_join_query(
            query_id,
            sql,
            schema_received_callback,  # Pass the async schema callback
            data_received_callback,
        )
        logger.info(
            f"[{query_id}] start_or_join_query returned (stream either started or joined). Waiting for schema callback..."
        )
        # Note: Confirmation ("query_started" or "table_ready") is now sent from the schema_received_callback

    except Exception as e:
        logger.error(f"[{query_id}] Error processing start_query: {e!s}", exc_info=True)
        # Attempt cleanup ONLY if the query was added to the active set
        active_ids = getattr(websocket.state, "active_query_ids", set())
        if query_id in active_ids:
            try:
                # Decrement perspective ref count (if table was ever created by schema callback)
                perspective_manager.delete_or_release_table(query_id)
                # Attempt to stop Timeplus query if it was started
                await timeplus_handler.stop_or_leave_query(query_id)
                # Remove from active set
                active_ids.remove(query_id)
            except Exception as cleanup_e:
                logger.error(f"[{query_id}] Error during cleanup after start_query failure: {cleanup_e!s}")

        await _send_json_response(websocket, "error", {"message": f"Error starting query: {e!s}"})


async def _handle_stop_query(websocket: WebSocket, data: Dict[str, Any]):
    """Handle a 'stop_query' message from the client."""
    query_id = data.get("payload", {}).get("query_id")
    if not query_id:
        await _send_json_response(websocket, "error", {"message": "No query_id provided in payload"})
        return

    logger.info(f"Received stop_query for query_id: {query_id}")

    active_ids: Set[str] = getattr(websocket.state, "active_query_ids", set())

    if query_id not in active_ids:
        logger.warning(f"Client tried to stop query_id {query_id} which it is not subscribed to.")
        await _send_json_response(websocket, "error", {"message": f"Not subscribed to query_id: {query_id}"})
        return

    # Access managers from application state
    timeplus_handler: TimeplusHandler = websocket.app.state.timeplus_handler
    perspective_manager: CustomPerspectiveManager = websocket.app.state.perspective_manager
    # Add perspective server instance
    perspective_server: PerspectiveServer = websocket.app.state.perspective_library_manager

    if not timeplus_handler or not perspective_manager or not perspective_server:
        logger.error("Server handlers or perspective server not found in app state during stop_query")
        await _send_json_response(websocket, "error", {"message": "Server not properly initialized"})
        return

    try:
        # Step 1: Stop/leave the Timeplus query (decrements ref count)
        await timeplus_handler.stop_or_leave_query(query_id)
        logger.info(f"[{query_id}] Called stop_or_leave_query for Timeplus.")

        # Step 2: Delete/release the Perspective table (decrements ref count)
        deleted = perspective_manager.delete_or_release_table(query_id)
        logger.info(f"[{query_id}] Called delete_or_release_table for Perspective. Deleted: {deleted}")

        # Step 3: Remove from this connection's active set
        active_ids.remove(query_id)
        logger.info(f"Removed query {query_id} from active queries for connection. Remaining: {len(active_ids)}")

        # Step 4: Notify client
        await _send_json_response(
            websocket, "query_stopped", {"query_id": query_id, "message": f"Query {query_id} stopped successfully."}
        )

    except Exception as e:
        logger.error(f"[{query_id}] Error processing stop_query: {e!s}", exc_info=True)
        await _send_json_response(websocket, "error", {"message": f"Error stopping query: {e!s}"})


async def websocket_handler(websocket: WebSocket):
    """Main WebSocket handler function for FastAPI."""
    await websocket.accept()
    websocket.state.active_query_ids = set()  # Initialize active query IDs for this connection
    client_host = websocket.client.host if websocket.client else "unknown"
    client_port = websocket.client.port if websocket.client else "unknown"
    logger.info(f"WebSocket connection established from {client_host}:{client_port}")

    try:
        while True:
            try:
                data = await websocket.receive_json()
                message_type = data.get("type")

                if message_type == "start_query":
                    await _handle_start_query(websocket, data)
                elif message_type == "stop_query":
                    await _handle_stop_query(websocket, data)
                else:
                    logger.warning(f"Unknown message type received: {message_type}")
                    await _send_json_response(websocket, "error", {"message": f"Unknown message type: {message_type}"})

            except json.JSONDecodeError:
                logger.warning("Received invalid JSON message.")
                await _send_json_response(websocket, "error", {"message": "Invalid JSON format"})
            except WebSocketDisconnect:  # Catch disconnect during receive
                raise  # Re-raise to be caught by the outer handler
            except Exception as e:
                # Catch other unexpected errors during message processing
                logger.error(f"Unexpected error processing message: {e!s}", exc_info=True)
                await _send_json_response(websocket, "error", {"message": f"Server error processing message: {e!s}"})

    except WebSocketDisconnect as e:
        logger.info(f"WebSocket disconnected from {client_host}:{client_port} (code: {e.code})")
    finally:
        # --- Cleanup on Disconnect --- #
        logger.info(f"Cleaning up resources for disconnected client {client_host}:{client_port}")
        active_ids_copy = getattr(websocket.state, "active_query_ids", set()).copy()
        if not active_ids_copy:
            logger.info("No active queries to clean up for this connection.")
            # Close is handled implicitly by Starlette/FastAPI when the handler exits
            return  # Exit cleanly

        logger.info(f"Cleaning up {len(active_ids_copy)} active queries: {active_ids_copy}")
        timeplus_handler: TimeplusHandler = websocket.app.state.timeplus_handler
        perspective_manager: CustomPerspectiveManager = websocket.app.state.perspective_manager
        # Add perspective server instance
        perspective_server: PerspectiveServer = websocket.app.state.perspective_library_manager

        if not timeplus_handler or not perspective_manager or not perspective_server:
            logger.error("Server handlers or perspective server not found in app state during disconnect cleanup")
            # Cannot proceed with cleanup
            # Close is handled implicitly
            return

        # Create tasks for cleanup, but run them sequentially for simplicity here.
        # Running concurrently might be slightly faster but adds complexity for error handling.
        for query_id in active_ids_copy:
            logger.info(f"Initiating cleanup for query_id: {query_id}")
            try:
                # Stop Timeplus stream (decrements ref count)
                await timeplus_handler.stop_or_leave_query(query_id)
                # Release Perspective table (decrements ref count)
                deleted = perspective_manager.delete_or_release_table(query_id)
                logger.info(f"[{query_id}] Cleaned up Perspective manager ref. Deleted: {deleted}")
                # Unhost table if deleted - REMOVED
                # The table deletion in manager handles cleanup
                # if deleted:
                #     try:
                #         perspective_server.unhost_table(query_id)
                #         logger.info(f"[{query_id}] Unhosted table '{query_id}' from server during disconnect.")
                #     except Exception as unhost_e:
                #         logger.error(f"[{query_id}] Error unhosting table during disconnect: {unhost_e!s}")

                logger.info(f"Successfully cleaned up query_id: {query_id}")
            except Exception as cleanup_e:
                logger.error(f"Error cleaning up query_id {query_id} on disconnect: {cleanup_e!s}", exc_info=True)
        # WebSocket connection is closed automatically when the handler exits
        logger.info(f"Finished cleanup for disconnected client {client_host}:{client_port}")
