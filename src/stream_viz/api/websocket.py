import asyncio  # Added for create_task
from typing import Any

from starlette.websockets import WebSocket, WebSocketDisconnect

from stream_viz.core.perspective_manager import PerspectiveManager as CustomPerspectiveManager
from stream_viz.core.timeplus_handler import TimeplusHandler


class WebSocketEndpoint:
    """
    Starlette WebSocket endpoint for client communication.

    Manages WebSocket connections, receives queries, delegates processing
    to TimeplusHandler, and sends status updates.
    Accesses shared resources (managers, logger) via websocket.app.state.
    """

    encoding = "json"  # Use Starlette's automatic JSON encoding/decoding
    clients: set[WebSocket] = set()  # Class variable to track active connections

    async def on_connect(self, websocket: WebSocket) -> None:
        """Handle new WebSocket connection."""
        await websocket.accept()
        WebSocketEndpoint.clients.add(websocket)
        logger = websocket.app.state.logger
        logger.info(f"New WebSocket connection established. Total connections: {len(WebSocketEndpoint.clients)}")

    async def on_disconnect(self, websocket: WebSocket, close_code: int) -> None:
        """Handle WebSocket connection close."""
        WebSocketEndpoint.clients.remove(websocket)
        logger = websocket.app.state.logger
        logger.info(
            f"WebSocket connection closed (code: {close_code}). Remaining connections: {len(WebSocketEndpoint.clients)}"
        )
        # TODO: Consider cancelling any ongoing Timeplus query associated with this client?
        # This might require tracking which query belongs to which websocket.

    async def on_receive(self, websocket: WebSocket, data: Any) -> None:
        """
        Handle incoming WebSocket messages (automatically decoded from JSON).

        Args:
            websocket: The WebSocket connection instance.
            data: The decoded JSON data received from the client.
        """
        logger = websocket.app.state.logger
        try:
            message_type = data.get("type")

            if message_type == "submit_query":
                await self._handle_query_submission(websocket, data)
            else:
                logger.warning(f"Unknown message type received: {message_type}")
                await self._send_error(websocket, f"Unknown message type: {message_type}")
        except Exception as e:
            logger.error(f"Error handling message: {e!s}", exc_info=True)
            await self._send_error(websocket, f"Server error: {e!s}")

    async def _handle_query_submission(self, websocket: WebSocket, data: dict[str, Any]):
        """
        Handle query submission from client.

        Args:
            websocket: The WebSocket connection instance.
            data: Message data containing the query.
        """
        logger = websocket.app.state.logger
        # Access managers from application state
        timeplus_handler: TimeplusHandler = websocket.app.state.timeplus_handler
        custom_perspective_manager: CustomPerspectiveManager = websocket.app.state.perspective_manager

        if not timeplus_handler or not custom_perspective_manager:
            await self._send_error(websocket, "Server not properly initialized (missing handlers in app state)")
            return

        sql = data.get("payload", {}).get("sql")
        if not sql:
            await self._send_error(websocket, "No SQL query provided in payload")
            return

        await self._send_status(websocket, "validating", "Validating query...")

        try:
            is_valid = await timeplus_handler.validate_query(sql)
            if not is_valid:
                logger.warning(f"Invalid SQL query received: {sql}")
                await self._send_status(websocket, "error", "Invalid SQL query syntax.")
                return

            # Define the callback here, capturing the necessary websocket and managers
            # TimeplusHandler expects a sync callback, so we create one that schedules the async task.
            def timeplus_data_callback(stream_data: list[dict[str, Any]]):
                # Schedule the async handler to run in the event loop
                asyncio.create_task(self._handle_timeplus_data(websocket, stream_data))

            # Start streaming data, passing the callback
            logger.info(f"Starting Timeplus stream for query: {sql}")
            await self._send_status(websocket, "streaming", "Query validated. Starting data stream...")
            # Assuming start_streaming handles potential existing streams appropriately or we need logic here to stop previous ones.
            await timeplus_handler.start_streaming(sql, timeplus_data_callback)

        except Exception as e:
            logger.error(f"Error processing query submission: {e!s}", exc_info=True)
            await self._send_status(websocket, "error", f"Error processing query: {e!s}")

    async def _handle_timeplus_data(self, websocket: WebSocket, data: list[dict[str, Any]]):
        """
        Handle data received from Timeplus stream.

        Args:
            websocket: The WebSocket connection instance.
            data: List of data records from Timeplus.
        """
        if not data:
            # Timeplus might send empty lists periodically, ignore them.
            return

        logger = websocket.app.state.logger
        # Access only the custom manager from application state
        custom_perspective_manager: CustomPerspectiveManager = websocket.app.state.perspective_manager
        # Removed access/use of perspective_library_manager here

        try:
            table_name = custom_perspective_manager.table_name
            # Get the table instance directly from our custom manager
            table = custom_perspective_manager.get_table()  # Assuming this method exists and returns the table or None

            # Check if the table exists within our custom manager
            if table is None:
                logger.info(f"First data batch received for '{table_name}'. Inferring schema and creating table.")
                # Infer schema using custom manager
                schema = custom_perspective_manager.infer_schema_from_data(data)
                # Create the table instance using our manager.
                # Assume create_table stores the table internally and maybe returns it (we don't use the return value here)
                custom_perspective_manager.create_table(schema)
                logger.info(f"Table '{table_name}' created internally by CustomPerspectiveManager.")
                # We assume PerspectiveStarletteHandler finds this table via the CustomPerspectiveManager instance.

                # Notify client that the view is ready
                await self._send_status(websocket, "view_ready", f"Perspective view '{table_name}' is ready.")

            # Update the table using the custom manager.
            custom_perspective_manager.update_table(data)

            # Perspective library should automatically handle updates if the table
            # is correctly exposed via CustomPerspectiveManager to PerspectiveStarletteHandler.

        except WebSocketDisconnect:
            logger.warning(
                f"WebSocket disconnected while handling Timeplus data for table '{custom_perspective_manager.table_name}'."
            )
            # Optionally, stop the associated Timeplus stream if possible/needed
        except Exception as e:
            logger.error(f"Error handling Timeplus data: {e!s}", exc_info=True)
            # Use websocket captured in the callback's scope
            try:
                await self._send_status(websocket, "error", f"Error processing data: {e!s}")
            except WebSocketDisconnect:
                logger.warning("WebSocket disconnected before error status could be sent.")

    async def _send_status(self, websocket: WebSocket, status: str, message: str = ""):
        """Send status update to the client."""
        try:
            logger = websocket.app.state.logger  # Fetch logger from state
            await websocket.send_json({
                "type": "query_status",
                "payload": {"status": status, "message": message},
            })
        except WebSocketDisconnect:
            logger = websocket.app.state.logger  # Fetch logger from state
            logger.warning(f"Attempted to send status '{status}' to a disconnected client.")

    async def _send_error(self, websocket: WebSocket, message: str):
        """Send error message to the client."""
        await self._send_status(websocket, "error", message)

    # check_origin is not needed in Starlette WebSockets, CORS is handled by middleware.


# Create a websocket handler function compatible with FastAPI's add_websocket_route
async def websocket_handler(websocket: WebSocket):
    """Handle WebSocket connections for the application."""
    endpoint = WebSocketEndpoint()
    await endpoint.on_connect(websocket)
    try:
        while True:
            data = await websocket.receive_json()
            await endpoint.on_receive(websocket, data)
    except WebSocketDisconnect as e:
        await endpoint.on_disconnect(websocket, e.code)
