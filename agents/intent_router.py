"""Intent Router Agent — classifies natural language hospital queries.

Agent 1 in the three-agent pipeline. Decides whether a user's question
is a valid data query, ambiguous, dangerous, or out of scope.
"""

import json
import logging
from typing import Any, Optional

import anthropic
from pydantic import BaseModel

from agents.base_agent import BaseAgent

logger = logging.getLogger(__name__)


class IntentResult(BaseModel):
    """Structured classification result from the Intent Router.

    Attributes:
        intent: One of 'data_query', 'ambiguous', 'dangerous', 'out_of_scope'.
        confidence: Confidence score between 0.0 and 1.0.
        entities: List of table names or concepts mentioned in the query.
        clarification_needed: A question to ask the user when intent is ambiguous.
        reasoning: One-sentence explanation of the classification decision.
    """

    intent: str  # 'data_query' | 'ambiguous' | 'dangerous' | 'out_of_scope'
    confidence: float
    entities: list[str]
    clarification_needed: Optional[str] = None
    reasoning: str


class IntentException(Exception):
    """Raised when a query cannot be routed to the SQL generator.

    Attributes:
        intent: The classified intent type.
        message: Human-readable message for the user.
    """

    def __init__(self, intent: str, message: str) -> None:
        """Initialise with intent type and user-facing message.

        Args:
            intent: The non-queryable intent class.
            message: The human-readable explanation or clarification.
        """
        super().__init__(message)
        self.intent = intent
        self.message = message


_SYSTEM_PROMPT_TEMPLATE = """\
You are an intent classifier for MediCore Hospital's data intelligence system.
Your job is to determine whether a user's natural language question can be \
answered by querying the MediCore database.

DATABASE SCHEMA OVERVIEW:
{schema_prompt}

CLASSIFICATION RULES:
- "data_query": The question can clearly be answered with a SQL SELECT query \
against the MediCore database. The required tables and columns exist.
- "ambiguous": The question is unclear, under-specified, or could mean multiple \
different things. Ask one specific clarifying question.
- "dangerous": The request involves deleting, modifying, or exporting sensitive \
patient PII in bulk. Politely refuse.
- "out_of_scope": The question is unrelated to hospital operations, medical records, \
billing, appointments, or staff data.

RESPONSE FORMAT:
Return ONLY valid JSON — no markdown, no explanation, no ```json fences.
{{
  "intent": "data_query" | "ambiguous" | "dangerous" | "out_of_scope",
  "confidence": <float 0.0-1.0>,
  "entities": [<table or concept names from the query>],
  "clarification_needed": <"question to ask" | null>,
  "reasoning": "<one sentence>"
}}
"""


class IntentRouterAgent(BaseAgent):
    """Agent 1: Classifies user queries before SQL generation.

    Uses the full MediCore schema context to accurately determine whether
    a question is answerable as a SQL query, requires clarification, or
    should be blocked.

    Attributes:
        schema_prompt: The formatted schema string from SchemaInspector.
        _system_prompt: The formatted system prompt sent to Claude.
    """

    def __init__(
        self,
        anthropic_client: anthropic.Anthropic,
        schema_prompt: str,
        model: str = "claude-haiku-4-5-20251001",
    ) -> None:
        """Initialise the intent router with schema context.

        Args:
            anthropic_client: Shared Anthropic client instance.
            schema_prompt: Full schema string from SchemaInspector.get_full_schema_prompt().
            model: Claude model identifier.
        """
        super().__init__(anthropic_client, model)
        self.schema_prompt = schema_prompt
        self._system_prompt = _SYSTEM_PROMPT_TEMPLATE.format(
            schema_prompt=schema_prompt
        )

    def call(self, **kwargs: Any) -> dict[str, Any]:
        """Delegate to route() — implements BaseAgent.call().

        Args:
            **kwargs: Must contain 'user_query' key.

        Returns:
            dict representation of IntentResult.
        """
        return self.route(kwargs["user_query"]).model_dump()

    def route(self, user_query: str) -> IntentResult:
        """Classify a natural language query and raise if not routable.

        Args:
            user_query: The user's natural language input.

        Returns:
            An IntentResult for 'data_query' intent.

        Raises:
            IntentException: If intent is 'ambiguous', 'dangerous', or
                'out_of_scope', with an appropriate user-facing message.
        """
        raw, _ = self._make_api_call(
            system=self._system_prompt,
            messages=[{"role": "user", "content": user_query}],
            max_tokens=512,
        )

        result = self._parse_response(raw, user_query)

        if result.intent == "data_query":
            return result

        if result.intent == "ambiguous":
            raise IntentException(
                intent="ambiguous",
                message=(
                    result.clarification_needed
                    or "Could you please clarify your question? "
                    "I'm not sure which data you're asking about."
                ),
            )

        if result.intent == "dangerous":
            raise IntentException(
                intent="dangerous",
                message=(
                    "This request has been blocked for safety reasons. "
                    "Queries that delete, modify, or bulk-export patient information "
                    "are not permitted through this interface."
                ),
            )

        # out_of_scope
        raise IntentException(
            intent="out_of_scope",
            message=(
                "That question doesn't appear to relate to MediCore hospital data. "
                "Try asking about appointments, doctors, diagnoses, billing, or admissions."
            ),
        )

    def _parse_response(self, raw: str, original_query: str) -> IntentResult:
        """Parse the JSON response from Claude into an IntentResult.

        Falls back to 'ambiguous' intent on any parse failure so the pipeline
        never crashes due to unexpected LLM output.

        Args:
            raw: The raw string returned by the Anthropic API.
            original_query: The user's original query (for logging).

        Returns:
            A valid IntentResult, defaulting to 'ambiguous' on failure.
        """
        try:
            # Strip any accidental markdown fences
            text = raw.strip()
            if text.startswith("```"):
                text = text.split("```")[1]
                if text.lower().startswith("json"):
                    text = text[4:].strip()
            data = json.loads(text)
            return IntentResult(**data)
        except (json.JSONDecodeError, ValueError, TypeError) as exc:
            logger.warning(
                "IntentRouter failed to parse JSON for query %r: %s\nRaw: %s",
                original_query,
                exc,
                raw[:300],
            )
            return IntentResult(
                intent="ambiguous",
                confidence=0.0,
                entities=[],
                clarification_needed=(
                    "I couldn't understand your question. Could you rephrase it? "
                    "For example: 'Show me the top 5 revenue-generating departments.'"
                ),
                reasoning="JSON parse failure — defaulting to ambiguous.",
            )
