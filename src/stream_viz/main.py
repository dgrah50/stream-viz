import logging
import os

import uvicorn
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from perspective import Server
from perspective.handlers.starlette import PerspectiveStarletteHandler
from starlette.staticfiles import StaticFiles

from stream_viz.api.rest import router as rest_api_router
from stream_viz.api.websocket import websocket_handler
from stream_viz.config import Config
from stream_viz.core.perspective_manager import PerspectiveManager
from stream_viz.core.timeplus_handler import TimeplusHandler


def setup_logging():
    """Configure logging for the application."""
    logging.basicConfig(
        level=logging.INFO if not Config.DEBUG else logging.DEBUG,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )


def make_app():
    """Create and configure the FastAPI application."""
    # Validate configuration
    Config.validate()

    # Set up logging
    setup_logging()
    logger = logging.getLogger("stream_viz")

    # Create the central Perspective server
    perspective_server = Server()

    # Create core components
    perspective_manager = PerspectiveManager(
        perspective_server,
    )
    timeplus_handler = TimeplusHandler(
        Config.TIMEPLUS_API_URL,
        Config.TIMEPLUS_PORT,
    )

    # Instantiate FastAPI application
    app = FastAPI(debug=Config.DEBUG)

    # Add CORS middleware with wildcard
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Attach shared resources to app state
    app.state.logger = logger
    app.state.perspective_manager = perspective_manager
    app.state.timeplus_handler = timeplus_handler
    app.state.perspective_library_manager = perspective_server

    # Include the REST API router
    app.include_router(rest_api_router, prefix="/api")

    # WebSocket endpoint for client queries
    app.add_websocket_route(
        "/websocket",
        websocket_handler,
    )

    # Perspective handler WebSocket endpoint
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

    # # Serve static files from the frontend build directory
    # frontend_path = os.path.join(os.path.dirname(__file__), "../../../frontend/dist")
    # app.mount(
    #     "/",
    #     StaticFiles(directory=frontend_path, html=True),
    #     name="static",
    # )

    return app


def main():
    """Main entry point for the application."""
    app = make_app()
    port = Config.PORT
    logger = logging.getLogger("stream_viz")
    logger.info(f"Server starting on port {port} (debug={Config.DEBUG})")
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=port,
        log_level="debug" if Config.DEBUG else "info",
    )


if __name__ == "__main__":
    main()
