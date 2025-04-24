import asyncio
import hashlib
import logging
from collections.abc import Coroutine
from dataclasses import dataclass, field
from typing import Any, Callable, ClassVar, Dict, List, Optional

from fastapi import WebSocket
from proton_driver import client

from stream_viz.utils.data import StreamingDataFrameBuilder

from .exceptions import TimeplusConnectionError, TimeplusHandlerError
from .schemas import convert_timeplus_schema_to_perspective

logger = logging.getLogger(__name__)


# Define QueryCallbacks using dataclass
@dataclass
class QueryCallbacks:
    on_schema: Callable[[dict[str, str]], Coroutine[Any, Any, None]]
    on_data: Callable[[list[dict[str, Any]]], Coroutine[Any, Any, None]]
    # Store the original callbacks expecting WebSocket
    on_error: Callable[[WebSocket, str], Coroutine[Any, Any, None]]
    on_finish: Callable[[WebSocket, str], Coroutine[Any, Any, None]]
    # Store the associated websocket context
    websocket: WebSocket | None = None


# Define QueryInfo using dataclass
@dataclass
class QueryInfo:
    """Holds information about an active streaming query."""

    query: str
    ref_count: int
    task: asyncio.Task[None]
    callbacks: list[QueryCallbacks] = field(default_factory=list)
    stop_event: asyncio.Event = field(default_factory=asyncio.Event)
    schema: dict[str, str] | None = None


class TimeplusStreamingHandler:
    """
    Handles concurrent Timeplus streaming queries with reference counting.
    Uses asyncio for concurrency.

    Must be initialized once using `initialize()` before accessing the instance
    via `get_instance()`.
    """

    _instance: ClassVar[Optional["TimeplusStreamingHandler"]] = None
    _init_lock: ClassVar[asyncio.Lock] = asyncio.Lock()

    def __init__(
        self,
        host: str,
        port: int,
    ) -> None:
        """
        Internal initializer for the TimeplusStreamingHandler.
        Should only be called once via the `initialize` class method.

        Args:
            host: Timeplus host address (can include protocol).
            port: Timeplus port (optional if included in host/workspace).
            api_key: Timeplus API Key (optional).
            workspace: Timeplus workspace ID (optional).
        """
        # This check prevents direct instantiation after initialization
        if TimeplusStreamingHandler._instance is not None:
            raise TimeplusHandlerError(
                "TimeplusStreamingHandler is a singleton and already initialized. Use get_instance()."
            )

        # TODO: Refine connection string/parameter logic based on proton_driver capabilities
        self.host: str = host
        self.port: int = port
        # Stores query_id -> QueryInfo
        self.active_queries: dict[str, QueryInfo] = {}
        self.lock = asyncio.Lock()  # Use asyncio.Lock for async code
        self.shutdown_requested = asyncio.Event()
        logger.info(f"TimeplusStreamingHandler initialized for host '{host}' (Port: {port})")

    @classmethod
    async def initialize(cls, host: str, port: int) -> None:
        """
        Initializes the singleton TimeplusStreamingHandler instance.
        Must be called once before `get_instance()`.

        Args:
            host: Timeplus host address.
            port: Timeplus port.

        Raises:
            TimeplusHandlerError: If the handler is already initialized.
        """
        async with cls._init_lock:
            if cls._instance is not None:
                raise TimeplusHandlerError("TimeplusStreamingHandler has already been initialized.")
            cls._instance = cls(host, port)  # Calls __init__
            logger.info("TimeplusStreamingHandler singleton initialized successfully.")

    @classmethod
    def get_instance(cls) -> "TimeplusStreamingHandler":
        """
        Returns the singleton instance of the TimeplusStreamingHandler.

        Returns:
            The initialized TimeplusStreamingHandler instance.

        Raises:
            TimeplusHandlerError: If the handler has not been initialized yet.
        """
        if cls._instance is None:
            # We don't need the lock here, just checking the value.
            # If initialization is happening concurrently, the caller might get
            # this error, which is acceptable (they should wait or ensure
            # initialization order).
            raise TimeplusHandlerError("TimeplusStreamingHandler has not been initialized. Call initialize() first.")
        return cls._instance

    # Note: This creates a new client per stream. Consider if a shared client pool
    # is beneficial or if proton_driver handles connections efficiently.
    def _create_client(self) -> client.Client:
        """Create a new Timeplus client instance for a stream."""
        if self.shutdown_requested.is_set():
            raise TimeplusHandlerError("Shutdown requested, cannot create new client.")
        try:
            # Current implementation based on observed usage
            new_client = client.Client(host=self.host, port=self.port)

            logger.info(f"Initialized Timeplus streaming client for {self.host}:{self.port}")
            return new_client
        except Exception as e:
            error_msg = f"Failed to initialize Timeplus streaming client: {e!s}"
            logger.exception(error_msg)
            raise TimeplusConnectionError(error_msg) from e

    async def _run_query(
        self,
        query_id: str,
        query: str,
        on_schema: Callable[[Dict[str, str]], Coroutine[Any, Any, None]],
        on_data: Callable[[List[Dict[str, Any]]], Coroutine[Any, Any, None]],
        on_error: Callable[[str], Coroutine[Any, Any, None]],
        on_finish: Callable[[], Coroutine[Any, Any, None]],
    ) -> None:
        """Internal method to execute a single streaming query."""
        timeplus_client = None
        query_info = None
        builder: StreamingDataFrameBuilder | None = None  # Initialize builder

        # Ensure query_info is retrieved correctly under lock
        async with self.lock:
            query_info = self.active_queries.get(query_id)

        if not query_info:
            # This should ideally not happen if called correctly after registration
            logger.error(f"Query info for {query_id} not found during execution start.")
            on_error("Internal error: Query {query_id} not registered.")
            return

        try:
            timeplus_client = self._create_client()
            logger.info(f"[{query_id}] Starting Timeplus query: {query[:100]}...")

            # Get the stream iterator
            stream = timeplus_client.execute_iter(query, with_column_types=True)
            logger.debug(f"[{query_id}] Stream object obtained.")

            # --- Schema Handling ---
            header = next(stream)  # First result is the header: list[tuple(name, type)]
            column_names: list[str] = [col[0] for col in header]
            column_types: list[str] = [col[1] for col in header]  # Correctly extract types
            schema_info = list(zip(column_names, column_types))
            logger.debug(f"[{query_id}] Raw schema info: {schema_info}")

            perspective_schema = convert_timeplus_schema_to_perspective(schema_info)
            logger.debug(f"[{query_id}] Perspective schema: {perspective_schema}")
            # Initialize builder here, after schema is known
            builder = StreamingDataFrameBuilder(schema_info)
            # --- Schema callback must be awaited ---
            await on_schema(perspective_schema)  # Call on_schema callback immediately
            # --- End Schema Handling ---

            # Process data stream
            for data in stream:  # Iterate through data rows/chunks
                # Check for shutdown between processing chunks
                if self.shutdown_requested.is_set():
                    logger.info(f"[{query_id}] Shutdown requested during query execution.")
                    break  # Exit the loop

                # Check if the query should be stopped externally
                async with self.lock:
                    # Re-fetch query_info as its state might change
                    current_query_info = self.active_queries.get(query_id)
                    if not current_query_info or current_query_info.stop_event.is_set():
                        logger.info(f"[{query_id}] Stop requested for query.")
                        break  # Exit the loop

                try:
                    # data should be List[Tuple] if proton_driver yields row by row
                    # or List[List[Tuple]] if it yields chunks. Adjust if needed.
                    # Assuming row by row for now, convert to List[Dict]
                    # If data is empty or header was missing previously, handle it
                    if not column_names:
                        logger.warning(f"[{query_id}] Skipping data processing due to missing column names.")
                        continue
                    if not data:
                        logger.debug(f"[{query_id}] Received empty data chunk.")
                        continue

                    # Convert data chunk (assuming list of tuples) to List[Dict]
                    # If 'data' from stream is a single row (tuple), wrap it in a list
                    data_list = data if isinstance(data, list) else [data]
                    data_dicts = [dict(zip(column_names, row)) for row in data_list]

                    # Process data if schema is ready (builder is guaranteed to be set here)
                    if data_dicts:
                        logger.debug(f"[{query_id}] Received data chunk with {len(data_dicts)} records.")
                        await on_data(data_dicts)  # Pass the list of dicts

                except Exception as e:
                    error_msg = f"Error processing stream chunk for query {query_id}: {e!s}"
                    logger.exception(error_msg)  # Log with stack trace
                    await on_error(error_msg)
                    break  # Stop processing this query on chunk error

            # Loop finished (either normally or by break)
            if not self.shutdown_requested.is_set():  # Don't call finish if shutdown was the cause
                logger.info(f"[{query_id}] Query stream finished.")
                await on_finish()

        except TimeplusConnectionError as e:
            error_msg = f"Connection error for query {query_id}: {e!s}"
            logger.error(error_msg)
            await on_error(error_msg)  # Report connection error
        except Exception as e:
            error_msg = f"Unexpected error running query {query_id}: {e!s}"
            logger.exception(error_msg)  # Log with stack trace
            await on_error(error_msg)  # Report generic error
        finally:
            # Clean up client resources if necessary (depends on proton_driver)
            if timeplus_client:
                try:
                    # If proton_driver client has a close method:
                    # await asyncio.to_thread(timeplus_client.close) # Example if close is sync
                    # timeplus_client.close() # If sync and okay in async context (unlikely)
                    logger.debug(f"[{query_id}] Timeplus client resources cleaned up (if applicable).")
                except Exception as e:
                    logger.warning(f"[{query_id}] Error closing Timeplus client: {e!s}")

            # Remove query from active list *only if it wasn't already removed* by stop_query
            # This prevents issues if stop_query runs concurrently
            async with self.lock:
                if query_id in self.active_queries:
                    # Check again if stop was requested right before finishing
                    query_info = self.active_queries[query_id]
                    if query_info.stop_event.is_set():
                        logger.info(f"[{query_id}] Query was stopped externally before final cleanup.")
                    else:
                        # Only remove if not stopped externally
                        del self.active_queries[query_id]
                        logger.info(f"[{query_id}] Query execution finished and removed from active list.")
                else:
                    logger.info(f"[{query_id}] Query was already removed (likely by stop_query).")

    async def start_or_join_query(
        self,
        websocket: WebSocket,
        query: str,
        on_schema: Callable[[Dict[str, str]], Coroutine[Any, Any, None]],
        on_data: Callable[[List[Dict[str, Any]]], Coroutine[Any, Any, None]],
        on_error: Callable[[WebSocket, str], Coroutine[Any, Any, None]],
        on_finish: Callable[[WebSocket, str], Coroutine[Any, Any, None]],
        query_id: str | None = None,  # Allow externally provided ID
    ) -> str:
        """
        Starts a new Timeplus streaming query or attaches to an existing one.

        Generates a unique query_id based on the query string if not provided.
        Manages reference counting for identical concurrent queries.

        Args:
            websocket: The WebSocket context for the query.
            query: The SQL query string.
            on_schema: Async callback triggered once with the Perspective schema.
            on_data: Async callback triggered with chunks of data (List[Dict]).
            on_error: Async callback triggered on query execution errors.
            on_finish: Async callback triggered when the query stream ends normally.
            query_id: Optional external identifier for the query.

        Returns:
            The unique query_id for this query instance.

        Raises:
            TimeplusHandlerError: If shutdown is requested.
            TimeplusQueryError: If query validation fails (placeholder).
            TimeplusConnectionError: If the client cannot be created.
        """
        if self.shutdown_requested.is_set():
            raise TimeplusHandlerError("Cannot start query: Handler is shutting down.")

        # TODO: Add actual query validation if possible/needed

        # Use provided query_id or generate one (consider hashing for uniqueness)
        # For now, using the query string itself as the basis for grouping
        # A hash would be better for complex queries or if params are involved
        internal_query_id = query_id or hashlib.sha256(query.encode()).hexdigest()[:16]  # Example hash

        async with self.lock:
            if internal_query_id in self.active_queries:
                # Query already running, increment ref count and add callbacks
                query_info = self.active_queries[internal_query_id]
                query_info.ref_count += 1
                # Store the original callbacks and the websocket context
                query_info.callbacks.append(
                    QueryCallbacks(
                        on_schema=on_schema,
                        on_data=on_data,
                        on_error=on_error,  # type: ignore # Store original WS-expecting callback
                        on_finish=on_finish,  # type: ignore # Store original WS-expecting callback
                        websocket=websocket,  # Store associated websocket
                    )
                )
                logger.info(f"[{internal_query_id}] Attached to existing query. Ref count: {query_info.ref_count}")
                # Trigger on_schema immediately if schema is already known
                if query_info.schema:
                    # Schedule the callback to run soon, avoid blocking the lock
                    asyncio.create_task(on_schema(query_info.schema))
            else:
                # Start a new query
                logger.info(f"[{internal_query_id}] Starting new query instance.")
                # Store the original callbacks and the websocket context in a list
                callbacks = [
                    QueryCallbacks(
                        on_schema=on_schema,
                        on_data=on_data,
                        on_error=on_error,  # type: ignore
                        on_finish=on_finish,  # type: ignore
                        websocket=websocket,
                    )
                ]
                stop_event = asyncio.Event()
                # --- Await _handle_schema, call others directly to get wrappers ---
                handle_schema_wrapper = self._handle_schema(internal_query_id)  # No await
                handle_data_wrapper = self._handle_data(internal_query_id)  # No await needed here
                handle_error_wrapper = self._handle_error(internal_query_id)  # No await needed here
                handle_finish_wrapper = self._handle_finish(internal_query_id)  # No await needed here
                # --- End change ---
                task = asyncio.create_task(
                    self._run_query(
                        internal_query_id,
                        query,
                        # Pass the awaited result (the wrapper function)
                        on_schema=handle_schema_wrapper,
                        on_data=handle_data_wrapper,
                        on_error=handle_error_wrapper,
                        on_finish=handle_finish_wrapper,
                    ),
                    name=f"TimeplusQuery-{internal_query_id}",
                )
                self.active_queries[internal_query_id] = QueryInfo(
                    query=query,
                    ref_count=1,
                    task=task,
                    callbacks=callbacks,
                    stop_event=stop_event,
                    schema=None,  # Schema starts as unknown
                )

        return internal_query_id

    async def stop_or_leave_query(self, query_id: str) -> None:
        """
        Decrements the reference count for a query. If the count reaches zero,
        signals the query task to stop and removes it.
        """
        async with self.lock:
            if query_id not in self.active_queries:
                logger.warning(f"Attempted to stop non-existent query: {query_id}")
                return

            query_info = self.active_queries[query_id]
            query_info.ref_count -= 1
            logger.info(f"[{query_id}] Decremented ref count to {query_info.ref_count}")

            if query_info.ref_count <= 0:
                logger.info(f"[{query_id}] Ref count is zero. Signaling stop.")
                query_info.stop_event.set()  # Signal the task to stop
                # Task will clean itself up in _run_query's finally block
                # We remove it here to prevent new attachments
                del self.active_queries[query_id]
                logger.info(f"[{query_id}] Query removed from active list due to ref count zero.")
            else:
                # If ref count > 0, just log that it's still running
                logger.info(f"[{query_id}] Query still active with {query_info.ref_count} references.")

    # --- Internal Callback Handlers (for broadcasting to multiple listeners) ---

    # Convert to regular methods returning async wrappers
    def _handle_schema(self, query_id: str) -> Callable[[Dict[str, str]], Coroutine[Any, Any, None]]:
        async def wrapper(schema: Dict[str, str]) -> None:
            async with self.lock:
                query_info = self.active_queries.get(query_id)
                if query_info:
                    query_info.schema = schema  # Cache the schema
                    logger.info(f"[{query_id}] Schema received and cached.")
                    # Trigger callbacks for all current listeners
                    tasks = [cb.on_schema(schema) for cb in query_info.callbacks]
                    if tasks:
                        await asyncio.gather(*tasks, return_exceptions=True)
                        logger.debug(f"[{query_id}] Dispatched schema to {len(tasks)} listeners.")
                else:
                    logger.warning(f"[{query_id}] Received schema but query info not found (possibly stopped).")

        return wrapper

    def _handle_data(self, query_id: str) -> Callable[[List[Dict[str, Any]]], Coroutine[Any, Any, None]]:
        async def wrapper(data_chunk: List[Dict[str, Any]]) -> None:
            async with self.lock:
                query_info = self.active_queries.get(query_id)
                if query_info:
                    tasks = [cb.on_data(data_chunk) for cb in query_info.callbacks]
                    if tasks:
                        # Use gather to run callbacks concurrently, but handle exceptions
                        results = await asyncio.gather(*tasks, return_exceptions=True)
                        for i, result in enumerate(results):
                            if isinstance(result, Exception):
                                logger.error(f"[{query_id}] Error in on_data callback {i}: {result!s}")
                        logger.debug(f"[{query_id}] Dispatched data chunk to {len(tasks)} listeners.")
                else:
                    logger.warning(f"[{query_id}] Received data but query info not found (possibly stopped).")

        return wrapper

    def _handle_error(self, query_id: str) -> Callable[[str], Coroutine[Any, Any, None]]:
        async def wrapper(error_msg: str) -> None:
            async with self.lock:
                query_info = self.active_queries.get(query_id)
                if query_info:
                    tasks = []
                    for cb in query_info.callbacks:
                        if cb.websocket:  # Ensure websocket exists
                            # Call the original callback with websocket and message
                            tasks.append(cb.on_error(cb.websocket, error_msg))
                        else:
                            # Handle cases where WS might be None, maybe log?
                            logger.warning(f"[{query_id}] No websocket context for error callback.")
                    if tasks:
                        await asyncio.gather(*tasks, return_exceptions=True)
                        logger.debug(f"[{query_id}] Dispatched error message to {len(tasks)} listeners: {error_msg}")
                    # Optionally, mark the query as errored? Stop it? Decide policy.
                    # For now, just report to listeners. The _run_query task will terminate.
                else:
                    logger.warning(
                        f"[{query_id}] Received error but query info not found (possibly stopped). Error: {error_msg}"
                    )

        return wrapper

    def _handle_finish(self, query_id: str) -> Callable[[], Coroutine[Any, Any, None]]:
        async def wrapper() -> None:
            async with self.lock:
                query_info = self.active_queries.get(query_id)
                if query_info:
                    tasks = []
                    for cb in query_info.callbacks:
                        if cb.websocket:
                            # Call the original callback with websocket and query_id
                            tasks.append(cb.on_finish(cb.websocket, query_id))
                        else:
                            logger.warning(f"[{query_id}] No websocket context for finish callback.")
                    if tasks:
                        await asyncio.gather(*tasks, return_exceptions=True)
                        logger.debug(f"[{query_id}] Dispatched finish signal to {len(tasks)} listeners.")
                else:
                    logger.warning(f"[{query_id}] Received finish signal but query info not found (possibly stopped).")
            # The _run_query finally block handles removal from active_queries

        return wrapper

    async def shutdown(self) -> None:
        """Gracefully shuts down all active queries and releases resources."""
        logger.info("Initiating TimeplusStreamingHandler shutdown...")
        self.shutdown_requested.set()

        async with self.lock:
            active_query_ids = list(self.active_queries.keys())
            if not active_query_ids:
                logger.info("No active queries to shut down.")
                return

            logger.info(f"Signaling stop for {len(active_query_ids)} active queries: {active_query_ids}")
            tasks_to_wait = []
            for query_id in active_query_ids:
                query_info = self.active_queries.get(query_id)
                if query_info:
                    query_info.stop_event.set()  # Signal stop
                    tasks_to_wait.append(query_info.task)
                    # Clear callbacks to prevent further processing during shutdown
                    query_info.callbacks.clear()

            # Clear the main dictionary immediately after signaling
            self.active_queries.clear()

        # Wait for tasks to complete outside the lock
        if tasks_to_wait:
            logger.info(f"Waiting for {len(tasks_to_wait)} query tasks to finish...")
            results = await asyncio.gather(*tasks_to_wait, return_exceptions=True)
            for i, result in enumerate(results):
                if isinstance(result, asyncio.CancelledError):
                    logger.info(f"Query task {active_query_ids[i]} was cancelled.")
                elif isinstance(result, Exception):
                    logger.error(f"Error during shutdown of query task {active_query_ids[i]}: {result!s}")
                else:
                    logger.info(f"Query task {active_query_ids[i]} finished gracefully.")

        logger.info("TimeplusStreamingHandler shutdown complete.")
