import asyncio
import logging
from typing import Any

from perspective import PerspectiveError
from starlette.websockets import WebSocket

from stream_viz.api.websocket.conn_manager import WebSocketConnectionManager
from stream_viz.api.websocket.message_utils import (
    create_async_task,
    send_error_response,
    send_pydantic_message,
)
from stream_viz.api.websocket.schemas import (
    QueryStoppedMessage,
    QueryStoppedPayload,
    StartQueryMessage,
    StopQueryMessage,
    TableReadyMessage,
    TableReadyPayload,
    generate_query_id,
)
from stream_viz.core.perspective_manager import PerspectiveManager
from stream_viz.core.timeplus.exceptions import TimeplusHandlerError
from stream_viz.core.timeplus.streaming import TimeplusStreamingHandler

logger = logging.getLogger(__name__)


class WebSocketMessageHandler:
    """Handles processing of specific WebSocket message types."""

    def __init__(
        self,
        conn_manager: WebSocketConnectionManager,
        timeplus_handler: TimeplusStreamingHandler,
        perspective_manager: PerspectiveManager,
    ):
        self.conn_manager = conn_manager
        self.timeplus_handler = timeplus_handler
        self.perspective_manager = perspective_manager
        logger.info("WebSocketMessageHandler initialized.")

    async def handle_start_query(self, websocket: WebSocket, message: StartQueryMessage) -> None:
        """Handle a 'start_query' message from the client."""
        sql = message.payload.sql
        query_id = generate_query_id(sql)
        client_id = self.conn_manager._get_client_id(websocket)  # Use manager's helper
        logger.info(f"[{query_id}] Received start_query from {client_id}: {sql[:100]}...")

        try:
            # Step 1: Define the callbacks (must be async def)
            async def schema_received_callback(schema: dict[str, str]) -> None:
                logger.info(f"[{query_id}] Received schema: {schema}. Creating/Getting Perspective table.")
                try:
                    # perspective_manager methods are sync, remove await
                    table_name, _, created_new = self.perspective_manager.create_or_get_table(query_id, schema)
                    if created_new:
                        logger.info(f"[{query_id}] Perspective table '{table_name}' created.")
                    else:
                        logger.info(f"[{query_id}] Joined existing Perspective table '{table_name}'.")

                    # Notify client (asynchronously)
                    ready_payload = TableReadyPayload(
                        query_id=query_id,
                        table_name=table_name,
                        message=f"Perspective table '{table_name}' is ready for data.",
                    )
                    ready_message = TableReadyMessage(type="table_ready", payload=ready_payload)
                    create_async_task(
                        send_pydantic_message(websocket, ready_message),
                        message="send_table_ready",
                        query_id=query_id,
                    )

                except PerspectiveError as pe:
                    logger.error(f"[{query_id}] Perspective error in schema_received_callback: {pe!s}", exc_info=True)
                    error_message_str = f"Failed to prepare Perspective table: {pe!s}"
                    create_async_task(
                        send_error_response(websocket, error_message_str, query_id),
                        message="send_schema_callback_error",
                        query_id=query_id,
                    )
                    # raise  # Propagate to stop Timeplus query - Rethink this, maybe just log?
                except Exception as e:
                    logger.error(f"[{query_id}] Unexpected error in schema_received_callback: {e!s}", exc_info=True)
                    error_message_str = f"Unexpected server error preparing table: {e!s}"
                    create_async_task(
                        send_error_response(websocket, error_message_str, query_id),
                        message="send_schema_callback_unexpected_error",
                        query_id=query_id,
                    )
                    # raise  # Propagate to stop Timeplus query - Rethink this, maybe just log?

            async def data_received_callback(stream_data: list[dict[str, Any]]) -> None:
                try:
                    # perspective_manager methods are sync, remove await
                    self.perspective_manager.update_table(query_id, stream_data)
                except PerspectiveError as pe:
                    logger.error(f"[{query_id}] Perspective error updating table: {pe!s}", exc_info=True)
                except Exception as e:
                    logger.error(f"[{query_id}] Unexpected error updating table: {e!s}", exc_info=True)

            # --- Async wrappers for sync callbacks --- #
            async def error_callback_wrapper(ws: WebSocket, msg: str) -> None:
                # Assuming conn_manager.remove_query is sync
                await asyncio.to_thread(self.conn_manager.remove_query, ws, msg)

            async def finish_callback_wrapper(ws: WebSocket, qid: str) -> None:
                # Assuming conn_manager.remove_query is sync
                await asyncio.to_thread(self.conn_manager.remove_query, ws, qid)

            # --- End wrappers --- #

            # Step 2: Track active query *before* starting stream
            self.conn_manager.add_query(websocket, query_id)

            # Step 3: Start or join the Timeplus query stream
            logger.info(f"[{query_id}] Calling start_or_join_query...")
            _ = await self.timeplus_handler.start_or_join_query(
                websocket=websocket,
                query_id=query_id,
                query=sql,
                on_schema=schema_received_callback,
                on_data=data_received_callback,
                on_error=error_callback_wrapper,  # Use async wrapper
                on_finish=finish_callback_wrapper,  # Use async wrapper
            )
            logger.info(f"[{query_id}] start_or_join_query returned. Waiting for schema callback...")

        except (TimeplusHandlerError, PerspectiveError) as e:
            logger.error(f"[{query_id}] Error processing start_query for {client_id}: {e!s}", exc_info=True)
            if self.conn_manager.is_active(websocket, query_id):
                logger.warning(f"[{query_id}] Cleaning up resources due to start_query error...")
                await self._cleanup_query_resources(websocket, query_id, remove_from_active=True)
            await send_error_response(websocket, f"Error starting query: {e!s}", query_id=query_id)
        except Exception as e:
            logger.error(f"[{query_id}] Unexpected error processing start_query for {client_id}: {e!s}", exc_info=True)
            if self.conn_manager.is_active(websocket, query_id):
                logger.warning(f"[{query_id}] Cleaning up resources due to unexpected start_query error...")
                await self._cleanup_query_resources(websocket, query_id, remove_from_active=True)
            await send_error_response(websocket, f"Unexpected server error starting query: {e!s}", query_id=query_id)

    async def handle_stop_query(self, websocket: WebSocket, message: StopQueryMessage) -> None:
        """Handle a 'stop_query' message from the client."""
        query_id = message.payload.query_id
        client_id = self.conn_manager._get_client_id(websocket)
        logger.info(f"Received stop_query for query_id: {query_id} from {client_id}")

        if not self.conn_manager.is_active(websocket, query_id):
            logger.warning(f"Client {client_id} tried to stop query_id {query_id} which it is not subscribed to.")
            await send_error_response(websocket, f"Not subscribed to query_id: {query_id}", query_id=query_id)
            return

        try:
            # Cleanup resources and remove from active set
            await self._cleanup_query_resources(websocket, query_id, remove_from_active=True)

            # Notify client
            stopped_payload = QueryStoppedPayload(query_id=query_id, message=f"Query {query_id} stopped successfully.")
            stopped_message = QueryStoppedMessage(type="query_stopped", payload=stopped_payload)
            await send_pydantic_message(websocket, stopped_message)

        except (TimeplusHandlerError, PerspectiveError) as e:
            logger.error(f"[{query_id}] Error processing stop_query for {client_id}: {e!s}", exc_info=True)
            await send_error_response(websocket, f"Error stopping query: {e!s}", query_id=query_id)
            # Attempt to remove from active set even if cleanup failed partially
            if self.conn_manager.is_active(websocket, query_id):
                self.conn_manager.remove_query(websocket, query_id)
        except Exception as e:
            logger.error(f"[{query_id}] Unexpected error processing stop_query for {client_id}: {e!s}", exc_info=True)
            await send_error_response(websocket, f"Unexpected server error stopping query: {e!s}", query_id=query_id)
            # Attempt to remove from active set even if cleanup failed partially
            if self.conn_manager.is_active(websocket, query_id):
                self.conn_manager.remove_query(websocket, query_id)

    async def _cleanup_query_resources(
        self, websocket: WebSocket, query_id: str, remove_from_active: bool = True
    ) -> None:
        """Stop Timeplus query, release Perspective table, and optionally remove from active set."""
        client_id = self.conn_manager._get_client_id(websocket)
        logger.info(f"[{query_id}] Cleaning up resources for client {client_id}...")
        try:
            # Stop/leave the Timeplus query (decrements ref count)
            await self.timeplus_handler.stop_or_leave_query(query_id)
            logger.info(f"[{query_id}] Called stop_or_leave_query for Timeplus.")

            # Delete/release the Perspective table (decrements ref count)
            deleted = self.perspective_manager.delete_or_release_table(query_id)
            logger.info(f"[{query_id}] Called delete_or_release_table for Perspective. Deleted: {deleted}")

            # Optionally remove from this connection's active set
            if remove_from_active:
                self.conn_manager.remove_query(websocket, query_id)

            logger.info(f"[{query_id}] Successfully cleaned up resources for client {client_id}.")
        except (TimeplusHandlerError, PerspectiveError) as e:
            logger.error(f"[{query_id}] Error during resource cleanup for {client_id}: {e!s}", exc_info=True)
            raise  # Re-raise to be handled by the calling function
        except Exception as e:
            logger.error(f"[{query_id}] Unexpected error during resource cleanup for {client_id}: {e!s}", exc_info=True)
            raise  # Re-raise to be handled by the calling function
