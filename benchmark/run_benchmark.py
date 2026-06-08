"""Benchmark: measure repair success rates across corruption patterns.

Generates corrupted JSON from known-good instances, then compares:
  1. json.loads (no repair, baseline)
  2. Syntax-only repair (SyntaxRepairer)
  3. Full schemapatch repair (syntax + schema-guided)

Produces docs/before_after.png with real measured numbers.
"""

import json
import os
import random
import sys
from collections import defaultdict
from typing import Any, Dict, List, Tuple

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from schemapatch.syntax import SyntaxRepairer
from schemapatch.schema_repair import SchemaRepairer
from schemapatch.repair import repair, _try_parse
from schemapatch.patterns import CORRUPTION_PATTERNS

# ---------------------------------------------------------------------------
# Test schemas of varying complexity
# ---------------------------------------------------------------------------

SCHEMAS = {
    "simple_user": {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "age": {"type": "integer", "minimum": 0, "maximum": 150},
            "email": {"type": "string"},
            "active": {"type": "boolean"},
        },
        "required": ["name", "age", "email", "active"],
    },
    "product": {
        "type": "object",
        "properties": {
            "id": {"type": "integer"},
            "title": {"type": "string"},
            "price": {"type": "number", "minimum": 0},
            "category": {
                "type": "string",
                "enum": ["electronics", "clothing", "books", "food", "furniture"],
            },
            "in_stock": {"type": "boolean"},
            "tags": {
                "type": "array",
                "items": {"type": "string"},
            },
        },
        "required": ["id", "title", "price", "category", "in_stock"],
    },
    "nested_order": {
        "type": "object",
        "properties": {
            "order_id": {"type": "string"},
            "customer": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "tier": {
                        "type": "string",
                        "enum": ["bronze", "silver", "gold", "platinum"],
                    },
                },
                "required": ["name", "tier"],
            },
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "sku": {"type": "string"},
                        "quantity": {"type": "integer", "minimum": 1},
                        "unit_price": {"type": "number"},
                    },
                    "required": ["sku", "quantity", "unit_price"],
                },
                "minItems": 1,
            },
            "total": {"type": "number"},
            "shipped": {"type": "boolean"},
        },
        "required": ["order_id", "customer", "items", "total", "shipped"],
    },
    "event_log": {
        "type": "object",
        "properties": {
            "timestamp": {"type": "string"},
            "level": {
                "type": "string",
                "enum": ["debug", "info", "warning", "error", "critical"],
            },
            "service": {"type": "string"},
            "message": {"type": "string"},
            "metadata": {
                "type": "object",
                "properties": {
                    "request_id": {"type": "string"},
                    "latency_ms": {"type": "number"},
                    "success": {"type": "boolean"},
                },
                "required": ["request_id"],
            },
        },
        "required": ["timestamp", "level", "service", "message"],
    },
    "ml_prediction": {
        "type": "object",
        "properties": {
            "model_version": {"type": "string"},
            "input_hash": {"type": "string"},
            "predictions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "label": {"type": "string"},
                        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                        "rank": {"type": "integer", "minimum": 1},
                    },
                    "required": ["label", "confidence", "rank"],
                },
            },
            "latency_ms": {"type": "number"},
            "cached": {"type": "boolean"},
        },
        "required": ["model_version", "predictions", "latency_ms", "cached"],
    },
    "api_response": {
        "type": "object",
        "properties": {
            "status": {
                "type": "string",
                "enum": ["success", "error", "partial", "timeout"],
            },
            "code": {"type": "integer"},
            "data": {
                "type": "object",
                "properties": {
                    "results": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "integer"},
                                "value": {"type": "number"},
                                "label": {"type": "string"},
                            },
                            "required": ["id", "value"],
                        },
                    },
                    "page": {"type": "integer", "minimum": 1},
                    "total_pages": {"type": "integer", "minimum": 1},
                },
                "required": ["results", "page", "total_pages"],
            },
            "error_message": {"type": "string"},
        },
        "required": ["status", "code", "data"],
    },
}


# ---------------------------------------------------------------------------
# Instance generators
# ---------------------------------------------------------------------------

def generate_instance(schema_name: str, schema: dict, rng: random.Random) -> dict:
    """Generate a random valid JSON instance for a schema."""
    generators = {
        "simple_user": _gen_simple_user,
        "product": _gen_product,
        "nested_order": _gen_nested_order,
        "event_log": _gen_event_log,
        "ml_prediction": _gen_ml_prediction,
        "api_response": _gen_api_response,
    }
    return generators[schema_name](rng)


def _gen_simple_user(rng: random.Random) -> dict:
    names = ["Alice Chen", "Bob Martinez", "Carol Singh", "Dave Okafor", "Eva Johansson"]
    return {
        "name": rng.choice(names),
        "age": rng.randint(18, 85),
        "email": f"user{rng.randint(1,9999)}@example.com",
        "active": rng.choice([True, False]),
    }


def _gen_product(rng: random.Random) -> dict:
    titles = ["Wireless Mouse", "Cotton T-Shirt", "Python Cookbook", "Granola Bars", "Standing Desk"]
    categories = ["electronics", "clothing", "books", "food", "furniture"]
    tag_pool = ["sale", "new", "popular", "limited", "eco-friendly", "premium"]
    return {
        "id": rng.randint(1000, 99999),
        "title": rng.choice(titles),
        "price": round(rng.uniform(5.0, 999.0), 2),
        "category": rng.choice(categories),
        "in_stock": rng.choice([True, False]),
        "tags": rng.sample(tag_pool, rng.randint(0, 3)),
    }


def _gen_nested_order(rng: random.Random) -> dict:
    tiers = ["bronze", "silver", "gold", "platinum"]
    skus = ["SKU-A100", "SKU-B200", "SKU-C300", "SKU-D400", "SKU-E500"]
    items = []
    for _ in range(rng.randint(1, 4)):
        qty = rng.randint(1, 10)
        price = round(rng.uniform(5.0, 200.0), 2)
        items.append({"sku": rng.choice(skus), "quantity": qty, "unit_price": price})
    total = round(sum(i["quantity"] * i["unit_price"] for i in items), 2)
    return {
        "order_id": f"ORD-{rng.randint(10000, 99999)}",
        "customer": {
            "name": f"Customer {rng.randint(1, 500)}",
            "tier": rng.choice(tiers),
        },
        "items": items,
        "total": total,
        "shipped": rng.choice([True, False]),
    }


def _gen_event_log(rng: random.Random) -> dict:
    levels = ["debug", "info", "warning", "error", "critical"]
    services = ["auth-svc", "payment-api", "search-engine", "notification-worker"]
    messages = [
        "Request processed successfully",
        "Connection timeout after 30s",
        "Rate limit exceeded for client",
        "Database query returned empty result set",
        "Cache miss, falling back to primary store",
    ]
    return {
        "timestamp": f"2026-06-0{rng.randint(1,8)}T{rng.randint(0,23):02d}:{rng.randint(0,59):02d}:{rng.randint(0,59):02d}Z",
        "level": rng.choice(levels),
        "service": rng.choice(services),
        "message": rng.choice(messages),
        "metadata": {
            "request_id": f"req-{rng.randint(10000,99999)}",
            "latency_ms": round(rng.uniform(1.0, 5000.0), 1),
            "success": rng.choice([True, False]),
        },
    }


def _gen_ml_prediction(rng: random.Random) -> dict:
    labels = ["cat", "dog", "bird", "fish", "reptile", "insect"]
    preds = []
    remaining = 1.0
    for rank, label in enumerate(rng.sample(labels, rng.randint(2, 4)), 1):
        conf = round(rng.uniform(0.01, remaining), 4)
        remaining -= conf
        if remaining < 0:
            remaining = 0
        preds.append({"label": label, "confidence": conf, "rank": rank})
    return {
        "model_version": f"v{rng.randint(1,5)}.{rng.randint(0,9)}.{rng.randint(0,20)}",
        "input_hash": f"sha256:{rng.randint(10**15, 10**16-1):x}",
        "predictions": preds,
        "latency_ms": round(rng.uniform(10.0, 500.0), 1),
        "cached": rng.choice([True, False]),
    }


def _gen_api_response(rng: random.Random) -> dict:
    statuses = ["success", "error", "partial", "timeout"]
    results = []
    for i in range(rng.randint(1, 5)):
        results.append({
            "id": rng.randint(1, 10000),
            "value": round(rng.uniform(-100, 100), 3),
            "label": f"item-{rng.randint(1,999)}",
        })
    total_pages = rng.randint(1, 20)
    return {
        "status": rng.choice(statuses),
        "code": rng.choice([200, 201, 400, 404, 500]),
        "data": {
            "results": results,
            "page": rng.randint(1, total_pages),
            "total_pages": total_pages,
        },
        "error_message": "" if rng.random() > 0.3 else "Something went wrong",
    }


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------

def fields_match(original: Any, repaired: Any, depth: int = 0) -> Tuple[int, int]:
    """Count how many fields in the original are correctly present in the repaired output.

    Returns (matched_fields, total_fields).
    """
    if depth > 10:
        return (0, 0)

    if isinstance(original, dict) and isinstance(repaired, dict):
        total = 0
        matched = 0
        for key in original:
            total += 1
            if key in repaired:
                if isinstance(original[key], dict):
                    m, t = fields_match(original[key], repaired[key], depth + 1)
                    matched += m
                    total += t - 1  # already counted the key itself
                elif isinstance(original[key], list) and isinstance(repaired.get(key), list):
                    # For arrays, check element-level matching
                    m, t = fields_match(original[key], repaired[key], depth + 1)
                    matched += m
                    total += t - 1
                else:
                    # Compare values with type coercion tolerance
                    if _values_equivalent(original[key], repaired[key]):
                        matched += 1
        return (matched, total)

    elif isinstance(original, list) and isinstance(repaired, list):
        total = 0
        matched = 0
        for i in range(min(len(original), len(repaired))):
            m, t = fields_match(original[i], repaired[i], depth + 1)
            matched += m
            total += t
        # Count missing elements
        total += max(0, len(original) - len(repaired))
        return (matched, max(total, 1))

    else:
        if _values_equivalent(original, repaired):
            return (1, 1)
        return (0, 1)


def _values_equivalent(a: Any, b: Any) -> bool:
    """Check if two values are equivalent, allowing for type coercion."""
    if a == b:
        return True
    # int/float equivalence
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 0.01
    # String representation equivalence
    if str(a) == str(b):
        return True
    return False


def schema_valid(data: Any, schema: dict) -> bool:
    """Check if data validates against a JSON Schema."""
    try:
        from jsonschema import validate, ValidationError
        validate(instance=data, schema=schema)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Main benchmark
# ---------------------------------------------------------------------------

def run_benchmark(
    instances_per_schema: int = 150,
    seed: int = 42,
) -> Dict[str, Any]:
    """Run the full benchmark and return results."""
    rng = random.Random(seed)

    # Normalize corruption weights
    total_weight = sum(w for _, _, w in CORRUPTION_PATTERNS)
    pattern_names = [name for name, _, _ in CORRUPTION_PATTERNS]
    pattern_funcs = [fn for _, fn, _ in CORRUPTION_PATTERNS]
    pattern_weights = [w / total_weight for _, _, w in CORRUPTION_PATTERNS]

    results = {
        "by_pattern": defaultdict(lambda: {
            "total": 0,
            "baseline_parse": 0,
            "baseline_valid": 0,
            "syntax_parse": 0,
            "syntax_valid": 0,
            "full_parse": 0,
            "full_valid": 0,
            "baseline_field_accuracy": [],
            "syntax_field_accuracy": [],
            "full_field_accuracy": [],
        }),
        "overall": {
            "total": 0,
            "baseline_parse": 0,
            "baseline_valid": 0,
            "syntax_parse": 0,
            "syntax_valid": 0,
            "full_parse": 0,
            "full_valid": 0,
            "baseline_field_accuracy": [],
            "syntax_field_accuracy": [],
            "full_field_accuracy": [],
        },
    }

    syntax_repairer = SyntaxRepairer()

    for schema_name, schema in SCHEMAS.items():
        for _ in range(instances_per_schema):
            # Generate valid instance
            instance = generate_instance(schema_name, schema, rng)
            original_json = json.dumps(instance)

            # Pick a corruption pattern
            pattern_idx = rng.choices(range(len(pattern_names)), weights=pattern_weights, k=1)[0]
            pattern_name = pattern_names[pattern_idx]
            corrupt_fn = pattern_funcs[pattern_idx]

            # Apply corruption
            try:
                if pattern_name in ("missing_fields", "truncated_enums"):
                    corrupted = corrupt_fn(original_json, rng, schema)
                elif pattern_name == "multi_corrupt":
                    corrupted = corrupt_fn(original_json, rng, schema)
                else:
                    corrupted = corrupt_fn(original_json, rng)
            except Exception:
                continue

            results["overall"]["total"] += 1
            results["by_pattern"][pattern_name]["total"] += 1

            # --- Baseline: raw json.loads ---
            baseline_parsed = _try_parse(corrupted)
            if baseline_parsed is not None:
                results["overall"]["baseline_parse"] += 1
                results["by_pattern"][pattern_name]["baseline_parse"] += 1

                if schema_valid(baseline_parsed, schema):
                    results["overall"]["baseline_valid"] += 1
                    results["by_pattern"][pattern_name]["baseline_valid"] += 1

                m, t = fields_match(instance, baseline_parsed)
                acc = m / t if t > 0 else 0
                results["overall"]["baseline_field_accuracy"].append(acc)
                results["by_pattern"][pattern_name]["baseline_field_accuracy"].append(acc)
            else:
                results["overall"]["baseline_field_accuracy"].append(0.0)
                results["by_pattern"][pattern_name]["baseline_field_accuracy"].append(0.0)

            # --- Syntax-only repair ---
            try:
                fixed_text = syntax_repairer.repair(corrupted)
                syntax_parsed = _try_parse(fixed_text)
            except Exception:
                syntax_parsed = None

            if syntax_parsed is not None:
                results["overall"]["syntax_parse"] += 1
                results["by_pattern"][pattern_name]["syntax_parse"] += 1

                if schema_valid(syntax_parsed, schema):
                    results["overall"]["syntax_valid"] += 1
                    results["by_pattern"][pattern_name]["syntax_valid"] += 1

                m, t = fields_match(instance, syntax_parsed)
                acc = m / t if t > 0 else 0
                results["overall"]["syntax_field_accuracy"].append(acc)
                results["by_pattern"][pattern_name]["syntax_field_accuracy"].append(acc)
            else:
                results["overall"]["syntax_field_accuracy"].append(0.0)
                results["by_pattern"][pattern_name]["syntax_field_accuracy"].append(0.0)

            # --- Full schemapatch repair ---
            try:
                full_repaired = repair(corrupted, schema=schema)
                full_parsed = True
            except Exception:
                full_repaired = None
                full_parsed = False

            if full_parsed and full_repaired is not None:
                results["overall"]["full_parse"] += 1
                results["by_pattern"][pattern_name]["full_parse"] += 1

                if schema_valid(full_repaired, schema):
                    results["overall"]["full_valid"] += 1
                    results["by_pattern"][pattern_name]["full_valid"] += 1

                m, t = fields_match(instance, full_repaired)
                acc = m / t if t > 0 else 0
                results["overall"]["full_field_accuracy"].append(acc)
                results["by_pattern"][pattern_name]["full_field_accuracy"].append(acc)
            else:
                results["overall"]["full_field_accuracy"].append(0.0)
                results["by_pattern"][pattern_name]["full_field_accuracy"].append(0.0)

    return results


def generate_chart(results: Dict[str, Any], output_path: str):
    """Generate the before/after comparison chart."""
    overall = results["overall"]
    total = overall["total"]

    if total == 0:
        print("No results to chart.")
        return

    # Compute rates from real measured data
    baseline_parse_rate = overall["baseline_parse"] / total * 100
    syntax_parse_rate = overall["syntax_parse"] / total * 100
    full_parse_rate = overall["full_parse"] / total * 100

    baseline_valid_rate = overall["baseline_valid"] / total * 100
    syntax_valid_rate = overall["syntax_valid"] / total * 100
    full_valid_rate = overall["full_valid"] / total * 100

    def _mean_pct(lst):
        return sum(lst) / len(lst) * 100 if lst else 0

    baseline_field_acc = _mean_pct(overall["baseline_field_accuracy"])
    syntax_field_acc = _mean_pct(overall["syntax_field_accuracy"])
    full_field_acc = _mean_pct(overall["full_field_accuracy"])

    # --- Chart ---
    fig, axes = plt.subplots(1, 3, figsize=(15, 5.5))
    fig.suptitle("schemapatch: Repair Success on Corrupted LLM JSON Output", fontsize=14, fontweight="bold")

    bar_colors = ["#c44e52", "#4c72b0", "#55a868"]
    labels = ["No repair", "Syntax only", "schemapatch"]

    # Panel 1: Parse success rate
    ax = axes[0]
    values = [baseline_parse_rate, syntax_parse_rate, full_parse_rate]
    bars = ax.bar(labels, values, color=bar_colors, edgecolor="black", linewidth=0.5)
    ax.set_ylabel("Rate (%)")
    ax.set_title("Parse Success Rate")
    ax.set_ylim(0, 105)
    for bar, val in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1.5,
                f"{val:.1f}%", ha="center", va="bottom", fontsize=10, fontweight="bold")

    # Panel 2: Schema validation pass rate
    ax = axes[1]
    values = [baseline_valid_rate, syntax_valid_rate, full_valid_rate]
    bars = ax.bar(labels, values, color=bar_colors, edgecolor="black", linewidth=0.5)
    ax.set_ylabel("Rate (%)")
    ax.set_title("Schema Validation Pass Rate")
    ax.set_ylim(0, 105)
    for bar, val in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1.5,
                f"{val:.1f}%", ha="center", va="bottom", fontsize=10, fontweight="bold")

    # Panel 3: Field accuracy
    ax = axes[2]
    values = [baseline_field_acc, syntax_field_acc, full_field_acc]
    bars = ax.bar(labels, values, color=bar_colors, edgecolor="black", linewidth=0.5)
    ax.set_ylabel("Accuracy (%)")
    ax.set_title("Field-Level Accuracy")
    ax.set_ylim(0, 105)
    for bar, val in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1.5,
                f"{val:.1f}%", ha="center", va="bottom", fontsize=10, fontweight="bold")

    plt.tight_layout()
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    plt.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Chart saved to {output_path}")


def generate_pattern_chart(results: Dict[str, Any], output_path: str):
    """Generate per-corruption-pattern breakdown chart."""
    by_pattern = results["by_pattern"]
    if not by_pattern:
        return

    patterns = sorted(by_pattern.keys())
    syntax_rates = []
    full_rates = []

    for p in patterns:
        d = by_pattern[p]
        total = d["total"]
        if total == 0:
            syntax_rates.append(0)
            full_rates.append(0)
            continue
        syntax_rates.append(d["syntax_valid"] / total * 100)
        full_rates.append(d["full_valid"] / total * 100)

    fig, ax = plt.subplots(figsize=(12, 5.5))
    x = range(len(patterns))
    width = 0.35

    bars1 = ax.bar([i - width / 2 for i in x], syntax_rates, width,
                   label="Syntax only", color="#4c72b0", edgecolor="black", linewidth=0.5)
    bars2 = ax.bar([i + width / 2 for i in x], full_rates, width,
                   label="schemapatch", color="#55a868", edgecolor="black", linewidth=0.5)

    ax.set_ylabel("Schema Validation Pass Rate (%)")
    ax.set_title("Repair Effectiveness by Corruption Pattern", fontweight="bold")
    ax.set_xticks(list(x))
    ax.set_xticklabels([p.replace("_", "\n") for p in patterns], fontsize=8)
    ax.legend()
    ax.set_ylim(0, 110)

    for bar, val in zip(bars1, syntax_rates):
        if val > 0:
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1,
                    f"{val:.0f}%", ha="center", va="bottom", fontsize=7)
    for bar, val in zip(bars2, full_rates):
        if val > 0:
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1,
                    f"{val:.0f}%", ha="center", va="bottom", fontsize=7)

    plt.tight_layout()
    parent = os.path.dirname(output_path)
    pattern_path = os.path.join(parent, "pattern_breakdown.png")
    plt.savefig(pattern_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Pattern chart saved to {pattern_path}")


def print_results(results: Dict[str, Any]):
    """Print a summary table to stdout."""
    overall = results["overall"]
    total = overall["total"]

    print(f"\n{'='*65}")
    print(f"  schemapatch benchmark: {total} corrupted JSON instances")
    print(f"  6 schemas, 10 corruption patterns")
    print(f"{'='*65}\n")

    def pct(n):
        return f"{n / total * 100:.1f}%" if total > 0 else "N/A"

    def avg(lst):
        return f"{sum(lst) / len(lst) * 100:.1f}%" if lst else "N/A"

    print(f"  {'Metric':<30} {'No repair':<15} {'Syntax only':<15} {'schemapatch':<15}")
    print(f"  {'-'*30} {'-'*15} {'-'*15} {'-'*15}")
    print(f"  {'Parse success':<30} {pct(overall['baseline_parse']):<15} {pct(overall['syntax_parse']):<15} {pct(overall['full_parse']):<15}")
    print(f"  {'Schema valid':<30} {pct(overall['baseline_valid']):<15} {pct(overall['syntax_valid']):<15} {pct(overall['full_valid']):<15}")
    print(f"  {'Field accuracy (mean)':<30} {avg(overall['baseline_field_accuracy']):<15} {avg(overall['syntax_field_accuracy']):<15} {avg(overall['full_field_accuracy']):<15}")

    print(f"\n  Per-pattern schema validation rates:")
    print(f"  {'-'*60}")
    for pattern_name in sorted(results["by_pattern"].keys()):
        d = results["by_pattern"][pattern_name]
        t = d["total"]
        if t == 0:
            continue
        syn = f"{d['syntax_valid'] / t * 100:.1f}%"
        full = f"{d['full_valid'] / t * 100:.1f}%"
        delta = d['full_valid'] / t * 100 - d['syntax_valid'] / t * 100
        print(f"  {pattern_name:<25} syntax: {syn:<10} full: {full:<10} delta: +{delta:.1f}pp")

    print()


if __name__ == "__main__":
    print("Running schemapatch benchmark...")
    results = run_benchmark(instances_per_schema=150, seed=42)

    docs_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
    chart_path = os.path.join(docs_dir, "before_after.png")

    generate_chart(results, chart_path)
    generate_pattern_chart(results, chart_path)
    print_results(results)
