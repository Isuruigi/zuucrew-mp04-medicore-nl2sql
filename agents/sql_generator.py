"""SQL Generator Agent — generates validated SELECT SQL from natural language.

Agent 2 in the three-agent pipeline. Uses the full schema context and
intent classification to produce a correct PostgreSQL SELECT statement.
"""

import logging
import re
from typing import Any, Optional

import anthropic

from agents.base_agent import BaseAgent
from agents.intent_router import IntentResult

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT_TEMPLATE = """\
You are a PostgreSQL expert for MediCore — a hospital CRM system in Sri Lanka.

DATABASE SCHEMA:
{schema_prompt}

STRICT RULES:
1. Write ONLY a SELECT statement. No INSERT, UPDATE, DELETE, DROP, CREATE, or ALTER.
2. Always use table aliases for readability (e.g., a for appointments, d for doctors).
3. Add LIMIT 1000 unless the query is explicitly asking for aggregations or a COUNT.
4. Use proper JOINs — never implicit cross joins or comma-separated table lists.
5. For date ranges, use BETWEEN or >= / <=.
6. For date arithmetic, use PostgreSQL syntax: CURRENT_DATE - INTERVAL '6 months'.
7. All string comparisons should be case-insensitive: use ILIKE or lower().
8. Return ONLY the raw SQL query — no explanation, no markdown, no semicolons.
9. If the query asks for "this month", use DATE_TRUNC('month', CURRENT_DATE).

{error_context}
"""

_ERROR_CONTEXT_TEMPLATE = (
    "PREVIOUS ATTEMPT FAILED WITH ERROR: {error}\n"
    "The query above was rejected. Carefully fix this specific error "
    "and generate a corrected SQL statement."
)


class SQLGeneratorAgent(BaseAgent):
    """Agent 2: Generates PostgreSQL SELECT queries from natural language.

    Uses schema-aware prompting with role/entity context from the Intent Router.
    Supports retry with error context to fix previously failing queries.

    Attributes:
        schema_prompt: Full schema string injected into every system prompt.
    """

    def __init__(
        self,
        anthropic_client: anthropic.Anthropic,
        schema_prompt: str,
        model: str = "claude-haiku-4-5-20251001",
    ) -> None:
        """Initialise the SQL generator with schema context.

        Args:
            anthropic_client: Shared Anthropic client instance.
            schema_prompt: Full schema string from SchemaInspector.
            model: Claude model identifier.
        """
        super().__init__(anthropic_client, model)
        self.schema_prompt = schema_prompt

    def call(self, **kwargs: Any) -> dict[str, Any]:
        """Delegate to generate() — implements BaseAgent.call().

        Args:
            **kwargs: Must contain 'user_query' and 'intent_result'. May
                contain 'previous_error'.

        Returns:
            dict with 'sql' key containing the generated SQL string.
        """
        sql = self.generate(
            user_query=kwargs["user_query"],
            intent_result=kwargs["intent_result"],
            schema_prompt=self.schema_prompt,
            previous_error=kwargs.get("previous_error"),
        )
        return {"sql": sql}

    def generate(
        self,
        user_query: str,
        intent_result: IntentResult,
        schema_prompt: str,
        previous_error: Optional[str] = None,
    ) -> str:
        """Generate a PostgreSQL SELECT query for the given natural language input.

        Args:
            user_query: The user's original natural language question.
            intent_result: The routing result from IntentRouterAgent.route().
            schema_prompt: Full schema string (may differ from init if RBAC filtered).
            previous_error: If this is a retry, the error from the previous attempt.

        Returns:
            A raw SQL SELECT string without trailing semicolons or markdown fences.
        """
        error_context = (
            _ERROR_CONTEXT_TEMPLATE.format(error=previous_error)
            if previous_error
            else ""
        )

        system = _SYSTEM_PROMPT_TEMPLATE.format(
            schema_prompt=schema_prompt,
            error_context=error_context,
        )

        entities_str = (
            ", ".join(intent_result.entities)
            if intent_result.entities
            else "not specified"
        )
        user_message = (
            f"Generate a PostgreSQL SELECT query for: {user_query}\n"
            f"Relevant entities/tables mentioned: {entities_str}"
        )

        raw, _ = self._make_api_call(
            system=system,
            messages=[{"role": "user", "content": user_message}],
            max_tokens=1024,
        )

        return self._clean_sql(raw)

    @staticmethod
    def _clean_sql(raw: str) -> str:
        """Strip markdown code fences and normalise whitespace from LLM output.

        Args:
            raw: Raw text returned by the Anthropic API.

        Returns:
            Clean SQL string without markdown fences or trailing semicolons.
        """
        sql = raw.strip()
        # Remove ```sql ... ``` or ``` ... ``` fences
        sql = re.sub(r"^```(?:sql)?\s*", "", sql, flags=re.IGNORECASE)
        sql = re.sub(r"\s*```\s*$", "", sql)
        # Remove trailing semicolons
        sql = sql.rstrip(";").strip()
        return sql
