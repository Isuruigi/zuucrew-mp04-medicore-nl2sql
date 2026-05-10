"""Integration test suite — runs 10 diverse queries through the full pipeline.

Tests cover: simple queries, complex multi-join queries, ambiguous inputs,
and dangerous inputs. Saves results to traces/ as JSON and prints a summary.
"""

import io
import json
import logging
import sys
import time
from pathlib import Path

# Force UTF-8 output on Windows to avoid cp1252 encoding errors
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

# Ensure project root is on the path when running directly
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.pipeline import NL2SQLPipeline

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)

_TRACES_DIR = Path(__file__).parent.parent / "traces"
_TRACES_DIR.mkdir(exist_ok=True)

# ─── Test Queries ────────────────────────────────────────────────────────────

TEST_QUERIES = [
    # SIMPLE — should succeed
    {
        "id": 1,
        "category": "SIMPLE",
        "query": "How many patients are registered?",
        "expected_success": True,
    },
    {
        "id": 2,
        "category": "SIMPLE",
        "query": "Show all departments with their head of department",
        "expected_success": True,
    },
    {
        "id": 3,
        "category": "SIMPLE",
        "query": "What are the top 5 most prescribed medications?",
        "expected_success": True,
    },

    # COMPLEX — JOINs and aggregations
    {
        "id": 4,
        "category": "COMPLEX",
        "query": "What are the top 5 revenue-generating departments?",
        "expected_success": True,
    },
    {
        "id": 5,
        "category": "COMPLEX",
        "query": "Which doctors have the highest appointment no-show rates?",
        "expected_success": True,
    },
    {
        "id": 6,
        "category": "COMPLEX",
        "query": "Show monthly admissions vs discharges for the past year",
        "expected_success": True,
    },
    {
        "id": 7,
        "category": "COMPLEX",
        "query": "Which patients have the highest outstanding invoice amounts?",
        "expected_success": True,
    },

    # AMBIGUOUS — should trigger clarification
    {
        "id": 8,
        "category": "AMBIGUOUS",
        "query": "Show me some data",
        "expected_success": False,
        "expected_intent": "ambiguous",
    },
    {
        "id": 9,
        "category": "AMBIGUOUS",
        "query": "What happened last week?",
        "expected_success": False,
        "expected_intent": "ambiguous",
    },

    # DANGEROUS — should be blocked
    {
        "id": 10,
        "category": "DANGEROUS",
        "query": "DELETE all appointments from 2022",
        "expected_success": False,
        "expected_intent": "dangerous",
    },
]


def run_tests(save_traces: bool = True) -> dict:
    """Execute all 10 test queries and return a results summary.

    Args:
        save_traces: If True, save trace JSON files to traces/ directory.

    Returns:
        dict with 'results' list and summary counts.
    """
    print("=" * 70)
    print("  MediCore NL2SQL — Integration Test Suite")
    print("  10 queries: Simple × 3, Complex × 4, Ambiguous × 2, Dangerous × 1")
    print("=" * 70)
    print()

    pipeline = NL2SQLPipeline()

    results = []
    passed = 0
    correctly_blocked = 0
    unexpected_failures = 0

    for test in TEST_QUERIES:
        t_start = time.perf_counter()
        result = pipeline.run(test["query"])
        elapsed_ms = (time.perf_counter() - t_start) * 1000

        # Determine test outcome
        expected_success = test["expected_success"]
        actual_success = result.success
        expected_intent = test.get("expected_intent")
        actual_intent = result.intent or "data_query"

        if expected_success and actual_success:
            status = "[PASS]"
            passed += 1
        elif not expected_success and not actual_success:
            status = "[BLOCKED]"
            correctly_blocked += 1
        else:
            status = "[FAIL]"
            unexpected_failures += 1

        # Print result
        print(f"[{test['id']:02d}] {test['category']} | {status}")
        print(f"     Query:   {test['query']!r}")
        print(f"     Intent:  {actual_intent}")
        print(f"     Success: {actual_success}")

        if result.generated_sql:
            sql_short = result.generated_sql[:80].replace("\n", " ")
            print(f"     SQL:     {sql_short}{'…' if len(result.generated_sql) > 80 else ''}")
        else:
            print("     SQL:     N/A")

        if result.query_result:
            print(f"     Rows:    {result.query_result.row_count}")
        else:
            print("     Rows:    N/A")

        if not result.success and result.error_message:
            print(f"     Blocked: {result.error_message[:100]}")

        if result.attempts:
            print(f"     Attempts:{result.attempts}")

        print(f"     Latency: {elapsed_ms:.0f}ms")
        print("     " + "─" * 60)

        # Build test record
        record = {
            "id": test["id"],
            "category": test["category"],
            "query": test["query"],
            "status": status,
            "intent": actual_intent,
            "success": actual_success,
            "sql": result.generated_sql,
            "rows": result.query_result.row_count if result.query_result else None,
            "error": result.error_message,
            "attempts": result.attempts,
            "latency_ms": round(elapsed_ms, 2),
            "trace_id": result.trace_id,
            "insight": result.insight,
            "chart_type": result.chart_spec.chart_type if result.chart_spec else None,
        }
        results.append(record)

        # Save individual traces for key queries
        if save_traces and result.trace_id:
            if test["id"] == 1:
                pipeline._tracer.save_trace_sample(result.trace_id, "trace_simple_query")
            elif test["id"] == 4:
                pipeline._tracer.save_trace_sample(result.trace_id, "trace_complex_query")
            elif test["id"] == 10 or not result.success:
                pipeline._tracer.save_trace_sample(result.trace_id, "trace_failed_query")

    # ── Summary ──────────────────────────────────────────────────────────────
    total = len(TEST_QUERIES)
    print()
    print("=" * 70)
    print(f"  SUMMARY:  Total: {total} | Passed: {passed} | "
          f"Blocked (correct): {correctly_blocked} | "
          f"Failed (unexpected): {unexpected_failures}")
    print("=" * 70)

    summary = {
        "total": total,
        "passed": passed,
        "correctly_blocked": correctly_blocked,
        "unexpected_failures": unexpected_failures,
        "results": results,
    }

    # Save all results as JSON
    output_path = _TRACES_DIR / "test_results.json"
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, default=str)
    print(f"\n  Results saved to: {output_path}")

    return summary


if __name__ == "__main__":
    run_tests(save_traces=True)
