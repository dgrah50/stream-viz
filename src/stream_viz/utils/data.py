"""
Data handling utilities for Timeplus streaming data.
"""

import re
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd


class StreamingDataFrameBuilder:
    """
    Builds and maintains a DataFrame from streaming data with proper type handling.
    """

    column_defs_raw: list[tuple[str, str]]
    column_names: list[str]
    column_dtypes: dict[str, str | np.dtype[Any]]
    enum_decoders: dict[str, dict[int, str]]
    df: pd.DataFrame

    def __init__(self, column_definitions: list[tuple[str, str]]):
        """
        Initialize the builder with column definitions from Timeplus.

        Args:
            column_definitions: List of (name, type) tuples from Timeplus
        """
        self.column_defs_raw = column_definitions
        self.column_names, self.column_dtypes = self._parse_columns(column_definitions)
        self.enum_decoders = self._build_enum_decoders(column_definitions)
        self.df = pd.DataFrame(columns=self.column_names).astype(self.column_dtypes)

    def _parse_columns(
        self, columns: list[tuple[str, str]]
    ) -> tuple[list[str], dict[str, str | np.dtype[Any]]]:
        """
        Parse column definitions into names and data types.

        Args:
            columns: List of (name, type) tuples from Timeplus

        Returns:
            Tuple of (column_names, column_dtypes_dict)
        """
        type_map: dict[str, str] = {
            "string": "string",
            "float64": "float64",
            "datetime64(3, 'UTC')": "datetime64[ms, UTC]",
        }

        names: list[str] = []
        dtypes: dict[str, str | np.dtype[Any]] = {}

        for name, typ in columns:
            sanitized: str = re.sub(r"\W", "_", name)
            dtype: str | np.dtype[Any]
            if "enum" in typ:
                dtype = "category"
            elif typ in type_map:
                dtype = type_map[typ]
            elif typ.startswith("datetime64"):
                dtype = "datetime64[ms, UTC]"
            else:
                dtype = "object"
            names.append(sanitized)
            dtypes[sanitized] = dtype

        return names, dtypes

    def _build_enum_decoders(
        self, columns: list[tuple[str, str]]
    ) -> dict[str, dict[int, str]]:
        """
        Build decoders for enum columns.

        Args:
            columns: List of (name, type) tuples from Timeplus

        Returns:
            Dictionary mapping column names to enum value decoders
        """
        decoders: dict[str, dict[int, str]] = {}
        for name, typ in columns:
            if "enum" in typ:
                enum_map: list[tuple[str, str]] = re.findall(
                    r"'(.*?)'\s*=\s*(\d+)", typ
                )
                decoders[re.sub(r"\W", "_", name)] = {int(v): k for k, v in enum_map}
        return decoders

    def add_row(self, row: list[Any]) -> pd.Series:
        """
        Add a row to the DataFrame.

        Args:
            row: A row of data from Timeplus

        Returns:
            The row as a Series object
        """
        row_df: pd.DataFrame = pd.DataFrame([row], columns=self.column_names).astype(
            self.column_dtypes
        )
        self.df = pd.concat([self.df, row_df], ignore_index=True)
        return row_df.iloc[0]

    def get_enum_label(self, column_name: str, value: int) -> str | int:
        """
        Get the human-readable label for an enum value.

        Args:
            column_name: The name of the column
            value: The enum value

        Returns:
            The human-readable label
        """
        decoder: dict[int, str] | None = self.enum_decoders.get(column_name)
        return decoder.get(value, value) if decoder else value

    def get_dataframe(self) -> pd.DataFrame:
        """
        Get a copy of the current DataFrame.

        Returns:
            A copy of the DataFrame
        """
        return self.df.copy()


def to_json_safe_dict(data: dict[str, Any]) -> dict[str, list[Any]]:
    """
    Convert a data dictionary to a JSON-safe dictionary for Perspective.

    Args:
        data: Dictionary with values that might not be JSON-serializable

    Returns:
        Dictionary with values wrapped in lists and converted to JSON-serializable types
    """

    def convert(val: Any) -> Any:
        if isinstance(val, (np.generic,)):  # covers np.int64, np.float64
            return val.item()
        elif isinstance(val, (pd.Timestamp, datetime)):
            return val.isoformat()
        return val

    return {k: [convert(v)] for k, v in data.items()}
