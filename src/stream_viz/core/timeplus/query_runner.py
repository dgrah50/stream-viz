import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from proton_driver import client

from .exceptions import TimeplusConnectionError
from .schemas import convert_timeplus_schema_to_perspective

logger = logging.getLogger(__name__)

# Type Aliases for Callbacks
SchemaCallback = Callable[[dict[str, str]], Awaitable[None]]
DataCallback = Callable[[list[dict[str, Any]]], Awaitable[None]]
ErrorCallback = Callable[[Exception], Awaitable[None]]
FinishCallback = Callable[[], Awaitable[None]]


class TimeplusQueryRunner:
    """
    Executes a single Timeplus streaming query using proton_driver.

    Handles client creation, stream iteration, data conversion,
    and invoking callbacks for schema, data, errors, and completion.
    """

    def __init__(
        self,
        query_id: str,
        host: str,
        port: int,
        query: str,
        on_schema: SchemaCallback,
        on_data: DataCallback,
        on_error: ErrorCallback,
        on_finish: FinishCallback,
    ) -> None:
        self.query_id = query_id
        self.host = host
        self.port = port
        self.query = query
        self._on_schema = on_schema
        self._on_data = on_data
        self._on_error = on_error
        self._on_finish = on_finish

        self._client: client.Client | None = None
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

        logger.info(f"[{self.query_id}] TimeplusQueryRunner initialized.")

    def _create_client(self) -> client.Client:
        """Creates and returns a proton_driver client instance."""
        if self._stop_event.is_set():
            raise TimeplusConnectionError(f"[{self.query_id}] Cannot create client, runner is stopping.")
        try:
            # Assuming direct connection is okay per instance for now
            new_client = client.Client(host=self.host, port=self.port)
            logger.info(f"[{self.query_id}] Initialized proton_driver client for {self.host}:{self.port}")
            return new_client
        except Exception as e:
            error_msg = f"[{self.query_id}] Failed to initialize proton_driver client: {e!s}"
            logger.exception(error_msg)
            raise TimeplusConnectionError(error_msg) from e

    async def run(self) -> None:
        """
        Connects to Timeplus, executes the query, and streams results.

        Invokes callbacks for schema, data, errors, and completion.
        """
        if self._task is not None:
            logger.warning(f"[{self.query_id}] Run called but task already exists.")
            return  # Or raise an error?

        self._task = asyncio.create_task(self._execute_stream(), name=f"TimeplusRunner-{self.query_id}")
        logger.info(f"[{self.query_id}] Created execution task.")
        # We don't await the task here, the caller (manager) will handle it if needed.

    async def _execute_stream(self) -> None:
        """The core logic for running the query stream."""
        try:
            self._client = self._create_client()
            logger.info(f"[{self.query_id}] Starting Timeplus query execution: {self.query[:100]}...")

            stream = self._client.execute_iter(self.query, with_column_types=True)
            logger.debug(f"[{self.query_id}] Stream object obtained.")

            # --- Schema Handling ---
            header = next(stream)
            column_names: list[str] = [col[0] for col in header]
            column_types: list[str] = [col[1] for col in header]
            schema_info = list(zip(column_names, column_types))
            perspective_schema = convert_timeplus_schema_to_perspective(schema_info)
            logger.debug(f"[{self.query_id}] Parsed Perspective schema: {perspective_schema}")

            await self._on_schema(perspective_schema)  # Await schema callback
            logger.info(f"[{self.query_id}] Schema callback completed.")
            # --- End Schema Handling ---

            # --- Data Streaming ---
            for data in stream:
                if self._stop_event.is_set():
                    logger.info(f"[{self.query_id}] Stop event detected during data streaming.")
                    break  # Exit loop gracefully

                if not column_names:
                    logger.warning(f"[{self.query_id}] Skipping data row due to missing column names.")
                    continue
                if not data:
                    logger.debug(f"[{self.query_id}] Received empty data chunk.")
                    continue

                # Convert row (tuple) or chunk (list of tuples) to List[Dict]
                data_list = data if isinstance(data, list) else [data]
                try:
                    data_dicts = [dict(zip(column_names, row)) for row in data_list]
                except Exception as conversion_e:
                    logger.error(f"[{self.query_id}] Error converting data row/chunk: {conversion_e}", exc_info=True)
                    await self._on_error(conversion_e)  # Notify caller of conversion error
                    break  # Stop processing this query

                if data_dicts:
                    logger.debug(f"[{self.query_id}] Received data chunk with {len(data_dicts)} records.")
                    await self._on_data(data_dicts)  # Await data callback

            # --- End Data Streaming ---

            # Loop finished (normally or by break)
            if not self._stop_event.is_set():
                logger.info(f"[{self.query_id}] Query stream finished normally.")
                await self._on_finish()  # Await finish callback
            else:
                logger.info(f"[{self.query_id}] Query stream stopped externally.")
                # Do we need a specific callback for external stop vs normal finish?
                # For now, assuming _on_finish is not called on external stop.

        except StopIteration:
            logger.info(f"[{self.query_id}] Query stream ended (StopIteration). Assuming normal finish.")
            # This might happen if the query returns no data, only a header.
            if not self._stop_event.is_set():
                await self._on_finish()

        except Exception as e:
            error_msg = f"[{self.query_id}] Error during query execution: {e!s}"
            logger.exception(error_msg)  # Log with stack trace
            # Ensure stop event is set in case of error
            self._stop_event.set()
            await self._on_error(e)  # Await error callback
        finally:
            # Cleanup client resources (if necessary, depends on proton_driver)
            if self._client:
                try:
                    # If proton_driver client has a close method:
                    # self._client.close() # If sync
                    # await asyncio.to_thread(self._client.close) # If sync needs thread
                    logger.debug(f"[{self.query_id}] proton_driver client resources released (if applicable).")
                except Exception as close_e:
                    logger.warning(f"[{self.query_id}] Error closing proton_driver client: {close_e!s}")
            self._client = None  # Ensure client is released
            logger.info(f"[{self.query_id}] Execution task finished.")

    async def stop(self) -> None:
        """Signals the running query stream to stop."""
        if not self._stop_event.is_set():
            logger.info(f"[{self.query_id}] Stop requested for query runner.")
            self._stop_event.set()
        else:
            logger.debug(f"[{self.query_id}] Stop requested but already stopping.")

        # Optionally, wait for the task to finish?
        # if self._task:
        #     try:
        #         await asyncio.wait_for(self._task, timeout=5.0) # Example wait
        #     except asyncio.TimeoutError:
        #         logger.warning(f"[{self.query_id}] Timeout waiting for task to stop.")
        #     except Exception as e:
        #          logger.error(f"[{self.query_id}] Error waiting for task stop: {e!s}")
        # self._task = None # Clear the task reference after stopping

    def is_running(self) -> bool:
        """Checks if the query execution task is currently running."""
        return self._task is not None and not self._task.done()
