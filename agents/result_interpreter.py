"""Result Interpreter Agent — charts and insights from SQL query results.

Agent 3 in the three-agent pipeline. Makes two separate API calls:
1. Choose the best chart type and axes (returns JSON ChartSpec).
2. Write a 2-sentence data insight citing specific numbers.
"""

import json
import logging
from typing import Any, Optional

import anthropic
from pydantic import BaseModel

from agents.base_agent import BaseAgent
from core.query_executor import QueryResult

logger = logging.getLogger(__name__)


class ChartSpec(BaseModel):
    """Specification for rendering a Plotly chart.

    Attributes:
        chart_type: One of 'bar', 'line', 'pie', 'table'.
        x_axis: Column name for the x-axis (or labels for pie).
        y_axis: Column name for the y-axis (or values for pie).
        title: Descriptive chart title (must be specific, not generic).
        x_label: Human-readable x-axis label.
        y_label: Human-readable y-axis label.
        color_column: Optional column for grouped/colour-split charts.
    """

    chart_type: str  # 'bar' | 'line' | 'pie' | 'table'
    x_axis: Optional[str] = None
    y_axis: Optional[str] = None
    title: str
    x_label: Optional[str] = None
    y_label: Optional[str] = None
    color_column: Optional[str] = None


_CHART_SYSTEM_PROMPT = """\
You are a data visualisation expert for MediCore Hospital.

Given a user's question and the column names from a SQL query result, \
choose the best chart type and specify axis mappings.

CHART SELECTION RULES:
- "bar": comparisons (top doctors, revenue by department, count by category)
- "line": time series data (monthly trends, weekly counts over time)
- "pie": proportions that sum to 100% (payment method split, gender distribution)
- "table": lists without natural axes (patient records, staff directories)

Return ONLY valid JSON (no markdown, no explanation):
{{
  "chart_type": "bar" | "line" | "pie" | "table",
  "x_axis": "<column name>",
  "y_axis": "<column name>",
  "title": "<specific descriptive title>",
  "x_label": "<human-readable x-axis label>",
  "y_label": "<human-readable y-axis label>",
  "color_column": "<column name or null>"
}}

TITLE EXAMPLES (be this specific):
✓ "Top 10 Revenue-Generating Departments — 2024"
✓ "Monthly Appointment Volume: Jan–Dec 2025"
✗ "Chart" or "Data" (too generic — rejected)
"""

_INSIGHT_SYSTEM_PROMPT = """\
You are a hospital data analyst. Write EXACTLY 2 sentences of insight.

Rules:
- Cite specific numbers from the data (amounts, percentages, counts, dates).
- The first sentence states the key finding with a specific number.
- The second sentence provides context, comparison, or trend.
- Keep total length under 80 words.

BAD: "The chart shows revenue data across departments."
GOOD: "Cardiology generated LKR 4.2M in Q4, representing 23% of total revenue. \
This is a 12% increase compared to the previous quarter."
"""


class ResultInterpreterAgent(BaseAgent):
    """Agent 3: Converts SQL results into charts and written insights.

    Makes two separate API calls per invocation:
    1. Determines chart type, axes, and title based on query + columns.
    2. Writes a 2-sentence data insight citing specific numbers.

    Handles empty result sets gracefully by returning a 'table' chart type
    with an explanatory message.
    """

    def __init__(
        self,
        anthropic_client: anthropic.Anthropic,
        model: str = "claude-haiku-4-5-20251001",
    ) -> None:
        """Initialise the result interpreter.

        Args:
            anthropic_client: Shared Anthropic client instance.
            model: Claude model identifier.
        """
        super().__init__(anthropic_client, model)

    def call(self, **kwargs: Any) -> dict[str, Any]:
        """Delegate to interpret() — implements BaseAgent.call().

        Args:
            **kwargs: Must contain 'user_query' and 'query_result'.

        Returns:
            dict with 'chart_spec' and 'insight' keys.
        """
        chart_spec, insight = self.interpret(
            user_query=kwargs["user_query"],
            query_result=kwargs["query_result"],
        )
        return {"chart_spec": chart_spec.model_dump(), "insight": insight}

    def interpret(
        self,
        user_query: str,
        query_result: QueryResult,
    ) -> tuple[ChartSpec, str]:
        """Produce a ChartSpec and 2-sentence insight from SQL results.

        Empty result sets are handled without an API call, returning a 'table'
        spec and a standard 'no data' message.

        Args:
            user_query: The user's original natural language question.
            query_result: The QueryResult from the executor.

        Returns:
            A tuple of (ChartSpec, insight_text_str).
        """
        if not query_result.data:
            return (
                ChartSpec(
                    chart_type="table",
                    x_axis="",
                    y_axis="",
                    title="No Results Found",
                    x_label="",
                    y_label="",
                ),
                "No data was found for this query. Try adjusting the date range or filters.",
            )

        # --- Call 1: chart spec ---
        chart_spec = self._get_chart_spec(user_query, query_result)

        # --- Call 2: insight text ---
        insight = self._get_insight(user_query, query_result)

        return chart_spec, insight

    def _get_chart_spec(
        self,
        user_query: str,
        query_result: QueryResult,
    ) -> ChartSpec:
        """Determine chart type, axes, and title via API call.

        Args:
            user_query: The user's question.
            query_result: Executed query result with columns and data.

        Returns:
            A validated ChartSpec, defaulting to 'table' on parse failure.
        """
        # Send first 3 rows as context to avoid token overuse
        sample_data = query_result.data[:3] if query_result.data else []

        user_message = (
            f"User question: {user_query}\n"
            f"Column names: {query_result.columns}\n"
            f"Sample rows: {sample_data}\n"
            f"Total rows returned: {query_result.row_count}"
        )

        raw, _ = self._make_api_call(
            system=_CHART_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
            max_tokens=400,
        )

        return self._parse_chart_spec(raw, query_result.columns)

    def _get_insight(
        self,
        user_query: str,
        query_result: QueryResult,
    ) -> str:
        """Generate a 2-sentence data insight via a separate API call.

        Args:
            user_query: The user's question.
            query_result: Full query result (up to first 10 rows sent for context).

        Returns:
            A 2-sentence insight string citing specific numbers, or a fallback.
        """
        # Provide up to 10 rows for insight context
        data_sample = query_result.data[:10] if query_result.data else []

        user_message = (
            f"User question: {user_query}\n"
            f"Query results ({query_result.row_count} total rows):\n{data_sample}"
        )

        text, _ = self._make_api_call(
            system=_INSIGHT_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
            max_tokens=200,
        )
        return text.strip()

    def _parse_chart_spec(
        self,
        raw: str,
        columns: list[str],
    ) -> ChartSpec:
        """Parse the JSON chart specification from the LLM response.

        Falls back to a 'table' chart spec using the first two columns
        if JSON parsing fails.

        Args:
            raw: Raw API response text.
            columns: Column names from the query result (used for fallback).

        Returns:
            A validated ChartSpec object.
        """
        try:
            text = raw.strip()
            if text.startswith("```"):
                text = text.split("```")[1]
                if text.lower().startswith("json"):
                    text = text[4:].strip()
            data = json.loads(text)
            return ChartSpec(**data)
        except (json.JSONDecodeError, ValueError, TypeError) as exc:
            logger.warning("ChartSpec parse failed: %s. Raw: %s", exc, raw[:200])
            # Sensible fallback
            x = columns[0] if columns else "x"
            y = columns[1] if len(columns) > 1 else columns[0] if columns else "y"
            return ChartSpec(
                chart_type="bar",
                x_axis=x,
                y_axis=y,
                title="Query Results",
                x_label=x.replace("_", " ").title(),
                y_label=y.replace("_", " ").title(),
            )
