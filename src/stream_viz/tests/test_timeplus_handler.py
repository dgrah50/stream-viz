import unittest
from unittest.mock import MagicMock, patch, AsyncMock
import json
import asyncio
from stream_viz.core.timeplus_handler import TimeplusHandler, TimeplusHandlerError

class TestTimeplusHandler(unittest.IsolatedAsyncioTestCase):
    """Test cases for the TimeplusHandler class."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.api_url = "https://api.timeplus.cloud"
        self.api_key = "test_api_key"
        self.workspace = "test_workspace"
        self.handler = TimeplusHandler(self.api_url, self.api_key, self.workspace)
    
    async def test_validate_query_success(self):
        """Test successful query validation."""
        # Mock the aiohttp ClientSession
        with patch('aiohttp.ClientSession') as mock_session:
            # Mock the response
            mock_response = AsyncMock()
            mock_response.status = 200
            
            # Mock the context manager for the post request
            mock_session.return_value.__aenter__.return_value.post = AsyncMock(
                return_value=mock_response
            )
            
            # Call the method
            result = await self.handler.validate_query("SELECT * FROM test_stream")
            
            # Check the result
            self.assertTrue(result)
            
            # Verify the API call
            mock_session.return_value.__aenter__.return_value.post.assert_called_once()
    
    async def test_validate_query_failure(self):
        """Test failed query validation."""
        # Mock the aiohttp ClientSession
        with patch('aiohttp.ClientSession') as mock_session:
            # Mock the response
            mock_response = AsyncMock()
            mock_response.status = 400
            mock_response.json = AsyncMock(return_value={
                "message": "Invalid SQL syntax"
            })
            
            # Mock the context manager for the post request
            mock_session.return_value.__aenter__.return_value.post = AsyncMock(
                return_value=mock_response
            )
            
            # Call the method
            result = await self.handler.validate_query("INVALID SQL")
            
            # Check the result
            self.assertFalse(result)
    
    async def test_submit_query_success(self):
        """Test successful query submission."""
        # Mock the aiohttp ClientSession
        with patch('aiohttp.ClientSession') as mock_session:
            # Mock the response
            mock_response = AsyncMock()
            mock_response.status = 200
            mock_response.json = AsyncMock(return_value={
                "id": "test_query_id"
            })
            
            # Mock the context manager for the post request
            mock_session.return_value.__aenter__.return_value.post = AsyncMock(
                return_value=mock_response
            )
            
            # Mock stop_streaming to avoid actual async operations
            with patch.object(self.handler, 'stop_streaming', AsyncMock()):
                # Call the method
                query_id = await self.handler.submit_query("SELECT * FROM test_stream")
                
                # Check the result
                self.assertEqual(query_id, "test_query_id")
                self.assertEqual(self.handler.current_query_id, "test_query_id")
    
    async def test_submit_query_failure(self):
        """Test failed query submission."""
        # Mock the aiohttp ClientSession
        with patch('aiohttp.ClientSession') as mock_session:
            # Mock the response
            mock_response = AsyncMock()
            mock_response.status = 400
            mock_response.json = AsyncMock(return_value={
                "message": "Invalid SQL syntax"
            })
            
            # Mock the context manager for the post request
            mock_session.return_value.__aenter__.return_value.post = AsyncMock(
                return_value=mock_response
            )
            
            # Mock stop_streaming to avoid actual async operations
            with patch.object(self.handler, 'stop_streaming', AsyncMock()):
                # Call the method and expect an exception
                with self.assertRaises(TimeplusHandlerError):
                    await self.handler.submit_query("INVALID SQL")
    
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

if __name__ == '__main__':
    unittest.main()
