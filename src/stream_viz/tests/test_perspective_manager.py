import unittest
from unittest.mock import MagicMock, patch

from stream_viz.core.perspective_manager import PerspectiveManager, PerspectiveManagerError


class TestPerspectiveManager(unittest.TestCase):
    """Test cases for the PerspectiveManager class."""

    def setUp(self):
        """Set up test fixtures."""
        self.table_name = "test_table"
        self.manager = PerspectiveManager(self.table_name)

    def test_infer_schema_from_data(self):
        """Test schema inference from sample data."""
        # Sample data with different types
        sample_data = [
            {"timestamp": "2023-01-01T12:00:00Z", "value": 42.5, "count": 10, "is_valid": True, "name": "Test"}
        ]

        schema = self.manager.infer_schema_from_data(sample_data)

        # Check that schema was correctly inferred
        self.assertEqual(schema["timestamp"], "datetime")
        self.assertEqual(schema["value"], "float")
        self.assertEqual(schema["count"], "integer")
        self.assertEqual(schema["is_valid"], "boolean")
        self.assertEqual(schema["name"], "string")

    def test_create_table(self):
        """Test table creation with a schema."""
        # Define a simple schema
        schema = {"timestamp": "datetime", "value": "float"}

        # Create a table with the schema
        with patch("perspective.Table") as mock_table:
            with patch.object(self.manager.manager, "host_table") as mock_host_table:
                table = self.manager.create_table(schema)

                # Check that Table was called with the schema
                mock_table.assert_called_once_with(schema)

                # Check that the table was hosted
                mock_host_table.assert_called_once()

    def test_update_table(self):
        """Test updating a table with data."""
        # Sample data
        sample_data = [{"timestamp": "2023-01-01T12:00:00Z", "value": 42.5}]

        # Create a mock table
        mock_table = MagicMock()
        self.manager.table = mock_table

        # Update the table
        self.manager.update_table(sample_data)

        # Check that table.update was called with the data
        mock_table.update.assert_called_once_with(sample_data)

    def test_update_table_no_table(self):
        """Test updating when no table exists."""
        # Sample data
        sample_data = [{"timestamp": "2023-01-01T12:00:00Z", "value": 42.5}]

        # Ensure no table exists
        self.manager.table = None

        # Updating should raise an error
        with self.assertRaises(PerspectiveManagerError):
            self.manager.update_table(sample_data)


if __name__ == "__main__":
    unittest.main()
