import logging.config
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from perspective import Server as PerspectiveServer
from perspective.handlers.starlette import PerspectiveStarletteHandler

# Import the new REST router
from stream_viz.api.rest import routes as rest_routes
from stream_viz.api.websocket.endpoint import websocket_endpoint
from stream_viz.config import settings
from stream_viz.core.perspective.manager import PerspectiveManager

# Import TimeplusClient
from stream_viz.core.timeplus.client import TimeplusClient
from stream_viz.core.timeplus.query_manager import TimeplusQueryManager
from stream_viz.utils.logging import LOGGING_CONFIG

# Configure logging
logging.config.dictConfig(LOGGING_CONFIG)
logger = logging.getLogger(__name__)


# Create a global perspective server instance
perspective_server = PerspectiveServer()


# --- Application State Management --- #
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("Application startup...")
    logger.info("Perspective server created.")

    # Initialize PerspectiveManager with server instance
    PerspectiveManager.initialize(server=perspective_server)
    logger.info("Perspective manager initialized.")

    # Instantiate Timeplus Handler with settings
    await TimeplusQueryManager.initialize(
        host=settings.TIMEPLUS_HOST,
        port=settings.TIMEPLUS_PORT,
    )
    # Store the instance for later use
    app.state.timeplus_streaming_handler = TimeplusQueryManager.get_instance()
    logger.info("Timeplus handler initialized.")

    # Instantiate TimeplusClient and add to app state
    app.state.timeplus_client = TimeplusClient(host=settings.TIMEPLUS_HOST, port=settings.TIMEPLUS_PORT)
    logger.info("Timeplus client initialized.")

    yield  # Application runs here

    # Shutdown
    logger.info("Application shutdown...")
    # Check for handler and shutdown method before calling
    tp_handler = getattr(app.state, "timeplus_streaming_handler", None)
    if tp_handler and hasattr(tp_handler, "shutdown"):
        await tp_handler.shutdown()
        logger.info("Timeplus handler shut down.")
    else:
        logger.warning("Timeplus handler or its shutdown method not found during shutdown.")

    # Check for manager and shutdown method before calling
    psp_manager = getattr(app.state, "perspective_manager", None)
    if psp_manager and hasattr(psp_manager, "shutdown"):
        await psp_manager.shutdown()
        logger.info("Perspective manager shut down.")
    else:
        logger.warning("Perspective manager or its shutdown method not found during shutdown.")

    logger.info("Application shutdown complete.")


# --- FastAPI App Setup --- #
app = FastAPI(title="Stream Viz Backend", lifespan=lifespan, debug=settings.DEBUG)

# --- Middleware --- #
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ALLOW_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],  # Allow all methods
    allow_headers=["*"],  # Allow all headers
)


# --- API Routes --- #
@app.get("/")
async def root():
    return {"message": "Stream Viz Backend is running."}


# Include WebSocket route
_websocket_endpoint = app.websocket("/websocket")(websocket_endpoint)

# Include REST API router
app.include_router(rest_routes.router, prefix="/api")
logger.info("Included REST API router with prefix /api")


async def _perspective_ws(websocket: WebSocket):
    handler = PerspectiveStarletteHandler(
        perspective_server=perspective_server,
        websocket=websocket,
    )
    await handler.run()


app.add_websocket_route(
    "/perspective",
    _perspective_ws,
)


# --- Main Execution (for debugging) --- #
if __name__ == "__main__":
    import uvicorn

    logger.info(f"Starting Uvicorn server for local debugging on {settings.HOST}:{settings.PORT}...")
    # Pass host and port from settings
    uvicorn.run(
        "stream_viz.main:app",  # Point to the app object
        host=settings.HOST,
        port=settings.PORT,
        log_config=LOGGING_CONFIG,
        reload=settings.DEBUG,  # Enable reload in debug mode
    )
