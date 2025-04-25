from stream_viz.core.perspective.manager import PerspectiveManager
from stream_viz.core.timeplus.streaming import TimeplusStreamingHandler
import logging
from fastapi import HTTPException, Request, status
from stream_viz.core.timeplus.client import TimeplusClient

logger = logging.getLogger(__name__)


def get_timeplus_handler() -> TimeplusStreamingHandler | None:
    return TimeplusStreamingHandler.get_instance()


def get_perspective_manager() -> PerspectiveManager | None:
    return PerspectiveManager.get_instance()


async def get_timeplus_client(request: Request) -> TimeplusClient:
    """FastAPI dependency to retrieve the TimeplusClient instance."""
    if not hasattr(request.app.state, "timeplus_client") or not isinstance(
        request.app.state.timeplus_client, TimeplusClient
    ):
        logger.error("TimeplusClient not found or invalid in app state")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Timeplus client not initialized correctly.",
        )
    return request.app.state.timeplus_client
