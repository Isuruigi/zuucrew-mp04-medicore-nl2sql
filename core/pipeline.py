"""NL2SQL Pipeline — orchestrates all three agents with retry logic.

The main entry point for the MediCore intelligence system. Coordinates
schema inspection, intent routing, SQL generation/validation/execution,
and result interpretation. Implements the 3-retry loop with error context.

No external agent frameworks — raw Python only.
"""

import logging
import os
import time
from typing import Optional

import anthropic
from dotenv import load_dotenv
from pydantic import BaseModel

from agents.fallback_agent import FallbackAgent
from agents.intent_router import IntentException, IntentRouterAgent
from agents.result_interpreter import ChartSpec, ResultInterpreterAgent
from agents.sql_generator import SQLGeneratorAgent
from core.query_executor import QueryExecutor, QueryResult
from core.sql_validator import SQLValidator
from db.schema_inspector import SchemaInspector
from observability.langfuse_tracer import LangFuseTracer

load_dotenv()

logger = logging.getLogger(__name__)

_MAX_RETRIES = 3


class PipelineResult(BaseModel):
    """Full result of a single NL2SQL pipeline run.

    Attributes:
        success: True when the pipeline produced a result.
        user_query: The original natural language input.
        intent: The classified intent string.
        generated_sql: The final SQL that was executed (if any).
        query_result: The QueryResult from the database executor.
        chart_spec: The chart specification chosen by the Result Interpreter.
        insight: The 2-sentence AI insight text.
        error_message: Human-readable error if success is False.
        attempts: Number of SQL generation attempts made (1–3).
        trace_id: LangFuse trace ID for this run.
    """

    success: bool
    user_query: str
    intent: Optional[str] = None
    generated_sql: Optional[str] = None
    query_result: Optional[QueryResult] = None
    chart_spec: Optional[ChartSpec] = None
    insight: Optional[str] = None
    error_message: Optional[str] = None
    attempts: int = 0
    trace_id: Optional[str] = None


class NL2SQLPipeline:
    """Synchronous NL2SQL pipeline for the MediCore hospital platform.

    Coordinates all agents without any agent framework. Implements:
    - Schema-aware intent routing
    - 3-attempt SQL generation + validation + execution retry loop
    - Error context passed to SQL Generator on each retry
    - LangFuse observability on every agent call
    - Fallback agent response after all retries are exhausted

    Attributes:
        schema_prompt: Cached schema string loaded at startup.
        valid_tables: List of valid table names for SQL validation.
    """

    def __init__(self) -> None:
        """Initialise the pipeline — loads schema, creates all agents.

        Raises:
            RuntimeError: If ANTHROPIC_API_KEY is not set or DB connection fails.
        """
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set in .env")

        self._anthropic = anthropic.Anthropic(api_key=api_key)

        # --- Infrastructure ---
        self._schema_inspector = SchemaInspector()
        self._executor = QueryExecutor()
        self._tracer = LangFuseTracer()

        # Cache schema at startup (expensive DB call, reuse for entire session)
        logger.info("Loading MediCore schema…")
        self.schema_prompt = self._schema_inspector.get_full_schema_prompt()
        self.valid_tables = self._schema_inspector.get_table_names()
        self._validator = SQLValidator(valid_tables=self.valid_tables)
        logger.info("Schema loaded (%d tables).", len(self.valid_tables))

        # --- Agents ---
        self._intent_router = IntentRouterAgent(
            self._anthropic, schema_prompt=self.schema_prompt
        )
        self._sql_generator = SQLGeneratorAgent(
            self._anthropic, schema_prompt=self.schema_prompt
        )
        self._result_interpreter = ResultInterpreterAgent(self._anthropic)
        self._fallback_agent = FallbackAgent(self._anthropic)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(self, user_query: str) -> PipelineResult:
        """Execute the full NL2SQL pipeline for a natural language query.

        Flow:
            1. Start LangFuse trace
            2. Route intent → return clarification/block if not 'data_query'
            3. Retry loop (up to 3 attempts):
               a. Generate SQL (with previous error context on retries)
               b. Validate SQL (safety + syntax + table check)
               c. Execute SQL → if error, continue retrying
            4. After success: interpret results (chart + insight)
            5. After 3 failures: invoke FallbackAgent
            6. End trace, return PipelineResult

        Args:
            user_query: The user's natural language question.

        Returns:
            A PipelineResult regardless of success or failure.
        """
        trace_id = self._tracer.start_trace(
            "nl2sql_query", {"user_query": user_query}
        )

        # ── Step 1: Intent routing ────────────────────────────────────
        t0 = time.perf_counter()
        try:
            intent_result = self._intent_router.route(user_query)
            latency = (time.perf_counter() - t0) * 1000
            self._tracer.log_span(
                trace_id, "intent_router",
                {"query": user_query},
                {"intent": intent_result.intent, "entities": intent_result.entities,
                 "confidence": intent_result.confidence},
                latency_ms=latency,
            )
        except IntentException as exc:
            latency = (time.perf_counter() - t0) * 1000
            self._tracer.log_span(
                trace_id, "intent_router",
                {"query": user_query},
                {"intent": exc.intent, "message": exc.message},
                latency_ms=latency,
            )
            self._tracer.end_trace(trace_id, {"status": exc.intent}, status="error")
            return PipelineResult(
                success=False,
                user_query=user_query,
                intent=exc.intent,
                error_message=exc.message,
                trace_id=trace_id,
            )

        # ── Step 2: SQL generation + validation + execution retry loop ─
        last_error: Optional[str] = None
        generated_sql: Optional[str] = None
        query_result: Optional[QueryResult] = None
        attempts = 0

        for attempt in range(1, _MAX_RETRIES + 1):
            attempts = attempt
            logger.info("SQL attempt %d/%d for: %r", attempt, _MAX_RETRIES, user_query)

            # --- Generate ---
            t0 = time.perf_counter()
            generated_sql = self._sql_generator.generate(
                user_query=user_query,
                intent_result=intent_result,
                schema_prompt=self.schema_prompt,
                previous_error=last_error,
            )
            gen_latency = (time.perf_counter() - t0) * 1000
            self._tracer.log_span(
                trace_id, f"sql_generator_attempt_{attempt}",
                {"query": user_query, "previous_error": last_error},
                {"sql": generated_sql},
                latency_ms=gen_latency,
            )
            logger.debug("Generated SQL: %s", generated_sql)

            # --- Validate ---
            validation = self._validator.validate(generated_sql)
            if not validation.is_safe:
                # Safety failure: do not retry, return immediately
                self._tracer.end_trace(
                    trace_id, {"error": validation.error_message}, status="error"
                )
                return PipelineResult(
                    success=False,
                    user_query=user_query,
                    intent=intent_result.intent,
                    generated_sql=generated_sql,
                    error_message=validation.error_message,
                    attempts=attempts,
                    trace_id=trace_id,
                )
            if not validation.is_valid:
                last_error = validation.error_message
                logger.warning("Validation failed (attempt %d): %s", attempt, last_error)
                continue

            # --- Execute ---
            t0 = time.perf_counter()
            query_result = self._executor.execute(generated_sql)
            exec_latency = (time.perf_counter() - t0) * 1000
            self._tracer.log_span(
                trace_id, f"query_executor_attempt_{attempt}",
                {"sql": generated_sql},
                {"success": query_result.success, "row_count": query_result.row_count,
                 "error": query_result.error},
                latency_ms=exec_latency,
            )

            if not query_result.success:
                last_error = query_result.error
                logger.warning("Execution failed (attempt %d): %s", attempt, last_error)
                continue

            # ── SUCCESS PATH ──────────────────────────────────────────
            logger.info(
                "Query succeeded on attempt %d — %d rows in %.0fms",
                attempt, query_result.row_count, exec_latency,
            )
            break

        else:
            # All retries exhausted → Fallback
            logger.warning("All %d attempts failed. Invoking FallbackAgent.", _MAX_RETRIES)
            t0 = time.perf_counter()
            fallback_msg = self._fallback_agent.handle(
                user_query=user_query, last_error=last_error or "Unknown error"
            )
            fallback_latency = (time.perf_counter() - t0) * 1000
            self._tracer.log_span(
                trace_id, "fallback_agent",
                {"query": user_query, "last_error": last_error},
                {"message": fallback_msg},
                latency_ms=fallback_latency,
            )
            self._tracer.end_trace(
                trace_id, {"error": fallback_msg}, status="error"
            )
            return PipelineResult(
                success=False,
                user_query=user_query,
                intent=intent_result.intent,
                generated_sql=generated_sql,
                error_message=fallback_msg,
                attempts=attempts,
                trace_id=trace_id,
            )

        # ── Step 3: Result interpretation ─────────────────────────────
        t0 = time.perf_counter()
        chart_spec, insight = self._result_interpreter.interpret(
            user_query=user_query, query_result=query_result
        )
        interp_latency = (time.perf_counter() - t0) * 1000
        self._tracer.log_span(
            trace_id, "result_interpreter",
            {"query": user_query, "row_count": query_result.row_count},
            {"chart_type": chart_spec.chart_type, "title": chart_spec.title,
             "insight": insight},
            latency_ms=interp_latency,
        )

        self._tracer.end_trace(
            trace_id,
            {
                "success": True,
                "sql": generated_sql,
                "rows": query_result.row_count,
                "chart_type": chart_spec.chart_type,
            },
            status="success",
        )

        return PipelineResult(
            success=True,
            user_query=user_query,
            intent=intent_result.intent,
            generated_sql=generated_sql,
            query_result=query_result,
            chart_spec=chart_spec,
            insight=insight,
            attempts=attempts,
            trace_id=trace_id,
        )
