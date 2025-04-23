import asyncio
import json
import logging
import threading
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

import perspective
from perspective import Table as PerspectiveTable


class PerspectiveManagerError(Exception):
    """Exception raised for errors in the PerspectiveManager."""

    pass


old = json.JSONEncoder.default


# Fix linter error: Correct signature for JSONEncoder.default
def new_encoder(self: json.JSONEncoder, o: Any) -> Any:
    if isinstance(o, datetime) or isinstance(o, date):
        return o.isoformat()
    else:
        return old(self, o)


json.JSONEncoder.default = new_encoder


class TableInfo:
    """Holds information about an active Perspective table."""

    def __init__(self, table: perspective.Table, ref_count: int):
        self.table = table
        self.ref_count = ref_count


class PerspectiveManager:
    """
    Manages multiple Perspective Table instances hosted on a central server,
    identified by query_id and managed with reference counting.
    """

    def __init__(self, server: perspective.Server):
        """
        Initialize the PerspectiveManager.

        Args:
            server: The perspective.Server instance to host tables on.
        """
        self.server = server
        self.active_tables: Dict[str, TableInfo] = {}
        self.lock = threading.Lock()
        self.logger = logging.getLogger(__name__)
        # Get the current event loop for the client callback
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            # Create a new loop if none exists (e.g., in a thread without a running loop)
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        # Create a local client from the server
        self.client = server.new_local_client(loop_callback=loop.call_soon_threadsafe)

    def create_or_get_table(
        self, query_id: str, schema: Dict[str, str]
    ) -> Tuple[str, Optional[PerspectiveTable], bool]:
        """
        Creates a new Perspective table for the query_id with the provided schema,
        or returns the existing one, incrementing its reference count.

        Args:
            query_id: The unique identifier for the table (e.g., query hash).
            schema: The Perspective schema (required for new tables).

        Returns:
            A tuple containing:
            - query_id (str): The table name.
            - table (Optional[perspective.Table]): The created table instance if new, None otherwise.
            - created_new (bool): True if a new table was created, False otherwise.

        Raises:
            PerspectiveManagerError: If table creation fails.
        """
        with self.lock:
            if query_id in self.active_tables:
                # Table exists, increment ref count
                self.active_tables[query_id].ref_count += 1
                self.logger.info(
                    f"Incremented ref count for table '{query_id}'. New count: {self.active_tables[query_id].ref_count}"
                )
                # Return existing table name, None for table, indicate not created
                return query_id, None, False

            # Table does not exist, create it
            self.logger.info(f"Creating new table for query_id '{query_id}' with schema: {schema}")
            try:
                # Create the table using the local client and provided schema.
                new_table = self.client.table(schema, name=query_id)  # Use client to create table with schema

                # Store TableInfo with ref_count = 1
                self.active_tables[query_id] = TableInfo(table=new_table, ref_count=1)
                self.logger.info(f"Created new table object '{query_id}'. Ref count: 1")

                # Return name, table instance, and indication that it was created
                return query_id, new_table, True

            except Exception as e:
                error_msg = f"Failed to create Perspective table '{query_id}': {e!s}"
                self.logger.exception(error_msg)
                # Remove from active_tables if creation failed mid-way
                if query_id in self.active_tables:
                    del self.active_tables[query_id]
                raise PerspectiveManagerError(error_msg) from e

    def update_table(self, query_id: str, data: List[Dict[str, Any]]) -> None:
        """
        Update the Perspective Table associated with the query_id with new data.
        Perspective handles schema creation on the first update to an empty table.

        Args:
            query_id: The identifier for the table to update.
            data: List of dictionaries containing the data to add.

        Raises:
            PerspectiveManagerError: If the table doesn't exist or the update fails.
        """
        if not data:
            self.logger.debug(f"[{query_id}] No data provided for table update")
            return

        with self.lock:
            if query_id not in self.active_tables:
                # This might happen in race conditions if delete is called just before update
                self.logger.warning(f"[{query_id}] Attempted to update non-existent or already deleted table.")
                return

            table_info = self.active_tables[query_id]

        # Perform update outside the lock to avoid blocking other operations
        try:
            # Perspective's update will infer/set schema on the first call if table was created empty
            table_info.table.update(data)
            # self.logger.debug(f"[{query_id}] Updated table with {len(data)} rows. Current size: {table_info.table.size()}")
        except Exception as e:
            # Error during update - table might be in an inconsistent state?
            error_msg = f"[{query_id}] Failed to update Perspective table: {e!s}"
            self.logger.exception(error_msg)
            # Don't raise here to avoid crashing the data processing pipeline, but log error.
            # Consider adding more robust error handling or state management if needed.

    def infer_schema_from_data(self, data: List[Dict[str, Any]]) -> Dict[str, str]:
        """
        Infer a Perspective schema from sample data.

        Args:
            data: Sample data to infer schema from

        Returns:
            Dictionary mapping column names to Perspective types
        """
        if not data or not isinstance(data[0], dict):
            raise PerspectiveManagerError("Cannot infer schema: Invalid data format")

        sample = data[0]
        schema = {}

        for key, value in sample.items():
            if isinstance(value, int):
                schema[key] = "integer"
            elif isinstance(value, float):
                schema[key] = "float"
            elif isinstance(value, bool):
                schema[key] = "boolean"
            elif isinstance(value, str):
                # Try to detect if it's a date string
                if any(date_indicator in key.lower() for date_indicator in ["date", "time", "timestamp"]):
                    schema[key] = "datetime"
                else:
                    schema[key] = "string"
            else:
                # Default to string for complex types
                schema[key] = "string"

        self.logger.info(f"Inferred schema from data: {schema}")
        return schema

    def delete_or_release_table(self, query_id: str) -> bool:
        """
        Decrements the reference count for a table. If the count reaches zero,
        deletes the table object from the manager.

        Args:
            query_id: The identifier of the table to release or delete.

        Returns:
            True if the table reference count reached zero and the table was
            deleted from the manager, False otherwise.
        """
        deleted = False
        table_to_delete = None
        with self.lock:
            if query_id not in self.active_tables:
                self.logger.warning(f"Attempted to delete or release non-existent table '{query_id}'")
                return False  # Indicate not deleted

            table_info = self.active_tables[query_id]
            table_info.ref_count -= 1
            self.logger.info(f"Decremented ref count for table '{query_id}'. New count: {table_info.ref_count}")

            if table_info.ref_count <= 0:
                self.logger.info(f"Ref count for table '{query_id}' reached zero. Deleting.")
                table_to_delete = table_info.table  # Keep ref for deletion outside lock
                del self.active_tables[query_id]
                deleted = True
                self.logger.info(f"Removed table '{query_id}' from active tables.")

        # Perform actual table deletion outside the lock
        if table_to_delete:
            try:
                # Explicitly delete the table object to free resources
                table_to_delete.delete()
                self.logger.info(f"Deleted table object '{query_id}'.")
            except Exception as e:
                # Log error during deletion, but manager state is already updated
                self.logger.exception(f"Error during table object deletion for '{query_id}': {e!s}")
                # Still return True as it was removed from the manager

        return deleted  # Return whether it was removed from the manager

    # Removed create_table, update_data, infer_schema_from_data, get_table
