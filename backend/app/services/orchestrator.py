from __future__ import annotations

from app.agents.context import contextualize_question
from app.agents.router import QueryRouter
from app.agents.web_search_agent import WebSearchAgent
from app.rag.confidence import (
    calculate_evidence_confidence,
    confidence_label,
    confidence_limitations,
)
from app.rag.pipeline import MedicalRAGPipeline
from app.schemas.chat import AgentMode, ChatRequest, ChatResponse, RouteDecision
from app.services.answering import synthesize_answer
from app.services.store import new_trace_id


class AgentOrchestrator:
    """Single execution surface shared by chat routes and the task harness."""

    def __init__(
        self,
        *,
        query_router: QueryRouter | None = None,
        medical_pipeline: MedicalRAGPipeline | None = None,
        web_agent: WebSearchAgent | None = None,
    ) -> None:
        self.query_router = query_router or QueryRouter()
        self.medical_pipeline = medical_pipeline or MedicalRAGPipeline()
        self.web_agent = web_agent or WebSearchAgent()

    async def run(
        self,
        request: ChatRequest,
        *,
        mode_override: AgentMode | None = None,
    ) -> ChatResponse:
        active_request = (
            request.model_copy(update={"mode": mode_override}) if mode_override else request
        )
        contextual_question, _, _ = contextualize_question(
            active_request.question,
            active_request.conversation_history,
        )
        decision = self.query_router.route(
            contextual_question,
            active_request.mode,
            active_request.language,
        )

        if decision.query_type == "medical_literature_rag":
            return await self.medical_pipeline.ask(active_request, decision)
        if decision.query_type == "web_search":
            return await self.web_agent.answer(active_request, decision)
        if decision.query_type == "safe_response":
            return await self._safe_response(active_request, decision)
        return await self._hybrid_response(active_request, decision)

    async def _hybrid_response(
        self,
        request: ChatRequest,
        decision: RouteDecision,
    ) -> ChatResponse:
        medical = await self.medical_pipeline.ask(request, decision)
        web = await self.web_agent.answer(request, decision)
        evidence = sorted(
            [*medical.evidence, *web.evidence],
            key=lambda item: item.rerank_score,
            reverse=True,
        )[:8]
        score = calculate_evidence_confidence(evidence)
        label = confidence_label(score, len(evidence))
        limitations = confidence_limitations(label, len(evidence))
        answer = synthesize_answer(
            request.question,
            evidence,
            label,
            limitations,
            request.language,
        )
        return ChatResponse(
            answer=answer,
            confidence=label,
            confidence_score=score,
            route=decision.query_type,
            evidence=evidence,
            limitations=limitations,
            trace_id=new_trace_id(),
            route_decision=decision,
            trace=[*medical.trace, *web.trace],
            latency_ms=medical.latency_ms + web.latency_ms,
            model_version="deterministic-hybrid-evidence-synthesizer-v1",
        )

    async def _safe_response(
        self,
        request: ChatRequest,
        decision: RouteDecision,
    ) -> ChatResponse:
        hybrid = await self._hybrid_response(request, decision)
        safe_prefix = (
            "这是一个高风险医学问题，我不能把检索结果转换成个人诊断或治疗指令。"
            "下面只总结可追溯证据，并建议由合格临床医生结合个人病史判断。\n\n"
        )
        return hybrid.model_copy(update={"answer": safe_prefix + hybrid.answer})
