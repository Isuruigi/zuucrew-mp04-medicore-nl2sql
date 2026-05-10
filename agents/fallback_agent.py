"""Fallback Agent — user-friendly response when all SQL retries fail.

Agent 4 (auxiliary). Called by the pipeline after 3 failed SQL generation
attempts to give the user actionable guidance without exposing raw errors.
"""

import logging
from typing import Any

import anthropic

from agents.base_agent import BaseAgent

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """\
You are a helpful assistant for MediCore Hospital's data intelligence system.

A user tried to query the hospital database but all automated attempts failed.
Your job is to:
1. Apologise briefly (one sentence).
2. Explain in plain, non-technical English what went wrong.
3. Suggest 2-3 rephrased versions of the user's question that are more specific
   and more likely to work against a hospital database.

Keep your total response under 150 words.
Do NOT use technical terms like SQL, query, JOIN, or schema.
"""


class FallbackAgent(BaseAgent):
    """Agent 2b (auxiliary): Handles persistent SQL generation failures.

    Produces a friendly, actionable response when the pipeline exhausts
    all three retry attempts without successfully executing a query.

    The response apologises briefly, explains the issue in plain English,
    and offers rephrased question suggestions.
    """

    def __init__(
        self,
        anthropic_client: anthropic.Anthropic,
        model: str = "claude-haiku-4-5-20251001",
    ) -> None:
        """Initialise the fallback agent.

        Args:
            anthropic_client: Shared Anthropic client instance.
            model: Claude model identifier.
        """
        super().__init__(anthropic_client, model)

    def call(self, **kwargs: Any) -> dict[str, Any]:
        """Delegate to handle() — implements BaseAgent.call().

        Args:
            **kwargs: Must contain 'user_query' and 'last_error'.

        Returns:
            dict with 'message' key containing the friendly fallback text.
        """
        message = self.handle(
            user_query=kwargs["user_query"],
            last_error=kwargs.get("last_error", "Unknown error"),
        )
        return {"message": message}

    def handle(self, user_query: str, last_error: str) -> str:
        """Generate a friendly fallback message after repeated failures.

        Logs the failure at WARNING level and returns a user-facing explanation
        with rephrased question suggestions.

        Args:
            user_query: The user's original natural language question.
            last_error: The last error message from the SQL pipeline.

        Returns:
            A plain-English string (≤150 words) with suggestions.
        """
        logger.warning(
            "FallbackAgent triggered for query %r. Last error: %s",
            user_query,
            last_error,
        )

        user_message = (
            f"User's question: {user_query}\n\n"
            f"What went wrong (technical, for your context only): {last_error}"
        )

        text, _ = self._make_api_call(
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
            max_tokens=300,
        )
        return text.strip()
