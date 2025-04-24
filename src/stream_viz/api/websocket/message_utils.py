import asyncio
import logging

from starlette.websockets import WebSocket, WebSocketDisconnect

from stream_viz.api.websocket.schemas import ErrorMessage, ErrorPayload, OutgoingMessage

logger = logging.getLogger(__name__)


async def send_pydantic_message(websocket: WebSocket, message: OutgoingMessage) -> None:
    """Safely send a Pydantic model as a JSON message to the client."""
    try:
        await websocket.send_json(message.model_dump())
    except WebSocketDisconnect:
        client = websocket.client
        client_id = f"{client.host}:{client.port}" if client else "unknown"
        logger.warning(f"Attempted to send message to a disconnected client {client_id}.")
    except Exception as e:
        client = websocket.client
        client_id = f"{client.host}:{client.port}" if client else "unknown"
        logger.error(f"Error sending JSON response to {client_id}: {e!s}", exc_info=True)


async def send_error_response(websocket: WebSocket, message: str, query_id: str | None = None) -> None:
    """Helper to send a standardized error message to the client."""
    error_msg = ErrorMessage(type="error", payload=ErrorPayload(message=message, query_id=query_id))
    await send_pydantic_message(websocket, error_msg)


def create_async_task(coro, message: str, query_id: str | None = None) -> None:
    """Helper to create an asyncio task with basic error logging."""

    async def wrapper() -> None:
        try:
            await coro
        except Exception as e:
            qid_str = f"[{query_id}] " if query_id else ""
            logger.error(f"{qid_str}Error in background task '{message}': {e!s}", exc_info=True)

    _ = asyncio.create_task(wrapper())
