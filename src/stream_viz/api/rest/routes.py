import logging
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse

from stream_viz.api.dependencies import get_timeplus_client
from stream_viz.api.rest.schemas import DatabaseSchema, ErrorDetail
from stream_viz.core.timeplus.client import TimeplusClient
from stream_viz.core.timeplus.exceptions import (
    TimeplusConnectionError,
    TimeplusQueryError,
)

logger = logging.getLogger(__name__)
router = APIRouter()

# Define the schema query (moved from old rest.py)
SCHEMA_QUERY = """
SELECT
    table,
    name AS column_name,
    type AS data_type
FROM system.columns
ORDER BY table, position;
"""


@router.get(
    "/schema",
    response_model=DatabaseSchema,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ErrorDetail},
        status.HTTP_500_INTERNAL_SERVER_ERROR: {"model": ErrorDetail},
    },
)
async def get_schema(
    timeplus_client: TimeplusClient = Depends(get_timeplus_client),
) -> JSONResponse:
    """Fetches the database schema (tables and columns) from Timeplus."""
    try:
        logger.info("Attempting to fetch database schema using TimeplusClient...")
        # Use the client's method to execute the query and get a DataFrame
        df = timeplus_client.query_to_dataframe(SCHEMA_QUERY)

        # Convert DataFrame to list of dictionaries
        # Handle potential empty DataFrame
        if df.empty:
            logger.warning("Schema query returned no results.")
            return JSONResponse(content={"data": {}})

        results = df.to_dict(orient="records")
        logger.info(f"Successfully fetched and processed {len(results)} schema rows.")

        # Process results into the desired format: {table: [col1, col2, ...]}
        schema: dict[str, list[str]] = defaultdict(list)
        for row in results:
            table = row.get("table")
            column_name = row.get("column_name")
            if table and column_name:
                schema[table].append(column_name)

        # Convert defaultdict back to regular dict for JSON response
        processed_schema = {"data": dict(schema)}

        return JSONResponse(content=processed_schema)

    except (TimeplusConnectionError, TimeplusQueryError) as e:
        logger.error(f"Timeplus specific error fetching database schema: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Database communication error: {e!s}",
        )
    except Exception as e:
        # Catch unexpected errors during processing
        logger.error(f"Unexpected error processing database schema: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Internal server error processing schema: {e!s}",
        )
