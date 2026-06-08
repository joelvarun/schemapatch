"""LLM-specific JSON corruption patterns for testing and benchmarking.

Each corruption function takes valid JSON text and returns corrupted text
that mimics real LLM output failures.
"""

import json
import random
import re
from typing import Any, Callable, List, Tuple


def truncate_output(text: str, rng: random.Random) -> str:
    """Simulate max-token truncation: cut off at a random point."""
    if len(text) < 10:
        return text
    cut_point = rng.randint(len(text) // 3, len(text) - 2)
    return text[:cut_point]


def add_trailing_comma(text: str, rng: random.Random) -> str:
    """Insert trailing commas before closing braces/brackets."""
    # Find all } and ] positions
    positions = [m.start() for m in re.finditer(r"[}\]]", text)]
    if not positions:
        return text
    pos = rng.choice(positions)
    return text[:pos] + "," + text[pos:]


def break_quotes(text: str, rng: random.Random) -> str:
    """Replace some double quotes with single quotes."""
    chars = list(text)
    quote_positions = [i for i, c in enumerate(chars) if c == '"']
    if len(quote_positions) < 4:
        return text
    # Replace pairs of quotes (key or value boundaries)
    num_to_replace = rng.randint(1, min(3, len(quote_positions) // 2))
    pairs = []
    i = 0
    while i < len(quote_positions) - 1:
        pairs.append((quote_positions[i], quote_positions[i + 1]))
        i += 2
    selected = rng.sample(pairs, min(num_to_replace, len(pairs)))
    for start, end in selected:
        chars[start] = "'"
        chars[end] = "'"
    return "".join(chars)


def wrong_types(json_text: str, rng: random.Random) -> str:
    """Wrap numeric and boolean values in quotes (type confusion)."""
    data = json.loads(json_text)
    _corrupt_types(data, rng, depth=0)
    return json.dumps(data)


def _corrupt_types(data: Any, rng: random.Random, depth: int) -> None:
    """Recursively corrupt types in a parsed JSON structure."""
    if depth > 10:
        return
    if isinstance(data, dict):
        keys = list(data.keys())
        for key in keys:
            val = data[key]
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                if rng.random() < 0.6:
                    data[key] = str(val)
            elif isinstance(val, bool):
                if rng.random() < 0.6:
                    data[key] = str(val)
            elif isinstance(val, (dict, list)):
                _corrupt_types(val, rng, depth + 1)
    elif isinstance(data, list):
        for i, val in enumerate(data):
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                if rng.random() < 0.6:
                    data[i] = str(val)
            elif isinstance(val, bool):
                if rng.random() < 0.6:
                    data[i] = str(val)
            elif isinstance(val, (dict, list)):
                _corrupt_types(val, rng, depth + 1)


def remove_required_fields(json_text: str, rng: random.Random, schema: dict = None) -> str:
    """Remove one or more fields from the top-level object."""
    data = json.loads(json_text)
    if not isinstance(data, dict) or len(data) < 2:
        return json_text
    keys = list(data.keys())
    num_remove = rng.randint(1, max(1, len(keys) // 3))
    to_remove = rng.sample(keys, min(num_remove, len(keys) - 1))
    for key in to_remove:
        del data[key]
    return json.dumps(data)


def add_markdown_fence(text: str, rng: random.Random) -> str:
    """Wrap JSON in markdown code fences with optional commentary."""
    prefix = rng.choice([
        "Here is the JSON output:\n",
        "The result is:\n",
        "Based on the analysis, here is the structured data:\n",
        "",
    ])
    suffix = rng.choice([
        "\nI hope this helps!",
        "\nLet me know if you need changes.",
        "",
    ])
    fence_type = rng.choice(["```json\n", "```\n"])
    return prefix + fence_type + text + "\n```" + suffix


def unquote_keys(text: str, rng: random.Random) -> str:
    """Remove quotes from some object keys (JavaScript-style)."""
    pattern = r'"([a-zA-Z_][a-zA-Z0-9_]*)"(\s*:)'

    def maybe_unquote(match):
        if rng.random() < 0.5:
            return match.group(1) + match.group(2)
        return match.group(0)

    return re.sub(pattern, maybe_unquote, text)


def python_literals(text: str, rng: random.Random) -> str:
    """Replace JSON literals with Python equivalents."""
    if rng.random() < 0.7:
        text = text.replace("null", "None")
    if rng.random() < 0.7:
        text = text.replace("true", "True")
    if rng.random() < 0.7:
        text = text.replace("false", "False")
    return text


def truncate_enum(json_text: str, rng: random.Random, schema: dict = None) -> str:
    """Truncate enum string values to partial prefixes."""
    data = json.loads(json_text)
    _truncate_string_values(data, rng, depth=0)
    return json.dumps(data)


def _truncate_string_values(data: Any, rng: random.Random, depth: int) -> None:
    """Truncate string values to partial prefixes."""
    if depth > 10:
        return
    if isinstance(data, dict):
        for key in data:
            val = data[key]
            if isinstance(val, str) and len(val) > 3:
                if rng.random() < 0.4:
                    cut = rng.randint(2, len(val) - 1)
                    data[key] = val[:cut]
            elif isinstance(val, (dict, list)):
                _truncate_string_values(val, rng, depth + 1)
    elif isinstance(data, list):
        for i, val in enumerate(data):
            if isinstance(val, str) and len(val) > 3:
                if rng.random() < 0.4:
                    cut = rng.randint(2, len(val) - 1)
                    data[i] = val[:cut]
            elif isinstance(val, (dict, list)):
                _truncate_string_values(val, rng, depth + 1)


def multi_corrupt(text: str, rng: random.Random, schema: dict = None) -> str:
    """Apply 2-3 corruption patterns at once."""
    # Choose corruption functions that work on text (not parsed JSON)
    text_corruptions = [
        truncate_output,
        add_trailing_comma,
        break_quotes,
        add_markdown_fence,
        unquote_keys,
        python_literals,
    ]
    num = rng.randint(2, 3)
    chosen = rng.sample(text_corruptions, min(num, len(text_corruptions)))
    for fn in chosen:
        text = fn(text, rng)
    return text


# Registry of all corruption patterns with their weights
CORRUPTION_PATTERNS: List[Tuple[str, Callable, float]] = [
    ("truncation", truncate_output, 0.15),
    ("trailing_comma", add_trailing_comma, 0.10),
    ("single_quotes", break_quotes, 0.10),
    ("wrong_types", wrong_types, 0.15),
    ("missing_fields", remove_required_fields, 0.12),
    ("markdown_fence", add_markdown_fence, 0.08),
    ("unquoted_keys", unquote_keys, 0.08),
    ("python_literals", python_literals, 0.07),
    ("truncated_enums", truncate_enum, 0.05),
    ("multi_corrupt", multi_corrupt, 0.10),
]
