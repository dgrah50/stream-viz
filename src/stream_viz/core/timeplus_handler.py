import asyncio
import logging
import threading
from collections.abc import Iterator
from typing import Any, Callable, Dict

import pandas as pd
from proton_driver import client

from stream_viz.core.data_utils import StreamingDataFrameBuilder


class TimeplusHandlerError(Exception):
    """Exception raised for errors in the TimeplusHandler."""

    pass


class QueryInfo:
    """Holds information about an active query."""

    def __init__(self, client: client.Client, task: asyncio.Task[None], ref_count: int):
        self.client = client
        self.task = task
        self.ref_count = ref_count


class TimeplusHandler:
    """
    Handles interaction with the Timeplus API using proton-driver.

    This class manages multiple concurrent streaming queries, identified by a query_id,
    and uses reference counting to share resources for identical queries.
    """

    def __init__(self, host: str, port: int) -> None:
        """
        Initialize the TimeplusHandler.

        Args:
            host: Timeplus host address
            port: Timeplus port
            # workspace: Timeplus workspace (currently unused by proton_driver)
        """
        self.host: str = host
        self.port: int = port
        # self.workspace: str = workspace  # Store workspace if needed later - Removed
        self.logger: logging.Logger = logging.getLogger(__name__)
        # Stores query_id -> QueryInfo
        self.active_queries: Dict[str, QueryInfo] = {}
        self.lock = threading.Lock()  # Protect access to active_queries

    def _create_client(self) -> client.Client:
        """Create a new Timeplus client instance."""
        try:
            # TODO: Add workspace handling if proton_driver supports it in the future
            new_client = client.Client(host=self.host, port=self.port)
            self.logger.info(f"Initialized new Timeplus client for {self.host}:{self.port}")
            return new_client
        except Exception as e:
            error_msg = f"Failed to initialize Timeplus client: {e!s}"
            self.logger.exception(error_msg)
            raise TimeplusHandlerError(error_msg) from e

    def _convert_timeplus_schema_to_perspective(self, column_types: list[tuple[str, str]]) -> Dict[str, str]:
        """Convert Timeplus column types to Perspective schema."""
        schema = {}
        for name, tp_type in column_types:
            tp_type_lower = tp_type.lower()
            if tp_type_lower.startswith("int") or tp_type_lower.startswith("uint"):
                schema[name] = "integer"
            elif tp_type_lower.startswith("float") or tp_type_lower.startswith("decimal"):
                schema[name] = "float"
            elif tp_type_lower.startswith("datetime"):
                schema[name] = "datetime"
            elif tp_type_lower == "bool":
                schema[name] = "boolean"
            elif tp_type_lower == "string" or tp_type_lower == "uuid":
                schema[name] = "string"
            # Add other mappings as needed (e.g., array, map)
            else:
                self.logger.warning(f"Unmapped Timeplus type '{tp_type}' for column '{name}'. Defaulting to string.")
                schema[name] = "string"  # Default fallback
        self.logger.debug(f"Converted Timeplus schema {column_types} to Perspective schema {schema}")
        return schema

    async def start_or_join_query(
        self,
        query_id: str,
        sql: str,
        schema_callback: Callable[[Dict[str, str]], None],
        data_callback: Callable[[list[dict[str, Any]]], None],
    ) -> None:
        """
        Starts a new streaming query or joins an existing one for the given query_id.

        Increments the reference count if joining an existing query. Creates a new
        Timeplus client and starts a streaming task if it's a new query.

        Args:
            query_id: Unique identifier for the query (e.g., hash of the SQL).
            sql: The SQL query to execute.
            schema_callback: The function to call with the converted schema.
            data_callback: The function to call with batches of received data.

        Raises:
            TimeplusHandlerError: If client creation or query execution fails.
        """
        with self.lock:
            if query_id in self.active_queries:
                # Query already running, increment ref count
                self.active_queries[query_id].ref_count += 1
                self.logger.info(
                    f"Joined existing query '{query_id}'. New ref count: {self.active_queries[query_id].ref_count}"
                )
                return  # No need to start a new client or task

            # New query, create client and start task
            self.logger.info(f"Starting new query '{query_id}' with SQL: {sql[:100]}...")
            try:
                new_client = self._create_client()
                # Use a partial or lambda to pass query_id and data_callback to the task
                task = asyncio.create_task(
                    self._run_query(query_id, sql, new_client, schema_callback, data_callback),
                    name=f"timeplus_stream_{query_id}",
                )
                self.active_queries[query_id] = QueryInfo(client=new_client, task=task, ref_count=1)
                self.logger.info(f"Successfully started query '{query_id}'. Ref count: 1")
            except Exception as e:
                error_msg = f"Failed to start query '{query_id}': {e!s}"
                self.logger.exception(error_msg)
                # Clean up client if created but task failed? Proton driver might not need explicit close?
                # Check proton_driver docs for client cleanup necessity. Assuming automatic for now.
                raise TimeplusHandlerError(error_msg) from e

    async def _run_query(
        self,
        query_id: str,
        sql: str,
        client_instance: client.Client,
        schema_callback: Callable[[Dict[str, str]], None],
        data_callback: Callable[[list[dict[str, Any]]], None],
    ) -> None:
        """
        The core task that runs a single streaming query and processes data.

        Args:
            query_id: Identifier for logging and error reporting.
            sql: SQL query to execute.
            client_instance: The TimeplusClient instance to use.
            schema_callback: Callback for sending the inferred Perspective schema.
            data_callback: Callback for processing data batches.
        """
        try:
            self.logger.info(f"[{query_id}] Executing streaming query: {sql}")
            stream_data = client_instance.execute_iter(sql, with_column_types=True)

            # Get column types from the first result
            column_types = next(stream_data)  # May raise StopIteration if no results

            # --- Schema Handling --- #
            try:
                perspective_schema = self._convert_timeplus_schema_to_perspective(column_types)
                schema_callback(perspective_schema)
                self.logger.info(f"[{query_id}] Schema processed and callback invoked.")
            except Exception as schema_e:
                self.logger.error(
                    f"[{query_id}] Error processing schema or calling schema_callback: {schema_e!s}", exc_info=True
                )
                # If schema processing fails, we cannot continue processing data reliably.
                return  # Stop the task
            # --- End Schema Handling ---

            builder = StreamingDataFrameBuilder(column_types)

            buffer = []
            batch_size = 100  # Process data in larger batches for efficiency
            current_task = asyncio.current_task()  # Get current task for cancellation check

            for row in stream_data:
                if current_task and current_task.cancelled():
                    self.logger.info(f"[{query_id}] Streaming task cancelled.")
                    break

                try:
                    row_dict = dict(zip(builder.column_names, row))
                    buffer.append(row_dict)

                    if len(buffer) >= batch_size:
                        data_callback(buffer)
                        buffer = []
                except Exception as e:
                    self.logger.error(f"[{query_id}] Error processing stream data row: {e!s}")

                # Yield to allow other tasks to run
                await asyncio.sleep(0)

            if buffer:  # Process remaining data
                data_callback(buffer)

        except StopIteration:
            self.logger.info(f"[{query_id}] Streaming query returned no initial header or data.")
        except asyncio.CancelledError:
            self.logger.info(f"[{query_id}] Streaming task was cancelled externally.")
        except Exception as e:
            # Log exceptions but don't kill the handler, just this query task
            self.logger.exception(f"[{query_id}] Streaming error for SQL '{sql}': {e!s}")
        finally:
            # Attempt cleanup? Proton driver might handle this automatically upon exit.
            # If explicit cleanup is needed, add client_instance.close() or similar here.
            self.logger.info(f"[{query_id}] Query task finished.")
            # We might need to remove the query from active_queries here if the task
            # ends unexpectedly, but stop_or_leave_query handles the ref count logic.

    async def stop_or_leave_query(self, query_id: str) -> None:
        """
        Decrements the reference count for a query. If the count reaches zero,
        stops the corresponding streaming task and cleans up resources.

        Args:
            query_id: The identifier of the query to stop or leave.
        """
        with self.lock:
            if query_id not in self.active_queries:
                self.logger.warning(f"Attempted to stop non-existent query '{query_id}'")
                return

            query_info = self.active_queries[query_id]
            query_info.ref_count -= 1
            self.logger.info(f"Decremented ref count for query '{query_id}'. New ref count: {query_info.ref_count}")

            if query_info.ref_count <= 0:
                self.logger.info(f"Ref count for query '{query_id}' reached zero. Stopping task and cleaning up.")
                # Cancel the task
                if query_info.task and not query_info.task.done():
                    query_info.task.cancel()
                    try:
                        # Wait for the task to acknowledge cancellation
                        await asyncio.wait_for(query_info.task, timeout=5.0)
                    except asyncio.CancelledError:
                        self.logger.info(f"[{query_id}] Task successfully cancelled.")
                    except asyncio.TimeoutError:
                        self.logger.warning(f"[{query_id}] Timeout waiting for task cancellation.")
                    except Exception as e:
                        self.logger.exception(f"[{query_id}] Error during task cancellation: {e}")

                # Clean up client? Check proton_driver documentation. Assuming no explicit close needed for now.
                # Example: query_info.client.close()

                # Remove from active queries
                del self.active_queries[query_id]
                self.logger.info(f"Removed query '{query_id}' from active queries.")

    # --- Methods below this line are kept from the original, adapt if necessary ---

    async def validate_query(self, sql: str) -> bool:
        """
        Validate a SQL query with Timeplus using a temporary client.

        Args:
            sql: SQL query to validate

        Returns:
            True if the query is valid, False otherwise

        Raises:
            TimeplusHandlerError: If the validation request fails
        """
        temp_client = None
        try:
            # Use a temporary client for validation
            temp_client = self._create_client()
            # Use a simple execution to validate the query syntax
            temp_client.execute(f"EXPLAIN {sql}")
            self.logger.info(f"Query validated successfully: {sql}")
            # Close temporary client? Check proton_driver docs.
            return True
        except Exception as e:
            self.logger.warning(f"Query validation failed for '{sql}': {e!s}")
            return False
        finally:
            # Ensure temporary client is cleaned up if necessary
            # if temp_client: temp_client.close()
            pass

    def get_column_types(self, sql: str) -> list[tuple[str, str]]:
        """
        Get column types for a query using a temporary client.

        Args:
            sql: SQL query

        Returns:
            List of (column_name, column_type) tuples

        Raises:
            TimeplusHandlerError: If getting column types fails
        """
        temp_client = None
        try:
            # Use a temporary client
            temp_client = self._create_client()
            # Execute the query with LIMIT 0 to get column types without data
            result = temp_client.execute_iter(f"{sql} LIMIT 0", with_column_types=True)
            column_types = next(result)
            # Close temporary client? Check proton_driver docs.
            return column_types
        except StopIteration:
            self.logger.warning(f"Query '{sql} LIMIT 0' returned no header row for types.")
            return []
        except Exception as e:
            error_msg = f"Failed to get column types for SQL '{sql}': {e!s}"
            self.logger.error(error_msg)
            # Close temporary client? Check proton_driver docs.
            raise TimeplusHandlerError(error_msg) from e
        finally:
            # Ensure temporary client is cleaned up if necessary
            # if temp_client: temp_client.close()
            pass

    def execute_query(self, sql: str) -> Iterator[Any]:
        """
        Execute a non-streaming query using a temporary client.

        Args:
            sql: SQL query to execute

        Returns:
            Iterator of query results

        Raises:
            TimeplusHandlerError: If the query execution fails
        """
        temp_client = None
        try:
            # Use a temporary client for one-off queries
            temp_client = self._create_client()
            self.logger.info(f"Executing non-streaming query: {sql[:100]}...")
            # Note: The iterator must be consumed before the temporary client is potentially closed.
            # This might be problematic if the caller doesn't consume it immediately.
            # Consider returning a list instead, or documenting this behaviour clearly.
            results = list(temp_client.execute_iter(sql))  # Consume immediately
            # Close temporary client? Check proton_driver docs.
            return iter(results)  # Return iterator over the collected list
        except Exception as e:
            error_msg = f"Failed to execute query '{sql}': {e!s}"
            self.logger.error(error_msg)
            # Close temporary client? Check proton_driver docs.
            raise TimeplusHandlerError(error_msg) from e
        finally:
            # Ensure temporary client is cleaned up if necessary
            # if temp_client: temp_client.close()
            pass

    def query_to_dataframe(self, sql: str) -> pd.DataFrame:
        """
        Execute a query and return results as a pandas DataFrame using a temporary client.

        Args:
            sql: SQL query to execute

        Returns:
            pandas DataFrame containing the query results

        Raises:
            TimeplusHandlerError: If the query execution fails
        """
        temp_client = None
        try:
            # Use a temporary client
            temp_client = self._create_client()
            self.logger.info(f"Executing query for DataFrame: {sql[:100]}...")
            # proton-driver's execute method might return directly suitable data
            # Assuming execute_iter needs to be used with header processing:
            results_iter = temp_client.execute_iter(sql, with_column_types=True)
            try:
                header = next(results_iter)  # Get header: list of (name, type)
                column_names: list[str] = [col[0] for col in header]
                data = list(results_iter)  # Consume the rest of the data
                # Close temporary client? Check proton_driver docs.
                return pd.DataFrame(data, columns=column_names)
            except StopIteration:
                # No results returned
                # Close temporary client? Check proton_driver docs.
                return pd.DataFrame()  # Return empty DataFrame
        except Exception as e:
            error_msg = f"Failed to execute query '{sql}' for DataFrame: {e!s}"
            self.logger.exception(error_msg)
            # Close temporary client? Check proton_driver docs.
            raise TimeplusHandlerError(error_msg) from e
        finally:
            # Ensure temporary client is cleaned up if necessary
            # if temp_client: temp_client.close()
            pass
