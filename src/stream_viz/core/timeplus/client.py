import logging
from collections.abc import Iterator
from typing import Any

import pandas as pd
from proton_driver import client

from .exceptions import TimeplusConnectionError, TimeplusQueryError

logger = logging.getLogger(__name__)


class TimeplusClient:
    """Handles non-streaming interaction with the Timeplus API."""

    def __init__(self, host: str, port: int) -> None:
        """
        Initialize the TimeplusClient.

        Args:
            host: Timeplus host address.
            port: Timeplus port.
        """
        self.host: str = host
        self.port: int = port

    def _create_client(self) -> client.Client:
        """Create a new Timeplus client instance for temporary use."""
        try:
            new_client = client.Client(host=self.host, port=self.port)
            logger.info(f"Initialized temporary Timeplus client for {self.host}:{self.port}")
            return new_client
        except Exception as e:
            error_msg = f"Failed to initialize Timeplus client: {e!s}"
            logger.exception(error_msg)
            # Wrap connection-specific errors
            raise TimeplusConnectionError(error_msg) from e

    async def validate_query(self, sql: str) -> bool:
        """
        Validate a SQL query with Timeplus using a temporary client.

        Args:
            sql: SQL query to validate.

        Returns:
            True if the query is valid, False otherwise.

        Raises:
            TimeplusConnectionError: If connecting to Timeplus fails.
            TimeplusQueryError: If the validation command fails.
        """
        temp_client = None
        try:
            temp_client = self._create_client()
            # Use a simple execution to validate the query syntax
            logger.debug(f"Validating query with EXPLAIN: {sql[:100]}...")
            # TODO: Confirm if proton_driver supports async execution here
            # Assuming execute is blocking for now, might need asyncio.to_thread
            temp_client.execute(f"EXPLAIN {sql}")
            logger.info(f"Query validated successfully: {sql[:100]}...")
            return True
        except TimeplusConnectionError:  # Re-raise connection errors
            raise
        except Exception as e:
            logger.warning(f"Query validation failed for '{sql[:100]}...': {e!s}")
            # Return False for validation failures, don't raise TimeplusQueryError here
            return False
        finally:
            # TODO: Check if proton_driver clients need explicit closing.
            # Assuming not for now.
            # if temp_client: temp_client.close()
            pass

    def get_column_types(self, sql: str) -> list[tuple[str, str]]:
        """
        Get column types for a query using a temporary client.

        Args:
            sql: SQL query.

        Returns:
            List of (column_name, column_type) tuples.

        Raises:
            TimeplusConnectionError: If connecting to Timeplus fails.
            TimeplusQueryError: If getting column types fails.
        """
        temp_client = None
        try:
            temp_client = self._create_client()
            logger.debug(f"Getting column types with LIMIT 0: {sql[:100]}...")
            # Execute the query with LIMIT 0 to get column types without data
            result = temp_client.execute_iter(f"{sql} LIMIT 0", with_column_types=True)
            column_types = next(result)
            return column_types
        except StopIteration:
            logger.warning(f"Query '{sql[:100]}... LIMIT 0' returned no header row for types.")
            return []
        except TimeplusConnectionError:  # Re-raise connection errors
            raise
        except Exception as e:
            error_msg = f"Failed to get column types for SQL '{sql[:100]}...': {e!s}"
            logger.exception(error_msg)
            raise TimeplusQueryError(error_msg) from e
        finally:
            # if temp_client: temp_client.close()
            pass

    def execute_query(self, sql: str) -> Iterator[Any]:
        """
        Execute a non-streaming query using a temporary client.

        Args:
            sql: SQL query to execute.

        Returns:
            Iterator of query results (consumed immediately into a list).

        Raises:
            TimeplusConnectionError: If connecting to Timeplus fails.
            TimeplusQueryError: If the query execution fails.
        """
        temp_client = None
        try:
            temp_client = self._create_client()
            logger.info(f"Executing non-streaming query: {sql[:100]}...")
            # Consume immediately into a list as the client is temporary.
            results = list(temp_client.execute_iter(sql))
            return iter(results)
        except TimeplusConnectionError:  # Re-raise connection errors
            raise
        except Exception as e:
            error_msg = f"Failed to execute query '{sql[:100]}...': {e!s}"
            logger.exception(error_msg)
            raise TimeplusQueryError(error_msg) from e
        finally:
            # if temp_client: temp_client.close()
            pass

    def query_to_dataframe(self, sql: str) -> pd.DataFrame:
        """
        Execute a query and return results as a pandas DataFrame.

        Args:
            sql: SQL query to execute.

        Returns:
            pandas DataFrame containing the query results.

        Raises:
            TimeplusConnectionError: If connecting to Timeplus fails.
            TimeplusQueryError: If the query execution fails or result processing fails.
        """
        temp_client = None
        try:
            temp_client = self._create_client()
            logger.info(f"Executing query for DataFrame: {sql[:100]}...")
            results_iter = temp_client.execute_iter(sql, with_column_types=True)
            try:
                header = next(results_iter)  # Get header: list of (name, type)
                column_names: list[str] = [col[0] for col in header]
                data = list(results_iter)  # Consume the rest of the data
                # Explicitly create Index for strict type checking
                return pd.DataFrame(data, columns=pd.Index(column_names))
            except StopIteration:
                logger.warning(f"Query '{sql[:100]}...' returned no data for DataFrame.")
                return pd.DataFrame()  # Return empty DataFrame
        except TimeplusConnectionError:  # Re-raise connection errors
            raise
        except Exception as e:
            error_msg = f"Failed to execute query '{sql[:100]}...' for DataFrame: {e!s}"
            logger.exception(error_msg)
            raise TimeplusQueryError(error_msg) from e
        finally:
            # if temp_client: temp_client.close()
            pass
