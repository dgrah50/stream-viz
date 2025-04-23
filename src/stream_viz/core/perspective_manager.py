import asyncio
import json
import logging
from datetime import date, datetime
from typing import Any, Dict, List, Optional

import perspective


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


class PerspectiveManager:
    """
    Manages Perspective Table instances and their schemas, hosting them on a central server.

    This class is responsible for:
    - Creating and managing Perspective Table instances hosted on a server
    - Handling schema changes when queries change
    - Updating tables with data from Timeplus
    """

    def __init__(self, table_name: str, server: perspective.Server):
        """
        Initialize the PerspectiveManager.

        Args:
            table_name: Name of the primary table to manage.
        """
        self.table_name = table_name
        self.table: Optional[perspective.Table] = None
        self.current_schema: Optional[Dict[str, str]] = None
        self.logger = logging.getLogger(__name__)
        psp_loop = asyncio.new_event_loop()
        self.client = server.new_local_client(loop_callback=psp_loop.call_soon_threadsafe)

    def create_table(self, schema: Dict[str, str]) -> perspective.Table:
        """
        Create a new Perspective Table with the given schema.
        The table is not hosted by this method; hosting should be handled externally (e.g., by PerspectiveStarletteHandler).

        Args:
            schema: Dictionary mapping column names to their types
                   (e.g., {'timestamp': 'datetime', 'value': 'float'})

        Returns:
            The newly created Perspective Table
        """
        try:
            # Reset local references if creating anew
            self.table = None
            self.current_schema = None

            # Create the table directly. Naming/hosting happens when added to the perspective.PerspectiveManager.
            # Consider adding an index if appropriate, e.g., index='timestamp' if that column always exists.
            # For now, create without index to match previous behavior more closely.

            self.table = self.client.table(schema, name=self.table_name)
            self.current_schema = schema

            self.logger.info(f"Initialized Perspective table instance for '{self.table_name}' with schema: {schema}")
            # The table object needs to be hosted elsewhere (e.g., added to perspective.PerspectiveManager)
            return self.table

        except Exception as e:
            error_msg = f"Failed to create or host Perspective table '{self.table_name}': {e!s}"
            self.logger.error(error_msg)
            raise PerspectiveManagerError(error_msg) from e

    def update_table(self, data: List[Dict[str, Any]]) -> None:
        """
        Update the Perspective Table with new data.

        Args:
            data: List of dictionaries containing the data to add to the table

        Raises:
            PerspectiveManagerError: If the table doesn't exist or update fails
        """
        if not data:
            self.logger.warning("No data provided for table update")
            return

        if self.table is None:
            error_msg = "Cannot update table: No table has been created"
            self.logger.error(error_msg)
            raise PerspectiveManagerError(error_msg)

        try:
            self.table.update(data)
            self.logger.debug(f"Updated table '{self.table_name}' with {len(data)} rows")
        except Exception as e:
            error_msg = f"Failed to update Perspective table '{self.table_name}': {e!s}"
            self.logger.error(error_msg)
            raise PerspectiveManagerError(error_msg) from e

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

    def get_table(self) -> Optional[perspective.Table]:
        """Get the current Perspective Table."""
        return self.table
