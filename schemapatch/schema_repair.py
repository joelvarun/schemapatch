"""Schema-guided semantic repair for parsed JSON data."""

from typing import Any, List, Optional


class SchemaRepairer:
    """Uses a JSON Schema to fix semantic errors in parsed JSON data.

    Handles type coercion, missing required fields, enum fuzzy matching,
    array/object confusion, and default injection.
    """

    def __init__(self, schema: dict):
        self.schema = schema

    def repair(self, data: Any) -> Any:
        """Repair data to conform to the schema as closely as possible."""
        return self._repair_node(data, self.schema)

    def _repair_node(self, data: Any, schema: dict) -> Any:
        """Recursively repair a data node against its schema."""
        if not schema:
            return data

        # Handle anyOf / oneOf by picking the best match
        if "anyOf" in schema:
            return self._repair_any_of(data, schema["anyOf"])
        if "oneOf" in schema:
            return self._repair_any_of(data, schema["oneOf"])

        schema_type = schema.get("type")
        if schema_type is None:
            return data

        # Handle type as a list (e.g., ["string", "null"])
        if isinstance(schema_type, list):
            if data is None and "null" in schema_type:
                return None
            # Pick the first non-null type
            for t in schema_type:
                if t != "null":
                    schema_type = t
                    break

        dispatch = {
            "object": self._repair_object,
            "array": self._repair_array,
            "string": self._repair_string,
            "integer": self._repair_integer,
            "number": self._repair_number,
            "boolean": self._repair_boolean,
            "null": self._repair_null,
        }

        handler = dispatch.get(schema_type)
        if handler:
            return handler(data, schema)
        return data

    def _repair_object(self, data: Any, schema: dict) -> dict:
        """Repair an object: fix types, inject missing required fields."""
        if not isinstance(data, dict):
            # Try to salvage: if it is a string that looks like it should be
            # an object, start with empty dict
            data = {}

        properties = schema.get("properties", {})
        required = set(schema.get("required", []))

        result = {}

        # Repair existing properties
        for key, value in data.items():
            if key in properties:
                result[key] = self._repair_node(value, properties[key])
            else:
                # Keep extra properties unless additionalProperties is false
                if schema.get("additionalProperties", True) is not False:
                    result[key] = value

        # Inject missing required fields
        for key in required:
            if key not in result and key in properties:
                result[key] = self._get_default(properties[key])

        return result

    def _repair_array(self, data: Any, schema: dict) -> list:
        """Repair an array: wrap scalars, repair items."""
        if not isinstance(data, list):
            # Wrap a single value into an array
            if data is not None:
                data = [data]
            else:
                data = []

        item_schema = schema.get("items", {})
        result = [self._repair_node(item, item_schema) for item in data]

        # Enforce minItems
        min_items = schema.get("minItems", 0)
        while len(result) < min_items:
            result.append(self._get_default(item_schema))

        # Enforce maxItems
        max_items = schema.get("maxItems")
        if max_items is not None and len(result) > max_items:
            result = result[:max_items]

        return result

    def _repair_string(self, data: Any, schema: dict) -> str:
        """Coerce to string and fix enum violations."""
        if data is None:
            s = ""
        elif isinstance(data, bool):
            s = str(data).lower()
        else:
            s = str(data)

        # Enum fuzzy matching
        if "enum" in schema:
            s = self._fuzzy_match_enum(s, schema["enum"])

        return s

    def _repair_integer(self, data: Any, schema: dict) -> int:
        """Coerce to integer."""
        if isinstance(data, int) and not isinstance(data, bool):
            value = data
        elif isinstance(data, float):
            value = int(data)
        elif isinstance(data, str):
            value = self._parse_int(data)
        elif isinstance(data, bool):
            value = int(data)
        else:
            value = 0

        # Clamp to min/max
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if minimum is not None and value < minimum:
            value = int(minimum)
        if maximum is not None and value > maximum:
            value = int(maximum)

        return value

    def _repair_number(self, data: Any, schema: dict) -> float:
        """Coerce to number."""
        if isinstance(data, (int, float)) and not isinstance(data, bool):
            value = float(data)
        elif isinstance(data, str):
            value = self._parse_float(data)
        elif isinstance(data, bool):
            value = float(data)
        else:
            value = 0.0

        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if minimum is not None and value < minimum:
            value = float(minimum)
        if maximum is not None and value > maximum:
            value = float(maximum)

        return value

    def _repair_boolean(self, data: Any, schema: dict) -> bool:
        """Coerce to boolean."""
        if isinstance(data, bool):
            return data
        if isinstance(data, str):
            return data.lower() in ("true", "1", "yes", "on")
        if isinstance(data, (int, float)):
            return bool(data)
        return False

    def _repair_null(self, data: Any, schema: dict) -> None:
        """Coerce to null."""
        return None

    def _repair_any_of(self, data: Any, variants: List[dict]) -> Any:
        """Pick the variant that requires the least repair."""
        # Try each variant; return the first that works with minimal changes
        for variant in variants:
            try:
                repaired = self._repair_node(data, variant)
                return repaired
            except Exception:
                continue
        return data

    def _fuzzy_match_enum(self, value: str, enum_values: list) -> str:
        """Find the closest enum value using progressively looser matching."""
        str_values = [str(v) for v in enum_values]

        # Exact match
        if value in str_values:
            return value

        # Case-insensitive match
        lower_map = {v.lower(): v for v in str_values}
        if value.lower() in lower_map:
            return lower_map[value.lower()]

        # Prefix match (handles truncated enum values)
        if len(value) >= 2:
            for v in str_values:
                if v.lower().startswith(value.lower()):
                    return v

        # Substring match
        for v in str_values:
            if value.lower() in v.lower() or v.lower() in value.lower():
                return v

        # Edit distance (Levenshtein)
        best = min(str_values, key=lambda v: self._edit_distance(value.lower(), v.lower()))
        return best

    def _edit_distance(self, a: str, b: str) -> int:
        """Compute Levenshtein edit distance between two strings."""
        if len(a) > len(b):
            a, b = b, a

        prev = list(range(len(a) + 1))
        for j in range(1, len(b) + 1):
            curr = [j] + [0] * len(a)
            for i in range(1, len(a) + 1):
                cost = 0 if a[i - 1] == b[j - 1] else 1
                curr[i] = min(
                    curr[i - 1] + 1,      # insertion
                    prev[i] + 1,           # deletion
                    prev[i - 1] + cost,    # substitution
                )
            prev = curr

        return prev[len(a)]

    def _parse_int(self, s: str) -> int:
        """Parse a string to int, handling common LLM output quirks."""
        s = s.strip().rstrip(".")
        # Remove thousand separators
        s = s.replace(",", "")
        try:
            return int(s)
        except ValueError:
            try:
                return int(float(s))
            except ValueError:
                # Extract first number from string
                import re
                match = re.search(r"-?\d+", s)
                if match:
                    return int(match.group())
                return 0

    def _parse_float(self, s: str) -> float:
        """Parse a string to float, handling common LLM output quirks."""
        s = s.strip().rstrip(".")
        s = s.replace(",", "")
        try:
            return float(s)
        except ValueError:
            import re
            match = re.search(r"-?\d+\.?\d*", s)
            if match:
                return float(match.group())
            return 0.0

    def _get_default(self, schema: dict) -> Any:
        """Generate a sensible default value for a schema type."""
        if "default" in schema:
            return schema["default"]

        schema_type = schema.get("type")

        if isinstance(schema_type, list):
            if "null" in schema_type:
                return None
            schema_type = schema_type[0]

        if schema_type == "string":
            if "enum" in schema:
                return schema["enum"][0]
            return ""
        elif schema_type == "integer":
            return schema.get("minimum", 0)
        elif schema_type == "number":
            return schema.get("minimum", 0.0)
        elif schema_type == "boolean":
            return False
        elif schema_type == "array":
            min_items = schema.get("minItems", 0)
            item_schema = schema.get("items", {})
            return [self._get_default(item_schema) for _ in range(min_items)]
        elif schema_type == "object":
            obj = {}
            for key in schema.get("required", []):
                if key in schema.get("properties", {}):
                    obj[key] = self._get_default(schema["properties"][key])
            return obj
        elif schema_type == "null":
            return None

        return None
