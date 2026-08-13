"""Application service for grounded research execution."""

from __future__ import annotations

import asyncio
import time
from typing import Sequence

from orchestrator.config import Settings
from orchestrator.research.contracts import (
    ResearchRequest,
    ResearchResult,
    RetrievalOutcome,
    NormalizedEvidence,
    ResearchCitation,
)
from orchestrator.retrieval.base import ReadAdapter
from orchestrator.core.limits import RequestConcurrencyLimiter
from orchestrator.llm.adapter import ModelAdapter
from orchestrator.observability.tracing import TracingManager
from orchestrator.core.ids import new_research_run_id, current_request_id, set_request_context, clear_request_context
from orchestrator.research.prompt import build_research_chain, format_untrusted_evidence


class ResearchService:
    """Orchestrates grounded research synthesis across retrieval adapters."""

    def __init__(
        self,
        settings: Settings,
        lightrag_adapter: ReadAdapter,
        cognee_adapter: ReadAdapter,
        limiter: RequestConcurrencyLimiter,
        model_adapter: ModelAdapter,
        tracing_manager: TracingManager,
    ) -> None:
        self._settings = settings
        self._lightrag = lightrag_adapter
        self._cognee = cognee_adapter
        self._limiter = limiter
        self._model_adapter = model_adapter
        self._tracing = tracing_manager

    async def execute(self, request: ResearchRequest) -> ResearchResult:
        # Validate query length
        if len(request.query) > self._settings.max_input_chars:
            return ResearchResult(
                answer="Input prompt exceeds maximum allowed character length.",
                status="no_evidence",
                uncertainty=1.0,
                reasons=("input_too_long",),
                citations=(),
                correlation_id=current_request_id() or "unknown",
                trace_id="none",
            )

        # Validate dataset mapping
        if request.dataset not in self._settings.research_datasets:
            return ResearchResult(
                answer="Requested dataset is not configured.",
                status="no_evidence",
                uncertainty=1.0,
                reasons=("unsupported_dataset",),
                citations=(),
                correlation_id=current_request_id() or "unknown",
                trace_id="none",
            )

        run_id = new_research_run_id()
        ctx_token = set_request_context(current_request_id() or run_id, research_run_id=run_id)

        start_time = time.monotonic()
        deadline_time = start_time + self._settings.request_timeout_seconds

        acquired_limiter = False
        reasons: list[str] = []

        try:
            # 1. Acquire concurrency slot bounded by deadline
            remaining = deadline_time - time.monotonic()
            if remaining <= 0:
                return self._make_timeout_result("Request timed out before acquiring concurrency slot.")

            try:
                async with self._limiter.acquire():
                    acquired_limiter = True
                    # 2. Concurrently retrieve from LightRAG and Cognee with one allowed retry for transient 5xx/timeout
                    remaining = deadline_time - time.monotonic()
                    if remaining <= 0:
                        return self._make_timeout_result("Request timed out before retrieval.")

                    outcomes = await self._retrieve_both(request, deadline=remaining)
                    lightrag_out, cognee_out = outcomes

                    evidence_list: list[NormalizedEvidence] = []
                    citations: list[ResearchCitation] = []

                    for name, outcome in [("lightrag", lightrag_out), ("cognee", cognee_out)]:
                        if outcome.evidence and outcome.evidence.citations:
                            evidence_list.append(outcome.evidence)
                            citations.extend(outcome.evidence.citations)
                        elif outcome.reason:
                            reasons.append(f"{name}:{outcome.reason}")

                    if not evidence_list:
                        return ResearchResult(
                            answer="No relevant evidence could be retrieved to answer your query.",
                            status="no_evidence",
                            uncertainty=1.0,
                            reasons=tuple(reasons) if reasons else ("no_evidence",),
                            citations=(),
                            correlation_id=current_request_id() or "unknown",
                            trace_id="none",
                        )

                    has_lightrag = lightrag_out.evidence is not None and len(lightrag_out.evidence.citations) > 0
                    has_cognee = cognee_out.evidence is not None and len(cognee_out.evidence.citations) > 0
                    status = "complete" if (has_lightrag and has_cognee) else "degraded"
                    uncertainty = 0.1 if status == "complete" else 0.4

                    # 3. Synthesize response using fixed LCEL chain and 9router ModelAdapter
                    remaining = deadline_time - time.monotonic()
                    if remaining <= 0:
                        return self._make_timeout_result("Request timed out before model synthesis.")

                    formatted_evidence = format_untrusted_evidence(
                        evidence_list,
                        max_total_chars=self._settings.max_evidence_chars_total,
                    )

                    chain = build_research_chain(self._model_adapter)

                    try:
                        answer = await asyncio.wait_for(
                            chain.ainvoke({"query": request.query, "evidence": formatted_evidence}),
                            timeout=remaining,
                        )
                    except asyncio.TimeoutError:
                        return self._make_timeout_result("Model synthesis timed out.")
                    except Exception:
                        return ResearchResult(
                            answer="An error occurred during model synthesis.",
                            status="degraded",
                            uncertainty=0.8,
                            reasons=tuple(reasons + ["synthesis_failed"]),
                            citations=tuple(citations),
                            correlation_id=current_request_id() or "unknown",
                            trace_id="none",
                        )

                    return ResearchResult(
                        answer=answer,
                        status=status,
                        uncertainty=uncertainty,
                        reasons=tuple(reasons),
                        citations=tuple(citations),
                        correlation_id=current_request_id() or "unknown",
                        trace_id="none",
                    )
            except asyncio.TimeoutError:
                return ResearchResult(
                    answer="Server is currently busy. Please try again later.",
                    status="no_evidence",
                    uncertainty=1.0,
                    reasons=("server_busy",),
                    citations=(),
                    correlation_id=current_request_id() or "unknown",
                    trace_id="none",
                )

        finally:
            clear_request_context(ctx_token)

    async def _retrieve_both(
        self, request: ResearchRequest, deadline: float
    ) -> tuple[RetrievalOutcome, RetrievalOutcome]:
        async def fetch_one(adapter: ReadAdapter) -> RetrievalOutcome:
            attempt = 0
            while attempt < 2:
                attempt += 1
                try:
                    out = await adapter.retrieve(request, deadline=deadline)
                    if out.evidence:
                        return out
                    if out.reason in {"upstream_error", "timeout"} and attempt < 2:
                        await asyncio.sleep(0.1)
                        continue
                    return out
                except Exception:
                    if attempt < 2:
                        await asyncio.sleep(0.1)
                        continue
                    return RetrievalOutcome(reason="upstream_error")
            return RetrievalOutcome(reason="upstream_error")

        t1 = asyncio.create_task(fetch_one(self._lightrag))
        t2 = asyncio.create_task(fetch_one(self._cognee))

        try:
            res = await asyncio.gather(t1, t2, return_exceptions=True)
            out1 = res[0] if isinstance(res[0], RetrievalOutcome) else RetrievalOutcome(reason="upstream_error")
            out2 = res[1] if isinstance(res[1], RetrievalOutcome) else RetrievalOutcome(reason="upstream_error")
            return out1, out2
        finally:
            for t in (t1, t2):
                if not t.done():
                    t.cancel()

    def _make_timeout_result(self, msg: str) -> ResearchResult:
        return ResearchResult(
            answer=msg,
            status="no_evidence",
            uncertainty=1.0,
            reasons=("timeout",),
            citations=(),
            correlation_id=current_request_id() or "unknown",
            trace_id="none",
        )
