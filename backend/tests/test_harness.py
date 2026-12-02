from app.harness.registry import SkillRegistry
from app.harness.runtime import HarnessRuntime
from app.schemas.chat import ChatResponse, EvidenceItem, RouteDecision, TraceStep
from app.schemas.harness import HarnessRunRequest
from app.services.store import InMemoryStore


def _response(with_evidence: bool = True) -> ChatResponse:
    evidence = []
    if with_evidence:
        evidence = [
            EvidenceItem(
                id="pmid-1",
                title="Direct clinical study",
                source_type="paper",
                pmid="1",
                journal="Evidence Journal",
                year=2026,
                study_type="Randomized controlled trial",
                snippet="The study directly measured the requested outcome.",
                support_level="direct",
                retrieval_score=0.86,
                rerank_score=0.92,
                source_quality_score=0.95,
            ),
            EvidenceItem(
                id="pmid-2",
                title="Systematic review",
                source_type="paper",
                pmid="2",
                journal="Review Journal",
                year=2025,
                study_type="Systematic review",
                snippet="The review found broadly consistent evidence.",
                support_level="direct",
                retrieval_score=0.82,
                rerank_score=0.89,
                source_quality_score=0.95,
            ),
        ]
    return ChatResponse(
        answer="Direct Answer: The available evidence supports a cautious conclusion.",
        confidence="strong" if evidence else "insufficient",
        confidence_score=0.82 if evidence else 0.0,
        route="hybrid",
        evidence=evidence,
        limitations=[] if evidence else ["No evidence was retrieved."],
        trace_id="run-test",
        route_decision=RouteDecision(
            query_type="hybrid",
            need_web_search=True,
            need_pubmed=True,
            need_fulltext=False,
            risk_level="medical_low",
            language="en",
            rationale="Test route",
        ),
        trace=[
            TraceStep(
                name="hybrid retrieval",
                status="ok",
                detail="Retrieved evidence.",
            )
        ],
        latency_ms=120,
    )


class FakeOrchestrator:
    def __init__(self, response: ChatResponse) -> None:
        self.response = response

    async def run(self, request, *, mode_override=None):
        return self.response


def test_registry_uses_progressive_disclosure():
    registry = SkillRegistry()

    summary = registry.get_skill("medical-literature-review")
    active = registry.get_skill("medical-literature-review", activate=True)

    assert summary is not None
    assert summary.instructions is None
    assert summary.disclosure == "summary"
    assert active is not None
    assert active.disclosure == "active"
    assert "Medical Literature Review" in (active.instructions or "")


async def test_harness_activates_skills_and_creates_reviewable_wiki():
    repository = InMemoryStore()
    runtime = HarnessRuntime(
        orchestrator=FakeOrchestrator(_response()),
        repository=repository,
    )

    result = await runtime.run(
        HarnessRunRequest(
            question="What does the evidence show?",
            task_id="deep-research-brief",
            language="en",
        )
    )

    assert result.status == "needs_review"
    assert len(result.activated_skills) == 8
    assert all(skill.disclosure == "active" for skill in result.activated_skills)
    assert all(step.status == "completed" for step in result.plan)
    assert result.wiki_page is not None
    assert result.wiki_page.status == "draft"
    assert result.wiki_page.source_trace_id == "run-test"
    assert repository.get_harness_run(result.id) is not None


async def test_harness_fails_closed_without_citations():
    repository = InMemoryStore()
    runtime = HarnessRuntime(
        orchestrator=FakeOrchestrator(_response(with_evidence=False)),
        repository=repository,
    )

    result = await runtime.run(
        HarnessRunRequest(
            question="Unsupported claim",
            task_id="live-fact-check",
            language="en",
        )
    )

    assert result.status == "insufficient"
    assert any(item.status == "blocked" for item in result.guardrails)
    assert result.wiki_page is None


async def test_wiki_updates_keep_a_stable_slug_and_increment_version():
    repository = InMemoryStore()
    runtime = HarnessRuntime(
        orchestrator=FakeOrchestrator(_response()),
        repository=repository,
    )
    request = HarnessRunRequest(
        question="Stable wiki topic",
        task_id="wiki-topic-builder",
        language="en",
    )

    first = await runtime.run(request)
    second = await runtime.run(request)

    assert first.wiki_page is not None
    assert second.wiki_page is not None
    assert first.wiki_page.slug == second.wiki_page.slug
    assert second.wiki_page.version == 2
