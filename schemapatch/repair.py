"""Main repair interface: two-pass JSON repair (syntax + schema-guided)."""

import json
from typing import Any, Optional

from schemapatch.syntax import SyntaxRepairer
from schemapatch.schema_repair import SchemaRepairer


def repair(broken_json: str, schema: Optional[dict] = None) -> Any:
    """Repair malformed JSON and return parsed Python data.

    Pass 1: Fix syntax errors (truncation, bad quotes, trailing commas, etc.)
    Pass 2: If a JSON Schema is provided, fix semantic errors (wrong types,
             missing fields, invalid enums) using schema constraints.

    Args:
        broken_json: Malformed JSON string from an LLM response.
        schema: Optional JSON Schema dict. When provided, enables semantic
                repair (type coercion, default injection, enum fuzzy matching).

    Returns:
        Parsed and repaired Python object (dict, list, str, int, etc.)

    Raises:
        ValueError: If the input cannot be repaired into valid JSON.
    """
    if not broken_json or not broken_json.strip():
        if schema and schema.get("type") == "object":
            repairer = SchemaRepairer(schema)
            return repairer.repair({})
        raise ValueError("Empty input cannot be repaired")

    # Pass 1: Syntax repair
    syntax_repairer = SyntaxRepairer()
    fixed_text = syntax_repairer.repair(broken_json)

    # Attempt to parse
    data = _try_parse(fixed_text)

    if data is None:
        # Aggressive fallback: try extracting any valid JSON substring
        data = _extract_partial_json(fixed_text)

    if data is None:
        raise ValueError(
            f"Could not repair JSON after syntax pass: {fixed_text[:200]}"
        )

    # Pass 2: Schema-guided semantic repair
    if schema is not None:
        schema_repairer = SchemaRepairer(schema)
        data = schema_repairer.repair(data)

    return data


def repair_to_json(broken_json: str, schema: Optional[dict] = None,
                   indent: Optional[int] = 2) -> str:
    """Repair malformed JSON and return a clean JSON string.

    Same as repair() but returns a formatted JSON string instead of
    a Python object.
    """
    data = repair(broken_json, schema=schema)
    return json.dumps(data, indent=indent, ensure_ascii=False)


def _try_parse(text: str) -> Any:
    """Attempt to parse JSON text, return None on failure."""
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return None


def _extract_partial_json(text: str) -> Any:
    """Try to extract valid JSON from a partially valid string.

    Progressively strips trailing characters to find a valid parse.
    """
    # Try parsing from the start, removing one character at a time from the end
    for end in range(len(text), max(0, len(text) - 50), -1):
        candidate = text[:end]
        # Try to close any open structures
        open_braces = candidate.count("{") - candidate.count("}")
        open_brackets = candidate.count("[") - candidate.count("]")
        closed = candidate + "}" * max(0, open_braces) + "]" * max(0, open_brackets)
        try:
            return json.loads(closed)
        except (json.JSONDecodeError, ValueError):
            continue
    return None
