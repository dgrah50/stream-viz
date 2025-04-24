# Stream Viz Backend Refactoring Plan

This document outlines a step-by-step plan to refactor and improve the Python backend codebase for the Stream Viz application.

## Phase 1: Code Cleanup & Ruff Compliance

1.  **Address Ruff Warnings:**
    *   Run `ruff check . --fix` to automatically fix simple violations.
    *   Manually review and address remaining Ruff warnings across all `.py` files. This includes potential issues like unused imports, complexity warnings, and style inconsistencies.
2.  **Remove Commented-Out Code:**
    *   Review `main.py` (StaticFiles mounting) and potentially other files for commented-out code blocks. Decide whether to reimplement or remove them entirely.
3.  **Identify and Address Unimplemented Features:**
    *   Review code comments (e.g., `TODO` markers) and logic to identify any planned but unimplemented features. Document or implement them.

## Phase 2: Enhanced Modularity & Structural Refactoring

1.  **Implement Modular Package Structure:** Transition from the flat `api/` and `core/` directories to a more granular package structure. This enhances separation of concerns, improves navigability, and makes testing easier.

    *   **Proposed Structure:**
        ```
        src/stream_viz/
        ├── __init__.py
        ├── main.py           # FastAPI app setup, middleware, top-level includes
        ├── config.py         # Configuration (consider Pydantic BaseSettings)
        │
        ├── api/              # Package: External Interfaces (How the app communicates)
        │   ├── __init__.py
        │   ├── rest/           # Subpackage: REST API
        │   │   ├── __init__.py
        │   │   ├── routes.py     # API router definitions
        │   │   └── schemas.py    # Pydantic models for REST req/res
        │   ├── websocket/      # Subpackage: WebSocket API
        │   │   ├── __init__.py
        │   │   ├── endpoint.py   # Defines the main WebSocket endpoint
        │   │   ├── conn_manager.py # Connection lifecycle management
        │   │   ├── msg_handler.py # Parses messages, delegates actions
        │   │   └── schemas.py    # Pydantic models for WS messages
        │   └── dependencies.py # Common FastAPI dependencies for API layer
        │
        ├── core/             # Package: Core Business Logic (What the app does)
        │   ├── __init__.py
        │   ├── timeplus/       # Subpackage: Timeplus Interaction Logic
        │   │   ├── __init__.py
        │   │   ├── streaming.py  # Refactored TimeplusHandler (streaming)
        │   │   ├── client.py     # (Optional) Synchronous client/connection mgmt
        │   │   ├── schemas.py    # Timeplus schema mapping/conversion
        │   │   └── exceptions.py # Timeplus specific errors
        │   ├── perspective/    # Subpackage: Perspective Interaction Logic
        │   │   ├── __init__.py
        │   │   ├── manager.py    # Refactored PerspectiveManager
        │   │   └── exceptions.py # Perspective specific errors
        │   └── models.py       # (Optional) Core internal domain models
        │
        └── utils/            # Package: Shared Utilities
            ├── __init__.py
            ├── data.py         # Refactored data_utils.py
            ├── logging.py      # Logging setup helpers
            └── hashing.py      # Query hashing utility
        ```
    *   **Philosophy:**
        *   **`api/` (Boundary Layer):** Handles communication protocols (REST, WebSocket) and data translation (API-specific schemas/DTOs). It depends on `core` but not vice-versa.
        *   **`core/` (Domain Layer):** Contains the application's core logic and interacts with external services (Timeplus, Perspective). Grouping by service (`timeplus/`, `perspective/`) promotes high cohesion and low coupling.
        *   **`utils/` (Utility Layer):** Provides common, reusable tools that don't belong to a specific domain or API.
        *   **Clear Separation:** Enforces a separation between *how* the application is accessed and *what* it does, improving testability and maintainability.

2.  **Refactor `api/websocket.py` (into `api/websocket/` package):** Decompose the large file according to the new structure.
    *   Move connection lifecycle logic (`accept`, disconnect, cleanup) to `conn_manager.py` (`WebSocketConnectionManager`).
    *   Move message parsing and delegation (`start_query`, `stop_query` handling) to `msg_handler.py` (`WebSocketMessageHandler`).
    *   Define Pydantic models for messages in `schemas.py`.
    *   Define the main endpoint using the manager and handler in `endpoint.py`.
    *   Encapsulate connection-specific state (`active_query_ids`) within the manager or associated connection objects.
    *   Refine callback logic using smaller `async` helper functions.

3.  **Refactor `core/timeplus_handler.py` (into `core/timeplus/` package):** Decompose the class.
    *   Move streaming logic to `streaming.py` (potentially renamed `StreamingHandler`).
    *   Consider moving non-streaming query logic to `client.py` if significant.
    *   Define Timeplus-specific schema conversion/types in `schemas.py`.
    *   Define specific exceptions in `exceptions.py`.
    *   Break down `_run_query` into smaller async helper methods.
    *   Prioritize replacing `threading.Lock` with `asyncio.Lock`.

4.  **Refactor `core/perspective_manager.py` (into `core/perspective/` package):**
    *   Move the manager logic to `manager.py`.
    *   Define specific exceptions in `exceptions.py`.
    *   Remove unused `infer_schema_from_data` or ensure robustness.
    *   Prioritize replacing `threading.Lock` with `asyncio.Lock`.
    *   Ensure alignment with `perspective-python` best practices.

5.  **Relocate `core/data_utils.py` to `utils/data.py`.**

## Phase 3: Robustness and Elite Patterns

1.  **WebSocket Robustness:**
    *   **Heartbeating:** Implement a heartbeat mechanism (ping/pong) on the WebSocket connection to detect and clean up stale connections more proactively.
    *   **Reconnection Logic (Client-Side):** While this is backend, ensure the frontend has robust reconnection logic if the WebSocket drops.
    *   **Error Handling & Custom Exceptions:** Enhance error handling in `websocket.py`. Send more specific error messages to the client. Use the custom exception hierarchy (`TimeplusHandlerError`, `PerspectiveManagerError`, potentially add more specific ones) to catch and handle errors more granularly. Implement backoff strategies or circuit breakers for dependencies like Timeplus if transient connection errors are common.
    *   **Resource Cleanup:** Double-check the cleanup logic in `websocket.py`\'s `finally` block and in `stop_or_leave_query`/`delete_or_release_table` to ensure all resources (Timeplus queries, Perspective tables, connection state) are *always* released, even if errors occur during processing. Consider using `try...finally` more extensively.
2.  **Improve Type Hinting & Data Validation:**
    *   **Run `mypy`:** Address any type errors reported by `mypy`.
    *   **Use Pydantic:**
        *   **API/WebSockets:** Implement Pydantic models for all API request/response bodies (`rest.py`) and WebSocket message payloads (as mentioned in Phase 2). Use them with FastAPI for automatic validation and documentation.
        *   **Internal Data:** Consider Pydantic models for complex internal data structures if it improves clarity over standard dicts/tuples.
    *   **Specific Types:** Replace `Any` with more specific types wherever possible (e.g., callback signatures `Callable[[...], ...]`, specific dict structures `Dict[str, int]`).
3.  **DRYing the Code:**
    *   **Error Handling Helpers:** Look for repeated error handling patterns (e.g., logging an error and sending a JSON response via WebSocket) and extract them into utility functions.
    *   **State Access Consistency:** Accessing `request.app.state` or `websocket.app.state` is common. Ensure this is done consistently. **Leverage FastAPI Dependencies (`Depends`) more thoroughly**, especially in `rest.py`, to manage access to shared resources like `TimeplusHandler`. Evaluate patterns for cleaner access in WebSocket handlers.
    *   **Callback Structure:** If the schema/data callback pattern is reused, ensure it's handled consistently.
4.  **Elite Python Patterns:**
    *   **Dependency Injection (`Depends`):** As mentioned above, ensure FastAPI's `Depends` is used effectively for managing shared resources and state access in route functions.
    *   **Configuration Management (`Pydantic BaseSettings`):** Enhance `config.py` by potentially migrating the `Config` class to use Pydantic's `BaseSettings` for more robust validation, type casting, and flexible loading mechanisms.
    *   **Async Best Practices:**
        *   Ensure proper use of `asyncio` (`asyncio.create_task`, `await`, `asyncio.Lock`). Avoid blocking calls.
        *   Break down large `async` functions.
        *   **Use `asyncio.TaskGroup` (Python 3.11+)** if applicable for managing concurrent tasks with simpler error handling and cleanup.
    *   **Structured Logging (`structlog` or JSON):** Configure `logging` to output a structured format (like JSON) or integrate a library like `structlog`. Ensure log records consistently include relevant context (`query_id`, client info).
    *   **Context Managers (`with`/`async with`):** Use context managers for resources requiring setup/teardown (locks, potentially file handles or external connections if not managed by libraries).
    *   **Testing (`pytest`, `httpx`):** Implement a comprehensive test suite using `pytest` and `httpx` (for async testing FastAPI). Include unit tests for core logic (handlers, managers, utils) and integration tests for API endpoints and WebSocket interactions. Mock external dependencies like Timeplus and Perspective where appropriate.

## Phase 4: Documentation & Final Polish

1.  **Docstrings:** Ensure all classes, methods, and functions have clear, concise docstrings explaining their purpose, arguments, and return values according to a standard format (e.g., Google Style, reStructuredText).
2.  **README:** Update or create a `README.md` for the backend, explaining setup, configuration, running the server, and project structure.
3.  **Final Review:** Perform a final code review focusing on consistency, clarity, and adherence to the applied patterns.

This plan provides a structured approach. Steps within phases can sometimes be parallelized or reordered based on priorities. 