from __future__ import annotations

import asyncio
from time import perf_counter

from app.agents.context import contextualize_question
from app.agents.router import QueryRouter
from app.agents.web_search_agent import WebSearchAgent
from app.core.config import get_settings
from app.core.egress import source_limit, tool_allowed
from app.rag.confidence import (
    calculate_evidence_confidence,
    confidence_label,
    confidence_limitations,
)
from app.rag.pipeline import MedicalRAGPipeline
from app.schemas.chat import AgentMode, ChatRequest, ChatResponse, RouteDecision, TraceStep
from app.services.grounding import Skills, extractive_answer, generate_answer, is_citable
from app.services.model_gateway import ModelGateway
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
        self.model = ModelGateway(get_settings())

    async def run(
        self,
        request: ChatRequest,
        *,
        mode_override: AgentMode | None = None,
        skills: Skills = None,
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
            return await self.medical_pipeline.ask(active_request, decision, skills=skills)
        if decision.query_type == "web_search":
            return await self.web_agent.answer(active_request, decision, skills=skills)
        if decision.query_type == "safe_response":
            return await self._safe_response(active_request, decision, contextual_question, skills)
        return await self._hybrid_response(active_request, decision, contextual_question, skills)

    async def research(self, request: ChatRequest, *, skills: Skills = None) -> ChatResponse:
        from app.research.agent import research_agent

        question, _, _ = contextualize_question(request.question, request.conversation_history)
        return await research_agent(self.model, request, question, skills)

    async def _hybrid_response(
        self,
        request: ChatRequest,
        decision: RouteDecision,
        question: str,
        skills: Skills,
    ) -> ChatResponse:
        started = perf_counter()
        medical_task = self.medical_pipeline.ask(request, decision, skills=skills, synthesize=False)
        if tool_allowed("web"):
            medical, web = await asyncio.gather(
                medical_task, self.web_agent.answer(request, decision, skills=skills, synthesize=False),
            )
        else:
            medical, web = await medical_task, None
        papers = [item for item in medical.evidence if is_citable(item) and item.source_type == "paper"]
        pages = [item for item in web.evidence if is_citable(item)] if web else []
        medical_only = decision.risk_level != "low"
        if medical_only:
            evidence = [*papers[:8], *pages[:4]][:source_limit(12)]
        else:
            evidence = sorted(
                [*papers, *pages], key=lambda item: item.rerank_score, reverse=True,
            )[:source_limit(8)]
        grading_set = [item for item in evidence if item.source_type == "paper"] if medical_only else evidence
        score = calculate_evidence_confidence(grading_set)
        label = confidence_label(score, len(grading_set))
        limitations = (
            confidence_limitations(label, len(grading_set)) if medical_only
            else web.limitations if web else ["Web retrieval was disabled for this workflow."]
        )
        trace = [
            *medical.trace,
            *(web.trace if web else [TraceStep(
                name="web_tool_policy", status="skipped", detail="Web enrichment is disabled for this workflow.",
            )]),
        ]
        answer, model = await generate_answer(
            self.model, request, question, evidence, label, limitations,
            "medical" if medical_only else "hybrid", trace, skills,
        )
        answer = answer or extractive_answer(
            evidence, label, limitations, request.language, medical=medical_only,
        )
        trace.append(
            TraceStep(
                name="hybrid_answer_generation", status="ok" if model else "warning",
                detail="Generated cited synthesis." if model else "Returned extractive evidence.",
                metadata={"paper_evidence_only_for_medical_conclusions": medical_only},
            )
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
            trace=trace,
            latency_ms=int((perf_counter() - started) * 1000),
            model_version=model or "deterministic-evidence-extractor-v2",
        )

    async def _safe_response(
        self,
        request: ChatRequest,
        decision: RouteDecision,
        question: str,
        skills: Skills,
    ) -> ChatResponse:
        hybrid = await self._hybrid_response(request, decision, question, skills)
        safe_prefix = (
            "以下是文献证据摘要。个人诊疗请咨询合格临床医生。\n\n"
            if request.language.lower().startswith("zh")
            else "This is a literature summary. Consult a clinician for individual care.\n\n"
        )
        return hybrid.model_copy(update={"answer": safe_prefix + hybrid.answer})
