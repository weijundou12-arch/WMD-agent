from __future__ import annotations

from time import perf_counter
from typing import Protocol

from app.harness.registry import SkillRegistry, skill_registry
from app.schemas.chat import ChatRequest, ChatResponse, TraceStep
from app.schemas.harness import (
    HarnessBudgetUsage,
    HarnessGuardrailResult,
    HarnessPlanStep,
    HarnessRun,
    HarnessRunRequest,
)
from app.services.orchestrator import AgentOrchestrator
from app.services.store import InMemoryStore, new_trace_id, store
from app.wiki.service import WikiService


class OrchestratorProtocol(Protocol):
    async def run(self, request: ChatRequest, *, mode_override=None) -> ChatResponse: ...


class HarnessRuntime:
    """Runs reusable task templates through the existing evidence agents."""

    def __init__(
        self,
        *,
        orchestrator: OrchestratorProtocol | None = None,
        registry: SkillRegistry | None = None,
        repository: InMemoryStore | None = None,
    ) -> None:
        self.orchestrator = orchestrator or AgentOrchestrator()
        self.registry = registry or skill_registry
        self.repository = repository or store
        self.wiki_service = WikiService(self.repository)

    async def run(self, request: HarnessRunRequest) -> HarnessRun:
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
        response = await self.orchestrator.run(
            chat_request,
            mode_override=task.default_mode,
        )

        elapsed_ms = int((perf_counter() - started) * 1000)
        guardrails = _evaluate_guardrails(request, response)
        tool_calls = _estimate_tool_calls(response)
        budget = HarnessBudgetUsage(
            tool_calls=tool_calls,
            sources=len(response.evidence),
            retries=_estimate_retries(response),
            elapsed_ms=elapsed_ms,
            estimated_tokens=_estimate_tokens(request.question, response),
        )
        guardrails.extend(_evaluate_budget(request, budget))

        publish_to_wiki = (
            request.publish_to_wiki
            if request.publish_to_wiki is not None
            else task.publish_to_wiki
        )
        wiki_page = None
        if publish_to_wiki:
            wiki_page = self.wiki_service.publish(
                question=request.question,
                response=response,
                task=task,
                skill_ids=skill_ids,
            )
            if request.policy.human_review_for_write:
                wiki_page = wiki_page.model_copy(update={"status": "draft"})
                self.repository.add_wiki_page(wiki_page)

        blocked = any(item.status == "blocked" for item in guardrails)
        warned = any(item.status == "warning" for item in guardrails)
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
                        name="harness guardrails",
                        status="warning" if warned or blocked else "ok",
                        detail="; ".join(item.detail for item in guardrails),
                        metadata={"results": [item.model_dump() for item in guardrails]},
                    ),
                    TraceStep(
                        name="knowledge artifact",
                        status="ok" if wiki_page else "skipped",
                        detail=(
                            f"Created wiki page '{wiki_page.slug}' version {wiki_page.version}."
                            if wiki_page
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
                "harness_version": "wmd-harness-v1",
                "execution_model": "task-template-with-progressive-skills",
                "framework_adapters": ["OpenAI Agents SDK", "LangGraph", "MCP"],
            },
        )
        self.repository.add_run(response)
        return self.repository.add_harness_run(run)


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
    if request.policy.require_citations and not response.evidence:
        results.append(
            HarnessGuardrailResult(
                name="citation coverage",
                status="blocked",
                detail="Citations are required, but no verifiable evidence was returned.",
            )
        )
    elif len(response.evidence) < 2:
        results.append(
            HarnessGuardrailResult(
                name="citation coverage",
                status="warning",
                detail="Only one source supports this run; independent corroboration is limited.",
            )
        )
    else:
        results.append(
            HarnessGuardrailResult(
                name="citation coverage",
                status="passed",
                detail=f"The answer is grounded in {len(response.evidence)} evidence items.",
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
                status="warning" if response.evidence else "blocked",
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
            budget.tool_calls <= request.policy.max_tool_calls,
            f"Used {budget.tool_calls}/{request.policy.max_tool_calls} estimated tool calls.",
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


def _estimate_tool_calls(response: ChatResponse) -> int:
    tool_terms = ("search", "retriev", "extract", "rerank", "fetch", "query")
    return sum(any(term in step.name.lower() for term in tool_terms) for step in response.trace)


def _estimate_retries(response: ChatResponse) -> int:
    retry_terms = ("retry", "fallback", "rewrite")
    return sum(any(term in step.name.lower() for term in retry_terms) for step in response.trace)


def _estimate_tokens(question: str, response: ChatResponse) -> int:
    evidence_chars = sum(len(item.snippet) for item in response.evidence)
    return max(1, (len(question) + len(response.answer) + evidence_chars) // 4)
