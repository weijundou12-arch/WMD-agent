from __future__ import annotations

import asyncio
from time import perf_counter
from typing import Protocol

from app.core.egress import OutboundLedger, ToolCategory, outbound_scope
from app.harness.registry import SkillRegistry, skill_registry
from app.schemas.chat import AgentMode, ChatRequest, ChatResponse, TraceStep
from app.schemas.harness import (
    HarnessBudgetUsage,
    HarnessGuardrailResult,
    HarnessPlanStep,
    HarnessRun,
    HarnessRunRequest,
)
from app.services.grounding import Skills, is_citable
from app.services.orchestrator import AgentOrchestrator
from app.services.store import InMemoryStore, new_trace_id, store
from app.wiki.service import WikiService


class OrchestratorProtocol(Protocol):
    async def run(
        self, request: ChatRequest, *, mode_override: AgentMode | None = None,
        skills: Skills = None,
    ) -> ChatResponse: ...

    async def research(self, request: ChatRequest, *, skills: Skills = None) -> ChatResponse: ...


class HarnessRuntime:
    """Runs reusable task templates through the existing evidence agents."""

    def __init__(
        self,
        *,
        orchestrator: OrchestratorProtocol | None = None,
        registry: SkillRegistry | None = None,
        repository: InMemoryStore | None = None,
        wiki_service: WikiService | None = None,
    ) -> None:
        self.orchestrator = orchestrator or AgentOrchestrator()
        self.registry = registry or skill_registry
        self.repository = repository or store
        self.wiki_service = wiki_service or WikiService(self.repository)

    async def run(self, request: HarnessRunRequest, *, persist: bool = True) -> HarnessRun:
        task = self.registry.get_task(request.task_id)
        if not task:
            raise KeyError(f"Unknown task template: {request.task_id}")

        skill_ids = list(dict.fromkeys([*task.skill_ids, *request.selected_skill_ids]))
        activated_skills = self.registry.activate(skill_ids)
        plan = _build_plan(task.pipeline, skill_ids)
        started = perf_counter()

        chat_request = ChatRequest(
            question=request.question,
            mode=task.default_mode,
            retrieval_level=task.default_retrieval_level,
            evidence_strictness="high",
            language=request.language,
            filters=request.filters,
            conversation_history=request.conversation_history,
        )
        engineering = task.research_profile == "agent_engineering"
        ledger = self._outbound_budget(request, chat_request, engineering=engineering)
        with outbound_scope(ledger):
            async with asyncio.timeout(request.policy.max_runtime_seconds):
                if engineering:
                    response = await self.orchestrator.research(chat_request, skills=activated_skills)
                else:
                    response = await self.orchestrator.run(
                        chat_request, mode_override=task.default_mode, skills=activated_skills,
                    )

        elapsed_ms = int((perf_counter() - started) * 1000)
        guardrails = _evaluate_guardrails(request, response)
        budget = HarnessBudgetUsage(
            tool_calls=ledger.request_count,
            sources=len(response.evidence),
            retries=ledger.retries,
            elapsed_ms=elapsed_ms,
            estimated_tokens=_estimate_tokens(request.question, response),
            denied_calls=sum(ledger.denied.values()),
            requests_by_tool=dict(ledger.sent),
            model_input_tokens=_observed_tokens(response, "input_tokens", "prompt_tokens"),
            model_output_tokens=_observed_tokens(response, "output_tokens", "completion_tokens"),
        )
        guardrails.extend(_evaluate_budget(request, budget))
        blocked = any(item.status == "blocked" for item in guardrails)
        warned = any(item.status == "warning" for item in guardrails)

        publish_to_wiki = (
            request.publish_to_wiki
            if request.publish_to_wiki is not None
            else task.publish_to_wiki
        )
        wiki_page = None
        if publish_to_wiki and (persist or not blocked and response.confidence != "insufficient"):
            wiki_page = self.wiki_service.build_page(
                question=request.question,
                response=response,
                task=task,
                skill_ids=skill_ids,
                review_required=engineering or request.policy.human_review_for_write or blocked or not persist,
            )
            if persist:
                wiki_page = await asyncio.to_thread(self.wiki_service.save, wiki_page)

        if response.confidence == "insufficient" or blocked:
            status = "insufficient"
        elif warned or (wiki_page and wiki_page.status == "draft"):
            status = "needs_review"
        else:
            status = "completed"

        final_plan = _finalize_plan(plan, publish_to_wiki, wiki_page is not None)
        response = response.model_copy(
            update={
                "trace": [
                    TraceStep(
                        name="harness task selection",
                        status="ok",
                        detail=f"Selected task '{task.title}'.",
                        metadata={"task_id": task.id, "mode": task.default_mode},
                    ),
                    TraceStep(
                        name="progressive skill activation",
                        status="ok",
                        detail=f"Activated {len(activated_skills)} task-specific skills.",
                        metadata={"skill_ids": skill_ids},
                    ),
                    *response.trace,
                    TraceStep(
                        name="outbound_policy",
                        status="warning" if budget.denied_calls else "ok",
                        detail=f"Dispatched {budget.tool_calls} HTTP requests. Blocked {budget.denied_calls}.",
                        metadata={
                            "allowed_tools": sorted(ledger.allowed),
                            "requests": dict(ledger.sent), "denied_by_reason": dict(ledger.denied),
                            "http_statuses": dict(ledger.responses), "request_limit": ledger.request_limit,
                            "model_retry_limit": ledger.retry_limit, "model_reserve": ledger.model_reserve,
                        },
                    ),
                    TraceStep(
                        name="harness guardrails",
                        status="warning" if warned or blocked else "ok",
                        detail="; ".join(item.detail for item in guardrails),
                        metadata={"results": [item.model_dump() for item in guardrails]},
                    ),
                    TraceStep(
                        name="knowledge artifact",
                        status="ok" if wiki_page else "skipped",
                        detail=(
                            f"Saved wiki page '{wiki_page.slug}' version {wiki_page.version}."
                            if wiki_page and persist
                            else f"Prepared a review snapshot for '{wiki_page.slug}'."
                            if wiki_page
                            else "Evidence guardrails prevented a Wiki candidate."
                            if publish_to_wiki
                            else "This task did not request a wiki artifact."
                        ),
                        metadata={"wiki_slug": wiki_page.slug if wiki_page else None},
                    ),
                ]
            }
        )

        run = HarnessRun(
            id=new_trace_id("harness"),
            task=task,
            activated_skills=activated_skills,
            status=status,
            plan=final_plan,
            guardrails=guardrails,
            budget=budget,
            response=response,
            wiki_page=wiki_page,
            metadata={
                "harness_version": "wmd-harness-v3",
                "execution_model": "task-template-with-progressive-skills",
            },
        )
        if persist:
            self.repository.add_run(response)
            self.repository.add_harness_run(run)
        return run

    def _outbound_budget(
        self, request: HarnessRunRequest, chat_request: ChatRequest, *, engineering: bool = False,
    ) -> OutboundLedger:
        policy = request.policy
        allowed: set[ToolCategory] = {"model"}
        if engineering:
            allowed.add("literature")
        if chat_request.mode != "web_search":
            allowed.update({"literature", "ranking"})
        if chat_request.mode == "web_search" or (
            chat_request.mode != "medical_rag" and policy.allow_web_fallback
        ):
            allowed.add("web")
        if policy.allowed_tools is not None:
            allowed.intersection_update(policy.allowed_tools)
        reserve = 0
        if "model" in allowed and isinstance(self.orchestrator, AgentOrchestrator):
            stage = chat_request.retrieval_level
            if self.orchestrator.model.available(stage, medical=chat_request.mode == "medical_rag"):
                reserve = min(3, policy.max_tool_calls // 3)
        return OutboundLedger(
            allowed=frozenset(allowed), request_limit=policy.max_tool_calls,
            retry_limit=policy.max_retries, source_limit=policy.max_sources, model_reserve=reserve,
        )


def _build_plan(labels: list[str], skill_ids: list[str]) -> list[HarnessPlanStep]:
    return [
        HarnessPlanStep(
            id=f"step-{index + 1}",
            label=label,
            skill_id=skill_ids[min(index, len(skill_ids) - 1)] if skill_ids else None,
        )
        for index, label in enumerate(labels)
    ]


def _finalize_plan(
    plan: list[HarnessPlanStep],
    publish_requested: bool,
    wiki_created: bool,
) -> list[HarnessPlanStep]:
    finalized: list[HarnessPlanStep] = []
    for step in plan:
        is_publish_step = "publish" in step.label.lower() or "wiki" in step.label.lower()
        if is_publish_step and not publish_requested:
            finalized.append(
                step.model_copy(
                    update={"status": "skipped", "detail": "Wiki publishing was disabled."}
                )
            )
        elif is_publish_step and not wiki_created:
            finalized.append(
                step.model_copy(
                    update={"status": "warning", "detail": "No wiki artifact was created."}
                )
            )
        else:
            finalized.append(
                step.model_copy(update={"status": "completed", "detail": "Step completed."})
            )
    return finalized


def _evaluate_guardrails(
    request: HarnessRunRequest,
    response: ChatResponse,
) -> list[HarnessGuardrailResult]:
    results: list[HarnessGuardrailResult] = []
    source_count = sum(is_citable(item) for item in response.evidence)
    if request.policy.require_citations and not source_count:
        results.append(
            HarnessGuardrailResult(
                name="citation coverage",
                status="blocked",
                detail="Citations are required, but no verifiable evidence was returned.",
            )
        )
    elif source_count < 2:
        results.append(
            HarnessGuardrailResult(
                name="citation coverage",
                status="warning",
                detail=f"Retrieved {source_count} citable sources; independent corroboration is limited.",
            )
        )
    else:
        results.append(
            HarnessGuardrailResult(
                name="citation coverage",
                status="passed",
                detail=f"Retrieved {source_count} citable evidence items.",
            )
        )

    if response.confidence_score >= request.policy.minimum_confidence:
        results.append(
            HarnessGuardrailResult(
                name="evidence confidence gate",
                status="passed",
                detail=(
                    f"Evidence score {response.confidence_score:.2f} meets the "
                    f"{request.policy.minimum_confidence:.2f} threshold."
                ),
            )
        )
    else:
        results.append(
            HarnessGuardrailResult(
                name="evidence confidence gate",
                status="warning" if source_count else "blocked",
                detail=(
                    f"Evidence score {response.confidence_score:.2f} is below the "
                    f"{request.policy.minimum_confidence:.2f} threshold."
                ),
            )
        )
    return results


def _evaluate_budget(
    request: HarnessRunRequest,
    budget: HarnessBudgetUsage,
) -> list[HarnessGuardrailResult]:
    checks = [
        (
            "tool budget",
            budget.denied_calls == 0,
            f"Dispatched {budget.tool_calls}/{request.policy.max_tool_calls} requests and blocked "
            f"{budget.denied_calls} by policy.",
        ),
        (
            "model fallback budget",
            budget.retries <= request.policy.max_retries,
            f"Dispatched {budget.retries}/{request.policy.max_retries} model fallback attempts.",
        ),
        (
            "source budget",
            budget.sources <= request.policy.max_sources,
            f"Used {budget.sources}/{request.policy.max_sources} sources.",
        ),
        (
            "runtime budget",
            budget.elapsed_ms <= request.policy.max_runtime_seconds * 1000,
            f"Used {budget.elapsed_ms} ms of {request.policy.max_runtime_seconds * 1000} ms.",
        ),
    ]
    return [
        HarnessGuardrailResult(
            name=name,
            status="passed" if passed else "warning",
            detail=detail,
        )
        for name, passed, detail in checks
    ]


def _observed_tokens(response: ChatResponse, *keys: str) -> int | None:
    counts = []
    for step in response.trace:
        if not step.name.startswith("model_"):
            continue
        usage = step.metadata.get("usage") or {}
        count = next((usage[key] for key in keys if type(usage.get(key)) is int), None)
        if count is not None:
            counts.append(count)
    return sum(counts) if counts else None


def _estimate_tokens(question: str, response: ChatResponse) -> int:
    evidence_chars = sum(len(item.snippet) for item in response.evidence)
    return max(1, (len(question) + len(response.answer) + evidence_chars) // 4)
