import unittest
from unittest.mock import MagicMock, patch
import pandas as pd
import numpy as np
from stream_viz.core.data_utils import StreamingDataFrameBuilder, to_json_safe_dict
from datetime import datetime

class TestStreamingDataFrameBuilder(unittest.TestCase):
    """Test cases for the StreamingDataFrameBuilder class."""
    
    def test_init_and_parse_columns(self):
        """Test initialization and column parsing."""
        # Define test column definitions
        column_defs = [
            ("timestamp", "datetime64(3, 'UTC')"),
            ("value", "float64"),
            ("count", "int32"),
            ("name", "string"),
            ("status", "enum('active' = 1, 'inactive' = 0)")
        ]
        
        # Create builder
        builder = StreamingDataFrameBuilder(column_defs)
        
        # Check column names
        expected_names = ["timestamp", "value", "count", "name", "status"]
        self.assertEqual(builder.column_names, expected_names)
        
        # Check data types
        self.assertEqual(builder.column_dtypes["timestamp"], "datetime64[ms, UTC]")
        self.assertEqual(builder.column_dtypes["value"], "float64")
        self.assertEqual(builder.column_dtypes["name"], "string")
        self.assertEqual(builder.column_dtypes["status"], "category")
        
        # Check enum decoders
        self.assertIn("status", builder.enum_decoders)
        self.assertEqual(builder.enum_decoders["status"][1], "active")
        self.assertEqual(builder.enum_decoders["status"][0], "inactive")
    
    def test_add_row(self):
        """Test adding rows to the DataFrame."""
        # Define test column definitions
        column_defs = [
            ("timestamp", "datetime64(3, 'UTC')"),
            ("value", "float64")
        ]
        
        # Create builder
        builder = StreamingDataFrameBuilder(column_defs)
        
        # Add a row
        now = pd.Timestamp.now()
        row = [now, 42.5]
        builder.add_row(row)
        
        # Check DataFrame
        self.assertEqual(len(builder.df), 1)
        self.assertEqual(builder.df["value"].iloc[0], 42.5)
        
        # Add another row
        row2 = [now + pd.Timedelta(seconds=1), 43.5]
        builder.add_row(row2)
        
        # Check DataFrame again
        self.assertEqual(len(builder.df), 2)
        self.assertEqual(builder.df["value"].iloc[1], 43.5)
    
    def test_get_enum_label(self):
        """Test getting enum labels."""
        # Define test column definitions with enum
        column_defs = [
            ("status", "enum('active' = 1, 'inactive' = 0)")
        ]
        
        # Create builder
        builder = StreamingDataFrameBuilder(column_defs)
        
        # Test getting labels
        self.assertEqual(builder.get_enum_label("status", 1), "active")
        self.assertEqual(builder.get_enum_label("status", 0), "inactive")
        
        # Test with non-existent value
        self.assertEqual(builder.get_enum_label("status", 2), 2)
        
        # Test with non-existent column
        self.assertEqual(builder.get_enum_label("non_existent", 1), 1)
    
    def test_get_dataframe(self):
        """Test getting a copy of the DataFrame."""
        # Define test column definitions
        column_defs = [
            ("value", "float64")
        ]
        
        # Create builder
        builder = StreamingDataFrameBuilder(column_defs)
        
        # Add rows
        builder.add_row([42.5])
        builder.add_row([43.5])
        
        # Get DataFrame copy
        df_copy = builder.get_dataframe()
        
        # Check it's a copy
        self.assertIsNot(df_copy, builder.df)
        
        # Check content
        self.assertEqual(len(df_copy), 2)
        self.assertEqual(df_copy["value"].iloc[0], 42.5)
        self.assertEqual(df_copy["value"].iloc[1], 43.5)

class TestToJsonSafeDict(unittest.TestCase):
    """Test cases for the to_json_safe_dict function."""
    
    def test_convert_numpy_types(self):
        """Test converting numpy types to Python types."""
        # Create test data with numpy types
        data = {
            "int_val": np.int64(42),
            "float_val": np.float64(42.5)
        }
        
        # Convert to JSON-safe dict
        result = to_json_safe_dict(data)
        
        # Check conversion
        self.assertEqual(result["int_val"], [42])
        self.assertEqual(result["float_val"], [42.5])
        self.assertIsInstance(result["int_val"][0], int)
        self.assertIsInstance(result["float_val"][0], float)
    
    def test_convert_datetime(self):
        """Test converting datetime types to ISO format strings."""
        # Create test data with datetime
        now = datetime.now()
        data = {
            "timestamp": now,
            "pd_timestamp": pd.Timestamp.now()
        }
        
        # Convert to JSON-safe dict
        result = to_json_safe_dict(data)
        
        # Check conversion
        self.assertEqual(result["timestamp"], [now.isoformat()])
        self.assertIsInstance(result["timestamp"][0], str)
        self.assertIsInstance(result["pd_timestamp"][0], str)
    
    def test_other_types(self):
        """Test handling other types."""
        # Create test data with other types
        data = {
            "string": "test",
            "list": [1, 2, 3],
            "dict": {"a": 1}
        }
        
        # Convert to JSON-safe dict
        result = to_json_safe_dict(data)
        
        # Check conversion
        self.assertEqual(result["string"], ["test"])
        self.assertEqual(result["list"], [[1, 2, 3]])
        self.assertEqual(result["dict"], [{"a": 1}])

if __name__ == '__main__':
    unittest.main()
