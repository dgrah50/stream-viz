import logging
from typing import Dict

logger = logging.getLogger(__name__)


def convert_timeplus_schema_to_perspective(column_types: list[tuple[str, str]]) -> Dict[str, str]:
    """Convert Timeplus column types to Perspective schema types."""
    schema = {}
    for name, tp_type in column_types:
        tp_type_lower = tp_type.lower()
        if tp_type_lower.startswith("int") or tp_type_lower.startswith("uint"):
            schema[name] = "integer"
        elif tp_type_lower.startswith("float") or tp_type_lower.startswith("decimal"):
            schema[name] = "float"
        elif tp_type_lower.startswith("datetime"):
            # Ensure consistency with Perspective's expected datetime format
            # Perspective typically expects milliseconds since epoch
            schema[name] = "datetime"
        elif tp_type_lower == "bool":
            schema[name] = "boolean"
        elif tp_type_lower == "string" or tp_type_lower == "uuid":
            schema[name] = "string"
        # Add other mappings as needed (e.g., array, map)
        else:
            logger.warning(f"Unmapped Timeplus type '{tp_type}' for column '{name}'. Defaulting to string.")
            schema[name] = "string"  # Default fallback
    logger.debug(f"Converted Timeplus schema {column_types} to Perspective schema {schema}")
    return schema
