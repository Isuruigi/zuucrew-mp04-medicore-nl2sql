"""LangFuse observability tracer for the MediCore NL2SQL pipeline.

Wraps the LangFuse Python SDK to create traces and spans for every agent
call. Operates in no-op mode when LANGFUSE_PUBLIC_KEY is not configured,
so the pipeline never fails due to missing observability credentials.
"""

import json
import logging
import os
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

_TRACES_DIR = Path(__file__).parent.parent / "traces"


def _noop(*args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
    """Placeholder that silently ignores all calls in no-op mode."""
    return None


class LangFuseTracer:
    """LangFuse SDK wrapper for pipeline observability.

    Provides clean start_trace / log_span / end_trace methods that map
    directly to LangFuse concepts. Falls back to local-only JSON logging
    when LangFuse credentials are absent.

    Attributes:
        enabled: True when LangFuse is configured and connected.
        _client: The LangFuse client, or None in no-op mode.
        _traces: In-memory dict of active trace data keyed by trace_id.
    """

    def __init__(self) -> None:
        """Initialise the tracer, connecting to LangFuse if credentials exist."""
        public_key = os.getenv("LANGFUSE_PUBLIC_KEY")
        secret_key = os.getenv("LANGFUSE_SECRET_KEY")
        host = os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com")

        self._traces: dict[str, dict[str, Any]] = {}
        _TRACES_DIR.mkdir(parents=True, exist_ok=True)

        if not public_key or not secret_key:
            logger.warning(
                "LANGFUSE_PUBLIC_KEY or LANGFUSE_SECRET_KEY not set. "
                "Tracing will run in local-JSON-only mode."
            )
            self.enabled = False
            self._client = None
            return

        try:
            from langfuse import Langfuse  # type: ignore[import-untyped]
            self._client = Langfuse(
                public_key=public_key,
                secret_key=secret_key,
                host=host,
            )
            self.enabled = True
            logger.info("LangFuse tracer connected to %s", host)
        except Exception as exc:  # noqa: BLE001
            logger.warning("LangFuse initialisation failed: %s — running no-op.", exc)
            self.enabled = False
            self._client = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start_trace(self, name: str, input_data: dict[str, Any]) -> str:
        """Create a new LangFuse trace and return its ID.

        Args:
            name: Human-readable trace name (e.g. 'nl2sql_query').
            input_data: The initial input data to attach to the trace.

        Returns:
            A trace_id string (UUID). Used to correlate all subsequent spans.
        """
        trace_id = str(uuid.uuid4())
        self._traces[trace_id] = {
            "trace_id": trace_id,
            "name": name,
            "input": input_data,
            "spans": [],
            "started_at": datetime.utcnow().isoformat(),
            "total_tokens": 0,
            "status": "running",
        }

        if self.enabled and self._client:
            try:
                trace = self._client.trace(
                    id=trace_id,
                    name=name,
                    input=input_data,
                )
                self._traces[trace_id]["_lf_trace"] = trace
            except Exception as exc:  # noqa: BLE001
                logger.debug("LangFuse trace creation failed: %s", exc)

        return trace_id

    def log_span(
        self,
        trace_id: str,
        name: str,
        input_data: dict[str, Any],
        output_data: dict[str, Any],
        latency_ms: float,
        tokens_used: int = 0,
    ) -> None:
        """Record an individual agent call as a span within a trace.

        Args:
            trace_id: The trace this span belongs to.
            name: Span name (e.g. 'intent_router', 'sql_generator').
            input_data: Input sent to this agent.
            output_data: Output returned by this agent.
            latency_ms: Wall-clock time for the agent call in milliseconds.
            tokens_used: Number of Anthropic tokens consumed, if known.
        """
        span_data = {
            "name": name,
            "input": input_data,
            "output": output_data,
            "latency_ms": round(latency_ms, 2),
            "tokens_used": tokens_used,
            "timestamp": datetime.utcnow().isoformat(),
        }

        if trace_id in self._traces:
            self._traces[trace_id]["spans"].append(span_data)
            self._traces[trace_id]["total_tokens"] += tokens_used

        if self.enabled and self._client and trace_id in self._traces:
            try:
                lf_trace = self._traces[trace_id].get("_lf_trace")
                if lf_trace:
                    lf_trace.span(
                        name=name,
                        input=input_data,
                        output=output_data,
                        metadata={"latency_ms": latency_ms, "tokens_used": tokens_used},
                    )
            except Exception as exc:  # noqa: BLE001
                logger.debug("LangFuse span logging failed: %s", exc)

    def end_trace(
        self,
        trace_id: str,
        output_data: dict[str, Any],
        status: str = "success",
    ) -> None:
        """Finalise a trace with output data and status.

        Args:
            trace_id: The trace to finalise.
            output_data: Final output of the full pipeline run.
            status: 'success' or 'error'.
        """
        if trace_id not in self._traces:
            return

        self._traces[trace_id]["output"] = output_data
        self._traces[trace_id]["status"] = status
        self._traces[trace_id]["ended_at"] = datetime.utcnow().isoformat()

        # Calculate total latency from spans
        total_ms = sum(
            s.get("latency_ms", 0) for s in self._traces[trace_id]["spans"]
        )
        self._traces[trace_id]["total_latency_ms"] = round(total_ms, 2)

        if self.enabled and self._client:
            try:
                lf_trace = self._traces[trace_id].get("_lf_trace")
                if lf_trace:
                    lf_trace.update(output=output_data, status_message=status)
                self._client.flush()
            except Exception as exc:  # noqa: BLE001
                logger.debug("LangFuse end_trace failed: %s", exc)

    def save_trace_sample(self, trace_id: str, filename: str) -> Optional[Path]:
        """Save trace data as a JSON file to the traces/ directory.

        Args:
            trace_id: The trace to serialise.
            filename: Output filename without extension (e.g. 'trace_simple_query').

        Returns:
            The Path to the saved JSON file, or None if trace not found.
        """
        if trace_id not in self._traces:
            logger.warning("Trace %s not found — cannot save.", trace_id)
            return None

        trace_data = {k: v for k, v in self._traces[trace_id].items()
                      if not k.startswith("_")}

        path = _TRACES_DIR / f"{filename}.json"
        try:
            with path.open("w", encoding="utf-8") as f:
                json.dump(trace_data, f, indent=2, default=str)
            logger.info("Trace saved to %s", path)
            return path
        except OSError as exc:
            logger.error("Failed to save trace to %s: %s", path, exc)
            return None

    def get_trace(self, trace_id: str) -> Optional[dict[str, Any]]:
        """Return the in-memory trace dict for a given trace_id.

        Args:
            trace_id: The trace to retrieve.

        Returns:
            The trace dict, or None if not found.
        """
        return self._traces.get(trace_id)
