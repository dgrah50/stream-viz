import logging
from collections import defaultdict

from starlette.websockets import WebSocket

logger = logging.getLogger(__name__)


class WebSocketConnectionManager:
    """Manages active WebSocket connections and their associated query IDs."""

    def __init__(self):
        # Maps WebSocket -> set of active query_ids for that connection
        self.active_connections: defaultdict[WebSocket, set[str]] = defaultdict(set)
        logger.info("WebSocketConnectionManager initialized.")

    def _get_client_id(self, websocket: WebSocket) -> str:
        """Helper to get a consistent client identifier for logging."""
        client = websocket.client
        return f"{client.host}:{client.port}" if client else "unknown_client"

    async def connect(self, websocket: WebSocket) -> None:
        """Accepts a new WebSocket connection."""
        await websocket.accept()
        client_id = self._get_client_id(websocket)
        self.active_connections[websocket] = set()  # Initialize with empty set
        logger.info(f"WebSocket connected: {client_id}")

    def disconnect(self, websocket: WebSocket) -> None:
        """Removes a WebSocket connection."""
        client_id = self._get_client_id(websocket)
        if websocket in self.active_connections:
            del self.active_connections[websocket]
            logger.info(f"WebSocket disconnected: {client_id}")
        else:
            logger.warning(f"Attempted to disconnect an untracked WebSocket: {client_id}")

    def add_query(self, websocket: WebSocket, query_id: str) -> None:
        """Associates an active query ID with a WebSocket connection."""
        if websocket in self.active_connections:
            self.active_connections[websocket].add(query_id)
            client_id = self._get_client_id(websocket)
            logger.info(
                f"Added query {query_id} to active queries for {client_id}. Count: {len(self.active_connections[websocket])}"
            )
        else:
            logger.warning(f"Attempted to add query {query_id} to an untracked WebSocket.")

    async def remove_query(self, websocket: WebSocket, query_id: str) -> None:
        """Removes an active query ID from a WebSocket connection."""
        if websocket in self.active_connections and query_id in self.active_connections[websocket]:
            self.active_connections[websocket].remove(query_id)
            client_id = self._get_client_id(websocket)
            logger.info(
                f"Removed query {query_id} from active queries for {client_id}. Remaining: {len(self.active_connections[websocket])}"
            )
        else:
            logger.warning(f"Attempted to remove query {query_id} from untracked WebSocket or query not active.")

    def get_active_queries(self, websocket: WebSocket) -> set[str]:
        """Returns the set of active query IDs for a given WebSocket."""
        return self.active_connections.get(websocket, set()).copy()  # Return a copy

    def is_active(self, websocket: WebSocket, query_id: str) -> bool:
        """Checks if a query ID is active for a given WebSocket."""
        return websocket in self.active_connections and query_id in self.active_connections[websocket]
