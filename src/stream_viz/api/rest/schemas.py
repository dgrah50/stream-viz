from pydantic import BaseModel


class DatabaseSchema(BaseModel):
    """Represents the database schema as a mapping from table names to column names."""

    data: dict[str, list[str]]


class ErrorDetail(BaseModel):
    """Standard error response detail."""

    detail: str
