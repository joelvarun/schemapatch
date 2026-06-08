"""Basic usage examples for schemapatch."""

import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schemapatch import repair, repair_to_json


def main():
    # Define a target schema for the LLM output
    schema = {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "age": {"type": "integer", "minimum": 0},
            "role": {"type": "string", "enum": ["admin", "user", "moderator"]},
            "active": {"type": "boolean"},
            "tags": {
                "type": "array",
                "items": {"type": "string"},
            },
        },
        "required": ["name", "age", "role", "active"],
    }

    # ---------------------------------------------------------------
    # Example 1: Truncated output (LLM hit max tokens)
    # ---------------------------------------------------------------
    print("Example 1: Truncated output")
    broken = '{"name": "Alice", "age": 29, "role": "admin", "active": tr'
    print(f"  Input:  {broken}")
    result = repair(broken, schema=schema)
    print(f"  Output: {json.dumps(result)}")
    print()

    # ---------------------------------------------------------------
    # Example 2: Wrong types (LLM wrapped numbers in quotes)
    # ---------------------------------------------------------------
    print("Example 2: Wrong types")
    broken = '{"name": "Bob", "age": "thirty-two", "role": "user", "active": "yes"}'
    print(f"  Input:  {broken}")
    result = repair(broken, schema=schema)
    print(f"  Output: {json.dumps(result)}")
    print()

    # ---------------------------------------------------------------
    # Example 3: Truncated enum + single quotes + trailing comma
    # ---------------------------------------------------------------
    print("Example 3: Multiple syntax issues")
    broken = "{'name': 'Carol', 'age': 45, 'role': 'mod', 'active': true,}"
    print(f"  Input:  {broken}")
    result = repair(broken, schema=schema)
    print(f"  Output: {json.dumps(result)}")
    print()

    # ---------------------------------------------------------------
    # Example 4: Markdown-wrapped output with commentary
    # ---------------------------------------------------------------
    print("Example 4: Markdown-wrapped JSON")
    broken = """Here is the user data:
```json
{"name": "Dave", "age": 28, "role": "admin", "active": true}
```
Let me know if you need changes."""
    print(f"  Input:  {broken[:60]}...")
    result = repair(broken, schema=schema)
    print(f"  Output: {json.dumps(result)}")
    print()

    # ---------------------------------------------------------------
    # Example 5: Missing required fields
    # ---------------------------------------------------------------
    print("Example 5: Missing required fields")
    broken = '{"name": "Eve"}'
    print(f"  Input:  {broken}")
    result = repair(broken, schema=schema)
    print(f"  Output: {json.dumps(result)}")
    print()

    # ---------------------------------------------------------------
    # Example 6: Python literals instead of JSON
    # ---------------------------------------------------------------
    print("Example 6: Python literals")
    broken = "{'name': 'Frank', 'age': 50, 'role': 'admin', 'active': True, 'tags': None}"
    print(f"  Input:  {broken}")
    result = repair(broken, schema=schema)
    print(f"  Output: {json.dumps(result)}")
    print()

    # ---------------------------------------------------------------
    # Example 7: Unquoted keys
    # ---------------------------------------------------------------
    print("Example 7: Unquoted keys")
    broken = '{name: "Grace", age: 33, role: "moderator", active: false}'
    print(f"  Input:  {broken}")
    result = repair(broken, schema=schema)
    print(f"  Output: {json.dumps(result)}")
    print()

    # ---------------------------------------------------------------
    # Example 8: Schema-free repair (syntax only)
    # ---------------------------------------------------------------
    print("Example 8: Schema-free repair")
    broken = "{'items': [1, 2, 3,], 'count': '3',}"
    print(f"  Input:  {broken}")
    result = repair(broken)  # no schema
    print(f"  Output: {json.dumps(result)}")
    print()

    # ---------------------------------------------------------------
    # Example 9: Nested object with multiple issues
    # ---------------------------------------------------------------
    print("Example 9: Nested object repair")
    nested_schema = {
        "type": "object",
        "properties": {
            "order_id": {"type": "string"},
            "customer": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "tier": {"type": "string", "enum": ["bronze", "silver", "gold", "platinum"]},
                },
                "required": ["name", "tier"],
            },
            "total": {"type": "number"},
        },
        "required": ["order_id", "customer", "total"],
    }
    broken = """{'order_id': 'ORD-123', 'customer': {'name': 'Hank', 'tier': 'gol'}, 'total': "89.50"""
    print(f"  Input:  {broken}")
    result = repair(broken, schema=nested_schema)
    print(f"  Output: {json.dumps(result)}")
    print()


if __name__ == "__main__":
    main()
