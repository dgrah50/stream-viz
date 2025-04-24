import hashlib
from typing import Literal, Union

from pydantic import BaseModel, Field, TypeAdapter


# --- Incoming Message Schemas ---
class StartQueryPayload(BaseModel):
    sql: str = Field(..., description="The SQL query string to execute via Timeplus.")


class StartQueryMessage(BaseModel):
    type: Literal["start_query"] = Field(..., description="Indicates the start of a query stream.")
    payload: StartQueryPayload


class StopQueryPayload(BaseModel):
    query_id: str = Field(..., description="The unique identifier of the query to stop.")


class StopQueryMessage(BaseModel):
    type: Literal["stop_query"] = Field(..., description="Indicates the request to stop a query stream.")
    payload: StopQueryPayload


# Union type for all valid incoming messages
IncomingMessage = Union[StartQueryMessage, StopQueryMessage]
# TypeAdapter for efficient validation
IncomingMessageAdapter: TypeAdapter[IncomingMessage] = TypeAdapter(IncomingMessage)


# --- Outgoing Message Schemas ---
class TableReadyPayload(BaseModel):
    query_id: str = Field(..., description="The unique identifier for the query.")
    table_name: str = Field(..., description="The name of the Perspective table ready for data.")
    message: str = Field(..., description="A confirmation message.")


class TableReadyMessage(BaseModel):
    type: Literal["table_ready"] = Field(..., description="Indicates the Perspective table is ready.")
    payload: TableReadyPayload


class QueryStoppedPayload(BaseModel):
    query_id: str = Field(..., description="The unique identifier for the stopped query.")
    message: str = Field(..., description="Confirmation message that the query was stopped.")


class QueryStoppedMessage(BaseModel):
    type: Literal["query_stopped"] = Field(..., description="Indicates a query stream has stopped successfully.")
    payload: QueryStoppedPayload


class ErrorPayload(BaseModel):
    message: str = Field(..., description="The error message.")
    query_id: str | None = Field(None, description="Associated query ID, if applicable.")


class ErrorMessage(BaseModel):
    type: Literal["error"] = Field(..., description="Indicates an error occurred.")
    payload: ErrorPayload


# Union type for all valid outgoing messages
OutgoingMessage = Union[TableReadyMessage, QueryStoppedMessage, ErrorMessage]


# --- Utility Functions ---
def generate_query_id(sql: str) -> str:
    """Normalize SQL and generate a SHA-256 hash as query_id."""
    normalized_sql = " ".join(sql.strip().lower().split())
    return hashlib.sha256(normalized_sql.encode()).hexdigest()
