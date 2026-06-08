# schemapatch

Schema-guided JSON repair for LLM structured output. Two-pass engine that fixes both syntax errors and semantic violations using target JSON Schema constraints.

## Problem

LLMs produce malformed JSON in 15-30% of structured output calls. Failures include truncation (max tokens hit mid-object), type confusion (numbers wrapped in quotes), missing required fields, Python literals instead of JSON, markdown code fences around the payload, and partial enum values. Existing JSON repair libraries (json_repair, dirty_json) only fix syntax. They can close a missing brace, but they cannot coerce `"42"` to `42` when the schema requires an integer, inject a default for a missing required field, or fuzzy-match `"mod"` to `"moderator"` in an enum. Every production LLM application ends up writing ad-hoc repair logic per schema.

## What It Does

schemapatch repairs broken LLM JSON in two passes:

**Pass 1 (Syntax):** Fixes structural errors without any schema knowledge. Handles markdown fence extraction, single-to-double quote conversion, unquoted key quoting, trailing comma removal, Python literal replacement (True/False/None), broken escape sequences, and truncation completion (closes unclosed strings, objects, and arrays).

**Pass 2 (Schema-Guided):** Validates the parsed result against a JSON Schema and repairs semantic errors. Coerces types (string to int, string to bool), injects defaults for missing required fields, fuzzy-matches invalid enum values using case-insensitive, prefix, substring, and Levenshtein distance matching, wraps scalars into arrays when the schema expects a list, clamps numbers to min/max bounds, and recursively repairs nested objects.

## Why It Is Interesting

No existing open-source library does schema-aware JSON repair. The key insight is that the JSON Schema contains enough information to resolve most ambiguities in malformed LLM output. When you know a field must be an integer, `"42"` is not a mystery. When you know the valid enum values are `["bronze", "silver", "gold", "platinum"]`, a truncated `"gol"` has exactly one plausible completion. This is not heuristic guessing: the schema constrains the repair space to a single correct answer in most cases.

The result: syntax-only repair achieves 54.9% schema validation on corrupted LLM output. Adding schema-guided repair pushes that to 96.3%, a 41.4 percentage point improvement at zero model inference cost.

## Architecture

Two-pass pipeline: syntax repair recovers parseable JSON, then schema-guided repair fixes semantic violations using type coercion, default injection, and fuzzy enum matching.

![Architecture](https://www.figma.com/board/rUpDXfbSPgSHJ299pHYq6z)

[View interactive FigJam diagram](https://www.figma.com/board/rUpDXfbSPgSHJ299pHYq6z)

```mermaid
graph LR
    A[Broken JSON] --> B[Syntax Repair]
    B --> C[json.loads]
    C --> D{Schema?}
    D -->|No| E[Return parsed]
    D -->|Yes| F[Schema Repair]
    F --> G[Valid JSON]

    subgraph "Pass 1: Syntax"
        B
    end
    subgraph "Pass 2: Semantic"
        F
    end
```

## Results

Benchmark: 900 corrupted JSON instances across 6 schemas and 10 LLM-specific corruption patterns (truncation, wrong types, missing fields, trailing commas, single quotes, markdown fences, unquoted keys, Python literals, truncated enums, and multi-pattern corruption).

![Before vs After](docs/before_after.png)

| Metric | No repair | Syntax only | schemapatch |
|---|---|---|---|
| Parse success | 35.4% | 88.0% | 96.3% |
| Schema validation | 8.3% | 54.9% | 96.3% |
| Field accuracy (mean) | 32.5% | 79.7% | 86.9% |

The largest gains come from corruption patterns that syntax repair cannot address: missing required fields (+90.5pp over syntax-only), wrong types (+92.6pp), truncation (+69.0pp), and truncated enum values (+26.8pp). These are the patterns that dominate real LLM failure modes.

![Pattern Breakdown](docs/pattern_breakdown.png)

All numbers are from a single deterministic benchmark run (seed=42). No numbers are estimated or fabricated. The benchmark generates valid JSON instances, applies realistic corruption, and measures repair success with jsonschema validation.

## Installation

```bash
pip install jsonschema matplotlib
```

Clone the repository:

```bash
git clone https://github.com/joelvarun/schemapatch.git
cd schemapatch
pip install -r requirements.txt
```

## Usage

```python
from schemapatch import repair

schema = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "age": {"type": "integer"},
        "role": {"type": "string", "enum": ["admin", "user", "moderator"]},
        "active": {"type": "boolean"},
    },
    "required": ["name", "age", "role", "active"],
}

# Truncated output (LLM hit max tokens)
result = repair('{"name": "Alice", "age": 29, "role": "admin", "active": tr', schema=schema)
# {"name": "Alice", "age": 29, "role": "admin", "active": false}

# Wrong types (numbers as strings)
result = repair('{"name": "Bob", "age": "32", "role": "user", "active": "yes"}', schema=schema)
# {"name": "Bob", "age": 32, "role": "user", "active": true}

# Truncated enum + single quotes + trailing comma
result = repair("{'name': 'Carol', 'age': 45, 'role': 'mod', 'active': true,}", schema=schema)
# {"name": "Carol", "age": 45, "role": "moderator", "active": true}

# Markdown-wrapped output
result = repair('Here is the result:\n```json\n{"name": "Dave", "age": 28}\n```', schema=schema)
# {"name": "Dave", "age": 28, "role": "admin", "active": false}

# Schema-free repair (syntax only)
result = repair("{'items': [1, 2, 3,], 'count': '3',}")
# {"items": [1, 2, 3], "count": "3"}
```

For JSON string output instead of a Python object:

```python
from schemapatch import repair_to_json

json_string = repair_to_json('{"name": "Alice", "age": "29"', schema=schema, indent=2)
```

## How to Run the Benchmark

```bash
python benchmark/run_benchmark.py
```

This generates `docs/before_after.png` and `docs/pattern_breakdown.png` with real measured numbers, and prints a summary table to stdout.

## How to Run the Examples

```bash
python examples/basic_usage.py
```

## Example Output

```
Example 1: Truncated output
  Input:  {"name": "Alice", "age": 29, "role": "admin", "active": tr
  Output: {"name": "Alice", "age": 29, "role": "admin", "active": false}

Example 3: Multiple syntax issues
  Input:  {'name': 'Carol', 'age': 45, 'role': 'mod', 'active': true,}
  Output: {"name": "Carol", "age": 45, "role": "moderator", "active": true}

Example 9: Nested object repair
  Input:  {'order_id': 'ORD-123', 'customer': {'name': 'Hank', 'tier': 'gol'}, 'total': "89.50
  Output: {"order_id": "ORD-123", "customer": {"name": "Hank", "tier": "gold"}, "total": 89.5}
```

## Corruption Patterns Handled

| Pattern | Description | Example |
|---|---|---|
| Truncation | Max tokens cuts off mid-JSON | `{"name": "Ali` |
| Trailing comma | Comma before closing brace | `{"a": 1,}` |
| Single quotes | Python-style quoting | `{'key': 'val'}` |
| Wrong types | Numbers/bools as strings | `{"age": "42"}` |
| Missing fields | Required fields absent | `{"name": "X"}` (missing age, role) |
| Markdown fence | Code block wrapping | `` ```json\n{...}\n``` `` |
| Unquoted keys | JavaScript-style keys | `{name: "X"}` |
| Python literals | True/False/None | `{"active": True}` |
| Truncated enums | Partial enum values | `{"role": "mod"}` |
| Multi-corrupt | 2-3 patterns combined | Single quotes + truncation + trailing comma |

## API Reference

### `repair(broken_json, schema=None)`

Repairs malformed JSON. Returns a Python object (dict, list, etc.).

- `broken_json` (str): The malformed JSON string.
- `schema` (dict, optional): A JSON Schema. When provided, enables type coercion, default injection, and enum fuzzy matching.
- Raises `ValueError` if the input cannot be repaired.

### `repair_to_json(broken_json, schema=None, indent=2)`

Same as `repair()` but returns a formatted JSON string.

### `SyntaxRepairer`

Low-level syntax repair. Use directly if you only want structural fixes without schema validation.

```python
from schemapatch import SyntaxRepairer
repairer = SyntaxRepairer()
fixed_text = repairer.repair("{'key': 'value',}")
```

### `SchemaRepairer`

Low-level schema repair. Use directly if you already have parsed JSON and just need semantic fixes.

```python
from schemapatch import SchemaRepairer
repairer = SchemaRepairer(schema)
fixed_data = repairer.repair({"age": "42", "role": "mod"})
```
