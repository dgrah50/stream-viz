import unittest
from unittest.mock import MagicMock, patch, AsyncMock
import asyncio
from stream_viz.core.timeplus_handler import TimeplusHandler, TimeplusHandlerError

class TestUpdatedTimeplusHandler(unittest.IsolatedAsyncioTestCase):
    """Test cases for the updated TimeplusHandler class with proton-driver."""
    
    def setUp(self):
        """Set up test fixtures."""
        # Mock the client module
        self.client_patcher = patch('app.core.timeplus_handler.client')
        self.mock_client_module = self.client_patcher.start()
        
        # Create a mock client instance
        self.mock_client = MagicMock()
        self.mock_client_module.Client.return_value = self.mock_client
        
        # Initialize the handler with test values
        self.host = "localhost"
        self.port = 8463
        self.handler = TimeplusHandler(self.host, self.port)
    
    def tearDown(self):
        """Tear down test fixtures."""
        self.client_patcher.stop()
    
    async def test_initialize_client(self):
        """Test client initialization."""
        # Check that the client was initialized with correct parameters
        self.mock_client_module.Client.assert_called_once_with(
            host=self.host, port=self.port
        )
        
        # Test initialization failure
        self.mock_client_module.Client.side_effect = Exception("Connection error")
        
        with self.assertRaises(TimeplusHandlerError):
            handler = TimeplusHandler(self.host, self.port)
    
    async def test_validate_query_success(self):
        """Test successful query validation."""
        # Mock the execute method
        self.mock_client.execute = MagicMock()
        
        # Call the method
        result = await self.handler.validate_query("SELECT * FROM test_stream")
        
        # Check the result
        self.assertTrue(result)
        
        # Verify the API call
        self.mock_client.execute.assert_called_once_with("EXPLAIN SELECT * FROM test_stream")
    
    async def test_validate_query_failure(self):
        """Test failed query validation."""
        # Mock the execute method to raise an exception
        self.mock_client.execute = MagicMock(side_effect=Exception("Invalid SQL"))
        
        # Call the method
        result = await self.handler.validate_query("INVALID SQL")
        
        # Check the result
        self.assertFalse(result)
    
    async def test_submit_query(self):
        """Test query submission."""
        # Mock stop_streaming to avoid actual async operations
        with patch.object(self.handler, 'stop_streaming', AsyncMock()):
            # Call the method
            query_id = await self.handler.submit_query("SELECT * FROM test_stream")
            
            # Check that a query ID was generated
            self.assertIsNotNone(query_id)
            self.assertEqual(self.handler.current_query_id, query_id)
    
    async def test_start_streaming(self):
        """Test starting the streaming process."""
        # Mock create_task to avoid actual async operations
        with patch('asyncio.create_task') as mock_create_task:
            # Create a mock callback
            mock_callback = MagicMock()
            
            # Call the method
            await self.handler.start_streaming("test_query_id", mock_callback)
            
            # Verify create_task was called
            mock_create_task.assert_called_once()
            
            # Verify the streaming task was set
            self.assertIsNotNone(self.handler.streaming_task)
    
    async def test_stream_data(self):
        """Test the data streaming process."""
        # Set up the current query ID
        self.handler.current_query_id = "test_query_id"
        self.handler._current_sql = "SELECT * FROM test_stream"
        
        # Mock the execute_iter method
        mock_iterator = MagicMock()
        column_types = [("timestamp", "datetime64(3, 'UTC')"), ("value", "float64")]
        mock_iterator.__iter__.return_value = iter([column_types, (1, 2.5), (2, 3.5)])
        self.mock_client.execute_iter.return_value = mock_iterator
        
        # Create a mock callback
        mock_callback = MagicMock()
        
        # Call the method
        await self.handler._stream_data("test_query_id", mock_callback)
        
        # Verify the callback was called with data
        self.assertTrue(mock_callback.called)
    
    async def test_stop_streaming(self):
        """Test stopping the streaming process."""
        # Create a mock task
        mock_task = AsyncMock()
        self.handler.streaming_task = mock_task
        
        # Call the method
        await self.handler.stop_streaming()
        
        # Verify the task was cancelled
        mock_task.cancel.assert_called_once()
        
        # Verify the streaming task was reset
        self.assertIsNone(self.handler.streaming_task)
    
    def test_get_column_types(self):
        """Test getting column types for a query."""
        # Mock the execute_iter method
        column_types = [("timestamp", "datetime64(3, 'UTC')"), ("value", "float64")]
        mock_iterator = iter([column_types])
        self.mock_client.execute_iter.return_value = mock_iterator
        
        # Call the method
        result = self.handler.get_column_types("SELECT * FROM test_stream")
        
        # Check the result
        self.assertEqual(result, column_types)
        
        # Verify the API call
        self.mock_client.execute_iter.assert_called_once_with("SELECT * FROM test_stream LIMIT 0")
    
    def test_execute_query(self):
        """Test executing a query."""
        # Mock the execute_iter method
        mock_iterator = MagicMock()
        self.mock_client.execute_iter.return_value = mock_iterator
        
        # Call the method
        result = self.handler.execute_query("SELECT * FROM test_stream")
        
        # Check the result
        self.assertEqual(result, mock_iterator)
        
        # Verify the API call
        self.mock_client.execute_iter.assert_called_once_with("SELECT * FROM test_stream")
        
        # Check that the current SQL was stored
        self.assertEqual(self.handler._current_sql, "SELECT * FROM test_stream")
    
    def test_query_to_dataframe(self):
        """Test executing a query and returning a DataFrame."""
        # Mock the query_dataframe method
        mock_df = MagicMock()
        self.mock_client.query_dataframe.return_value = mock_df
        
        # Call the method
        result = self.handler.query_to_dataframe("SELECT * FROM test_stream")
        
        # Check the result
        self.assertEqual(result, mock_df)
        
        # Verify the API call
        self.mock_client.query_dataframe.assert_called_once_with("SELECT * FROM test_stream")

if __name__ == '__main__':
    unittest.main()
