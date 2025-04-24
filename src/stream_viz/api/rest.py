import logging
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse

from stream_viz.core.timeplus_handler import TimeplusHandler, TimeplusHandlerError

# Create a logger for this module
logger = logging.getLogger(__name__)

# Define the API router
router = APIRouter()


SCHEMA_QUERY = """
SELECT
    table,
    name AS column_name,
    type AS data_type
FROM system.columns
ORDER BY table, position;
"""


async def get_timeplus_handler(request: Request) -> TimeplusHandler:
    """Dependency to get the TimeplusHandler instance from the request state."""
    # Use Depends on the request object itself to access app state
    # This is a common pattern if the dependency needs the request
    if not hasattr(request.app.state, "timeplus_handler"):
        logger.error("TimeplusHandler not found in app state")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Timeplus handler not initialized.",
        )
    return request.app.state.timeplus_handler


@router.get("/schema")
async def get_schema(
    timeplus_handler: TimeplusHandler = Depends(get_timeplus_handler),
):
    """Fetches the database schema (tables and columns) from Timeplus."""
    try:
        logger.info("Attempting to fetch database schema...")
        # Use query_to_dataframe to execute the query
        df = timeplus_handler.query_to_dataframe(SCHEMA_QUERY)

        # Convert DataFrame to list of dictionaries
        results = df.to_dict(orient="records")
        logger.info(f"Successfully fetched and processed {len(results)} schema rows.")

        # Process results into the desired format: {table: [col1, col2, ...]}
        schema = defaultdict(list)
        for row in results:
            table = row.get("table")
            column_name = row.get("column_name")
            if table and column_name:
                schema[table].append(column_name)

        # Convert defaultdict back to regular dict for JSON serialization
        processed_schema = dict(schema)

        return JSONResponse(content=processed_schema)

    except TimeplusHandlerError as e:
        logger.error(f"Timeplus specific error fetching database schema: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,  # Use 503 if DB unavailable
            detail=f"Database connection error: {str(e)}",
        )
    except Exception as e:
        logger.error(f"Unexpected error fetching database schema: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch database schema: {str(e)}",
        )
