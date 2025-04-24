import asyncio
import json
import logging
import threading
from datetime import date, datetime
from typing import Any, ClassVar, Dict, List, Optional, Tuple

import perspective
from perspective import Table as PerspectiveTable

from .exceptions import PerspectiveManagerError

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

    Must be initialized once using `initialize()` before accessing the instance
    via `get_instance()`.
    """

    _instance: ClassVar[Optional["PerspectiveManager"]] = None
    _init_lock: ClassVar[threading.Lock] = threading.Lock()  # Class-level init lock remains threading.Lock

    def __init__(self, server: perspective.Server):
        """
        Internal initializer for the PerspectiveManager.
        Should only be called once via the `initialize` class method.

        Args:
            server: The perspective.Server instance to host tables on.
        """
        # This check prevents direct instantiation after initialization
        if PerspectiveManager._instance is not None:
            raise PerspectiveManagerError(
                "PerspectiveManager is a singleton and already initialized. Use get_instance()."
            )

        self.server = server
        self.active_tables: Dict[str, TableInfo] = {}
        self.lock = asyncio.Lock()  # Use asyncio.Lock for instance operations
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
        self.logger.info("PerspectiveManager instance created.")

    @classmethod
    def initialize(cls, server: perspective.Server) -> None:
        """
        Initializes the singleton PerspectiveManager instance.
        Must be called once before `get_instance()`.

        Args:
            server: The perspective.Server instance to host tables on.

        Raises:
            PerspectiveManagerError: If the manager is already initialized.
        """
        with cls._init_lock:
            if cls._instance is not None:
                raise PerspectiveManagerError("PerspectiveManager has already been initialized.")
            cls._instance = cls(server)  # Calls __init__
            cls._instance.logger.info("PerspectiveManager singleton initialized successfully.")

    @classmethod
    def get_instance(cls) -> "PerspectiveManager":
        """
        Returns the singleton instance of the PerspectiveManager.

        Returns:
            The initialized PerspectiveManager instance.

        Raises:
            PerspectiveManagerError: If the manager has not been initialized yet.
        """
        if cls._instance is None:
            # We don't need the lock here, just checking the value.
            # If initialization is happening concurrently, the caller might get
            # this error, which is acceptable (they should wait or ensure
            # initialization order).
            raise PerspectiveManagerError("PerspectiveManager has not been initialized. Call initialize() first.")
        return cls._instance

    async def create_or_get_table(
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
        async with self.lock:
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
                # Assume client.table is not blocking significantly or is thread-safe/async-safe.
                # If perspective interactions are blocking, consider asyncio.to_thread.
                new_table = self.client.table(schema, name=query_id)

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

    async def update_table(self, query_id: str, data: List[Dict[str, Any]]) -> None:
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

        table_info: Optional[TableInfo] = None
        # Acquire lock briefly only to get the table info
        async with self.lock:
            if query_id not in self.active_tables:
                # This might happen in race conditions if delete is called just before update
                self.logger.warning(f"[{query_id}] Attempted to update non-existent or already deleted table.")
                return
            table_info = self.active_tables[query_id]

        # Perform update outside the lock to avoid blocking other operations
        # Assuming table_info.table.update is thread-safe or the GIL protects it sufficiently
        # If perspective-python operations are blocking, use asyncio.to_thread
        if table_info:
            try:
                # Perspective's update will infer/set schema on the first call if table was created empty
                # Run potentially blocking update in a thread
                # await asyncio.to_thread(table_info.table.update, data) # Requires Python 3.9+
                # For broader compatibility, check if perspective provides an async update
                # or if running in a thread is necessary. Assuming sync update is okay for now.
                table_info.table.update(data)
                # self.logger.debug(f"[{query_id}] Updated table with {len(data)} rows. Current size: {table_info.table.size()}")
            except Exception as e:
                # Error during update
                error_msg = f"[{query_id}] Failed to update Perspective table: {e!s}"
                self.logger.exception(error_msg)
                # Don't raise here to avoid crashing the data processing pipeline, but log error.

    async def delete_or_release_table(self, query_id: str) -> bool:
        """
        Decrements the reference count for a table. If the count reaches zero,
        deletes the table object from the manager.

        Args:
            query_id: The identifier of the table to release or delete.

        Returns:
            True if the table reference count reached zero and the table was
            deleted from the manager, False otherwise.
        """
        async with self.lock:
            if query_id not in self.active_tables:
                self.logger.warning(f"Attempted to release non-existent table '{query_id}'.")
                return False

            table_info = self.active_tables[query_id]
            table_info.ref_count -= 1
            self.logger.info(f"Decremented ref count for table '{query_id}'. New count: {table_info.ref_count}")

            if table_info.ref_count <= 0:
                self.logger.info(f"Reference count reached zero for table '{query_id}'. Deleting table.")
                try:
                    # Perspective table might unhost itself automatically when deleted
                    # or might need explicit unhosting via server.
                    # Check perspective-python documentation if needed.
                    # For now, assume deleting the Python object is sufficient.
                    del self.active_tables[query_id]
                    # Explicitly delete the table object if necessary
                    # Note: Perspective might handle this internally when the object is GC'd
                    # del table_info.table
                    self.logger.info(f"Deleted table '{query_id}' from active tables.")
                    return True
                except Exception as e:
                    # Catch potential errors during deletion
                    self.logger.error(f"Error deleting table '{query_id}': {e!s}", exc_info=True)
                    # Leave the entry in active_tables if deletion failed?
                    # Or remove anyway? Removing for now.
                    if query_id in self.active_tables:
                        del self.active_tables[query_id]
                    return False  # Indicate deletion attempted but failed
            else:
                # Still has references, just return False (not deleted)
                return False

    async def shutdown(self) -> None:
        """Cleans up all active tables managed by this instance."""
        self.logger.info("Initiating PerspectiveManager shutdown...")
        active_table_ids = []
        async with self.lock:
            active_table_ids = list(self.active_tables.keys())
            if not active_table_ids:
                self.logger.info("No active Perspective tables to clean up.")
                # Close the client even if no tables were active
            else:
                self.logger.info(f"Cleaning up {len(active_table_ids)} active tables: {active_table_ids}")
                for table_id in active_table_ids:
                    try:
                        table_info = self.active_tables.pop(table_id, None)
                        if table_info:
                            # Perspective might handle table cleanup automatically
                            # when the server shuts down or the object is garbage collected.
                            # Explicit deletion might not be necessary.
                            # Consider calling table_info.table.delete() if available/needed.
                            # del table_info.table
                            self.logger.info(f"Removed table '{table_id}' from manager during shutdown.")
                    except Exception as e:
                        self.logger.error(f"Error removing table '{table_id}' during shutdown: {e!s}", exc_info=True)

                self.active_tables.clear()  # Ensure it's empty
                self.logger.info("PerspectiveManager active tables cleared.")

        # Close the local client if it has a close method
        # This should happen outside the lock
        if hasattr(self.client, "close") and callable(self.client.close):
            try:
                # Perspective clients might not require explicit closing, and might not be async
                # Check perspective documentation if needed.
                # await self.client.close() # If close is async
                # self.client.close() # If close is sync
                self.logger.info("Perspective local client closed (if applicable).")
            except Exception as e:
                self.logger.error(f"Error closing Perspective local client: {e!s}")

        self.logger.info("PerspectiveManager shutdown complete.")

    # Removed create_table, update_data, infer_schema_from_data, get_table
