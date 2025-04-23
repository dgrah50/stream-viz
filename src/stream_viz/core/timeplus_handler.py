import asyncio
import logging
from collections.abc import Iterator
from typing import Any, Callable

import pandas as pd
from proton_driver import client

from stream_viz.core.data_utils import StreamingDataFrameBuilder


class TimeplusHandlerError(Exception):
    """Exception raised for errors in the TimeplusHandler."""

    pass


class TimeplusHandler:
    """
    Handles interaction with the Timeplus API using proton-driver.

    This class is responsible for:
    - Submitting SQL queries to Timeplus
    - Creating streaming queries
    - Streaming data from Timeplus to the Perspective table
    """

    def __init__(self, host: str, port: int, workspace: str = "default") -> None:
        """
        Initialize the TimeplusHandler.

        Args:
            host: Timeplus host address
            port: Timeplus port
        """
        self.host: str = host
        self.port: int = port
        self.timeplus_client: client.Client | None = None
        self.streaming_task: asyncio.Task[None] | None = None
        self.logger: logging.Logger = logging.getLogger(__name__)

        # Initialize the client
        self._initialize_client()

    def _initialize_client(self):
        """Initialize the Timeplus client."""
        try:
            self.timeplus_client = client.Client(host=self.host, port=self.port)
            self.logger.info(f"Initialized Timeplus client for {self.host}:{self.port}")
        except Exception as e:
            error_msg = f"Failed to initialize Timeplus client: {e!s}"
            self.logger.exception(error_msg)
            self.timeplus_client = None
            raise TimeplusHandlerError(error_msg) from e

    async def validate_query(self, sql: str) -> bool:
        """
        Validate a SQL query with Timeplus.

        Args:
            sql: SQL query to validate

        Returns:
            True if the query is valid, False otherwise

        Raises:
            TimeplusHandlerError: If the validation request fails or client is not initialized
        """
        if not self.timeplus_client:
            self.logger.error("Timeplus client not initialized. Cannot validate query.")
            return False
        try:
            # Use a simple execution to validate the query syntax
            # This will raise an exception if the query is invalid
            self.timeplus_client.execute(f"EXPLAIN {sql}")
            self.logger.info(f"Query validated successfully: {sql}")
            return True
        except Exception as e:
            self.logger.warning(f"Query validation failed: {e!s}")
            return False

    async def start_streaming(self, sql: str, data_callback: Callable[[list[dict[str, Any]]], None]) -> None:
        """
        Start streaming data from a Timeplus query.

        Args:
            sql: SQL query to stream data from
            data_callback: Callback function to process received data

        Raises:
            TimeplusHandlerError: If streaming fails to start
        """
        if not self.timeplus_client:
            error_msg = "Timeplus client not initialized. Cannot start streaming."
            self.logger.error(error_msg)
            raise TimeplusHandlerError(error_msg)

        # Stop any existing streaming task first
        await self.stop_streaming()

        # Create a streaming task, passing sql instead of query_id
        self.streaming_task = asyncio.create_task(self._stream_data(sql, data_callback))
        self.logger.info(f"Started streaming task for SQL: {sql[:100]}...")  # Log truncated SQL

    async def _stream_data(self, sql: str, data_callback: Callable[[list[dict[str, Any]]], None]) -> None:
        """
        Stream data from a Timeplus query and process it with the callback.

        Args:
            sql: SQL query to stream data from
            data_callback: Callback function to process received data
        """
        if not self.timeplus_client:
            self.logger.error("Timeplus client not initialized during streaming.")
            return  # Cannot proceed without client

        try:
            self.logger.info(f"Executing streaming query: {sql}")
            # Execute the streaming query, check for None
            stream_data = self.timeplus_client.execute_iter(sql, with_column_types=True)

            # Get column types from the first result
            column_types = next(stream_data)

            # Create a data builder with the column types
            builder = StreamingDataFrameBuilder(column_types)

            # Process the streaming data
            buffer = []
            batch_size = 1  # Process data in batches

            # Ensure current_task() exists before calling cancelled()
            current_task = asyncio.current_task()

            for row in stream_data:
                self.logger.debug(f"Processing item from stream_data: type={type(row)}, value={row!r}")
                # Check cancellation correctly
                if current_task and current_task.cancelled():
                    self.logger.info("Streaming task cancelled")
                    break

                try:
                    # Convert row to dictionary
                    row_dict = dict(zip(builder.column_names, row))

                    # Add to buffer
                    buffer.append(row_dict)

                    # Process data in batches
                    if len(buffer) >= batch_size:
                        data_callback(buffer)
                        buffer = []
                except Exception as e:
                    self.logger.error(f"Error processing stream data row: {e!s}")

                # Yield to the event loop to allow scheduled tasks (like _handle_timeplus_data) to run
                await asyncio.sleep(0)

            # Process any remaining data
            if buffer:
                data_callback(buffer)

        except StopIteration:
            self.logger.info("Streaming query returned no results initially.")
        except asyncio.CancelledError:
            self.logger.info("Streaming task was cancelled")
        except Exception as e:
            self.logger.exception(f"Streaming error for SQL '{sql}': {e!s}")
            # We don't re-raise here to prevent the task from crashing

    async def stop_streaming(self) -> None:
        """Stop the current streaming task if it exists."""
        if self.streaming_task and not self.streaming_task.done():
            self.streaming_task.cancel()
            try:
                await self.streaming_task
            except asyncio.CancelledError:
                self.logger.info("Streaming task successfully cancelled.")
            except Exception as e:
                # Log errors during cancellation if needed
                self.logger.exception(f"Error awaiting cancelled streaming task: {e}")
            finally:
                self.streaming_task = None
                self.logger.info("Stopped and cleaned up streaming task")
        else:
            self.logger.info("No active streaming task to stop.")

    def get_column_types(self, sql: str) -> list[tuple[str, str]]:
        """
        Get column types for a query.

        Args:
            sql: SQL query

        Returns:
            List of (column_name, column_type) tuples

        Raises:
            TimeplusHandlerError: If getting column types fails or client not initialized
        """
        if not self.timeplus_client:
            error_msg = "Timeplus client not initialized. Cannot get column types."
            self.logger.error(error_msg)
            raise TimeplusHandlerError(error_msg)

        try:
            # Execute the query with LIMIT 0 to get column types without data
            # Add check for None
            result = self.timeplus_client.execute_iter(f"{sql} LIMIT 0")
            column_types = next(result)
            return column_types
        except StopIteration:
            # Handle case where even LIMIT 0 returns nothing (e.g., empty table)
            self.logger.warning(f"Query '{sql} LIMIT 0' returned no header row for types.")
            return []
        except Exception as e:
            error_msg = f"Failed to get column types for SQL '{sql}': {e!s}"
            self.logger.error(error_msg)
            raise TimeplusHandlerError(error_msg) from e

    def execute_query(self, sql: str) -> Iterator[Any]:
        """
        Execute a query and return an iterator of results.

        Args:
            sql: SQL query to execute

        Returns:
            Iterator of query results

        Raises:
            TimeplusHandlerError: If the query execution fails or client not initialized
        """
        if not self.timeplus_client:
            error_msg = "Timeplus client not initialized. Cannot execute query."
            self.logger.error(error_msg)
            raise TimeplusHandlerError(error_msg)

        try:
            # Execute the query, check for None
            return self.timeplus_client.execute_iter(sql)
        except Exception as e:
            error_msg = f"Failed to execute query '{sql}': {e!s}"
            self.logger.error(error_msg)
            raise TimeplusHandlerError(error_msg) from e

    def query_to_dataframe(self, sql: str) -> pd.DataFrame:
        """
        Execute a query and return results as a pandas DataFrame.

        Args:
            sql: SQL query to execute

        Returns:
            pandas DataFrame with query results

        Raises:
            TimeplusHandlerError: If the query execution fails or client not initialized
        """
        if not self.timeplus_client:
            error_msg = "Timeplus client not initialized. Cannot query to DataFrame."
            self.logger.error(error_msg)
            # Return empty DataFrame or raise error? Raising seems more consistent.
            raise TimeplusHandlerError(error_msg)

        try:
            # Add check for None
            return self.timeplus_client.query_dataframe(sql)
        except Exception as e:
            error_msg = f"Failed to execute query to DataFrame '{sql}': {e!s}"
            self.logger.exception(error_msg)
            raise TimeplusHandlerError(error_msg) from e
