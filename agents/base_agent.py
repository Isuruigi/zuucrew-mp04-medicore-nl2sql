"""Base agent — abstract foundation for all NL2SQL pipeline agents.

All agents inherit from BaseAgent and share the same Anthropic client
and model identifier. The _make_api_call helper provides unified error
handling and token counting.
"""

import logging
import time
from abc import ABC, abstractmethod
from typing import Any

import anthropic
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

_DEFAULT_MODEL = "claude-haiku-4-5-20251001"


class BaseAgent(ABC):
    """Abstract base class for all MediCore NL2SQL agents.

    Provides a shared Anthropic client, model identifier, and a
    rate-limit-aware API call wrapper with retry on transient errors.

    Attributes:
        client: The Anthropic SDK client instance.
        model: Model identifier string (default: claude-haiku-4-5-20251001).
    """

    def __init__(
        self,
        anthropic_client: anthropic.Anthropic,
        model: str = _DEFAULT_MODEL,
    ) -> None:
        """Initialise the agent with a shared Anthropic client.

        Args:
            anthropic_client: An initialised anthropic.Anthropic client.
            model: The Claude model to use for all API calls.
        """
        self.client = anthropic_client
        self.model = model

    @abstractmethod
    def call(self, **kwargs: Any) -> dict[str, Any]:
        """Execute the agent's primary action.

        Subclasses must implement this method to carry out their specific
        classification, generation, or interpretation task.

        Args:
            **kwargs: Agent-specific keyword arguments.

        Returns:
            A dict containing the agent's output (structure varies by subclass).
        """
        ...

    def _make_api_call(
        self,
        system: str,
        messages: list[dict[str, str]],
        max_tokens: int = 1024,
    ) -> tuple[str, int]:
        """Call the Anthropic Messages API with unified error handling.

        Retries up to 2 times on transient API errors (rate limits, server
        errors), with exponential back-off.

        Args:
            system: The system prompt to send with the request.
            messages: The list of user/assistant message dicts.
            max_tokens: Maximum tokens in the completion.

        Returns:
            A tuple of (response_text: str, tokens_used: int).

        Raises:
            RuntimeError: If all retries fail with a non-transient error.
        """
        retries = 3
        backoff = 1.0

        for attempt in range(1, retries + 1):
            try:
                start = time.perf_counter()
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=max_tokens,
                    system=system,
                    messages=messages,
                )
                elapsed = (time.perf_counter() - start) * 1000
                text = response.content[0].text
                tokens = response.usage.input_tokens + response.usage.output_tokens
                logger.debug(
                    "%s API call: %.0fms, %d tokens",
                    self.__class__.__name__,
                    elapsed,
                    tokens,
                )
                return text, tokens

            except anthropic.RateLimitError:
                if attempt < retries:
                    logger.warning(
                        "Rate limit hit, retrying in %.1fs (attempt %d/%d).",
                        backoff,
                        attempt,
                        retries,
                    )
                    time.sleep(backoff)
                    backoff *= 2
                else:
                    raise RuntimeError(
                        "Anthropic API rate limit exceeded after all retries. "
                        "Please wait a moment before trying again."
                    )

            except anthropic.APIStatusError as exc:
                if exc.status_code >= 500 and attempt < retries:
                    logger.warning(
                        "Anthropic server error %d, retrying… (attempt %d/%d)",
                        exc.status_code,
                        attempt,
                        retries,
                    )
                    time.sleep(backoff)
                    backoff *= 2
                else:
                    raise RuntimeError(
                        f"Anthropic API error ({exc.status_code}): {exc.message}"
                    ) from exc

            except anthropic.APIConnectionError as exc:
                if attempt < retries:
                    time.sleep(backoff)
                    backoff *= 2
                else:
                    raise RuntimeError(
                        "Cannot reach the Anthropic API. Check your internet connection."
                    ) from exc
