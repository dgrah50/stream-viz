import json
import logging

from fastapi import Depends
from perspective import PerspectiveError
from pydantic import ValidationError
from pydantic_core.core_schema import JsonType
from starlette.websockets import WebSocket, WebSocketDisconnect

from stream_viz.api.dependencies import (
    get_perspective_manager,
    get_timeplus_handler,
)
from stream_viz.api.websocket.conn_manager import WebSocketConnectionManager
from stream_viz.api.websocket.message_handler import WebSocketMessageHandler
from stream_viz.api.websocket.message_utils import send_error_response
from stream_viz.api.websocket.schemas import (
    IncomingMessage,
    IncomingMessageAdapter,
    StartQueryMessage,
)
from stream_viz.core.perspective.manager import PerspectiveManager
from stream_viz.core.timeplus.exceptions import TimeplusHandlerError
from stream_viz.core.timeplus.streaming import TimeplusStreamingHandler

logger = logging.getLogger(__name__)


async def websocket_endpoint(
    websocket: WebSocket,
    timeplus_handler: TimeplusStreamingHandler | None = Depends(get_timeplus_handler),
    perspective_manager: PerspectiveManager | None = Depends(get_perspective_manager),
):
    """Main WebSocket endpoint handler using dependency injection and managers."""
    # Managers are instantiated per connection lifecycle
    conn_manager = WebSocketConnectionManager()
    client_id = conn_manager.get_client_id(websocket)

    # --- Dependency Check --- #
    if not all([timeplus_handler, perspective_manager]):
        logger.error(f"Missing required dependencies for WebSocket endpoint for {client_id}.")
        # Try to accept then send error before closing
        try:
            await websocket.accept()
            await send_error_response(websocket, "Server configuration error. Cannot process requests.")
        except Exception:
            logger.exception(f"Error accepting websocket or sending initial error for {client_id}")
        finally:
            await websocket.close(code=1011)  # Internal Server Error
        return

    # --- Handler Initialization --- #
    if timeplus_handler is None:
        raise ValueError("Timeplus handler dependency is None, which should not happen at this point")
    if perspective_manager is None:
        raise ValueError("Perspective manager dependency is None, which should not happen at this point")
    message_handler = WebSocketMessageHandler(conn_manager, timeplus_handler, perspective_manager)

    # --- Connection Handling --- #
    await conn_manager.connect(websocket)

    try:
        # --- Main Message Loop --- #
        while True:
            try:
                raw_data: JsonType = await websocket.receive_json()
                message: IncomingMessage = IncomingMessageAdapter.validate_python(raw_data)

                # Dispatch based on validated message type
                if isinstance(message, StartQueryMessage):
                    await message_handler.handle_start_query(websocket, message)
                else:  # StopQueryMessage
                    await message_handler.handle_stop_query(websocket, message)

            except WebSocketDisconnect:
                raise  # Handled by outer try/except
            except json.JSONDecodeError:
                logger.warning(f"Received invalid JSON from {client_id}.")
                await send_error_response(websocket, "Invalid JSON format")
            except ValidationError as ve:
                logger.warning(f"Invalid message format received from {client_id}: {ve}")
                error_details = ve.errors()
                simple_errors = (
                    [f"{' -> '.join(map(str, e['loc']))}: {e['msg']}" for e in error_details]
                    if error_details
                    else ["Invalid format"]
                )
                await send_error_response(websocket, f"Invalid message format: {'; '.join(simple_errors)}")
            except Exception as e:
                logger.error(f"Unexpected error processing message from {client_id}: {e!s}", exc_info=True)
                await send_error_response(websocket, "Server error processing message.")

    except WebSocketDisconnect as e:
        logger.info(f"WebSocket disconnected from {client_id} (code: {e.code})")
        # --- Cleanup on Disconnect --- #
        logger.info(f"Cleaning up resources for disconnected client {client_id}")
        active_ids_copy = conn_manager.get_active_queries(websocket)
        if not active_ids_copy:
            logger.info(f"No active queries to clean up for connection {client_id}.")
        else:
            logger.info(f"Cleaning up {len(active_ids_copy)} active queries for {client_id}: {active_ids_copy}")
            # Dependencies (handlers) are still in scope here
            for query_id in active_ids_copy:
                logger.info(f"[{query_id}] Initiating cleanup for disconnected client {client_id}")
                try:
                    # Use the handler's cleanup method (doesn't remove from active set here)
                    await message_handler.cleanup_query_resources(websocket, query_id, remove_from_active=False)
                except (TimeplusHandlerError, PerspectiveError) as cleanup_e:
                    logger.error(
                        f"[{query_id}] Error cleaning up query during disconnect for {client_id}: {cleanup_e!s}",
                        exc_info=True,
                    )
                except Exception as cleanup_e:
                    logger.error(
                        f"[{query_id}] Unexpected error cleaning up query {query_id} on disconnect for {client_id}: {cleanup_e!s}",
                        exc_info=True,
                    )
        # Remove connection from manager *after* cleanup attempts
        conn_manager.disconnect(websocket)
        logger.info(f"Finished cleanup for disconnected client {client_id}")

    except Exception as e:
        # Catch unexpected errors in the main endpoint logic (outside the message loop)
        logger.error(f"Unexpected error in WebSocket endpoint for {client_id}: {e!s}", exc_info=True)
        # Ensure disconnection if an error occurs outside the normal flow
        conn_manager.disconnect(websocket)
        # Attempt to close websocket if not already closed by disconnect exception
        try:
            await websocket.close(code=1011)
        except Exception:
            pass  # Ignore errors during final close attempt
        logger.exception(f"Forcefully closed WebSocket due to unexpected endpoint error for {client_id}.")
