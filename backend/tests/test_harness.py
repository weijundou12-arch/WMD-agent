import asyncio

import httpx
import pytest

from app.core.egress import OutboundDenied, outbound_client, source_limit
from app.harness.graph import ResearchWorkflows
from app.harness.registry import SkillRegistry
from app.harness.runtime import HarnessRuntime
from app.schemas.chat import ChatResponse, EvidenceItem, RouteDecision, TraceStep
from app.schemas.harness import HarnessPolicy, HarnessRunRequest, WorkflowReview
from app.services.store import InMemoryStore
from app.wiki.archive import WikiArchive
from app.wiki.service import WikiService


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
        self.skills = None
        self.calls = 0

    async def run(self, request, *, mode_override=None, skills=None):
        self.calls += 1
        self.skills = skills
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
    orchestrator = FakeOrchestrator(_response())
    runtime = HarnessRuntime(
        orchestrator=orchestrator,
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
    assert orchestrator.skills == result.activated_skills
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


async def test_harness_audits_actual_dispatch_and_applies_source_limit():
    dispatched = []

    def handle(request):
        dispatched.append(request.url.path)
        return httpx.Response(200)

    class GovernedOrchestrator:
        async def run(self, request, *, mode_override=None, skills=None):
            assert source_limit(8) == 1
            for tool in ("web", "literature", "literature"):
                async with outbound_client(tool, transport=httpx.MockTransport(handle)) as client:
                    try:
                        await client.get(f"https://example.test/{tool}")
                    except OutboundDenied:
                        continue
            response = _response()
            return response.model_copy(update={"evidence": response.evidence[:source_limit(8)]})

    runtime = HarnessRuntime(orchestrator=GovernedOrchestrator(), repository=InMemoryStore())
    run = await runtime.run(HarnessRunRequest(
        task_id="clinical-evidence-brief", question="Map the reported outcomes",
        policy=HarnessPolicy(max_tool_calls=1, max_sources=1, allowed_tools={"literature"}),
    ))
    assert dispatched == ["/literature"]
    assert run.budget.tool_calls == 1 and run.budget.denied_calls == 2 and run.budget.sources == 1
    step = next(step for step in run.response.trace if step.name == "outbound_policy")
    assert step.metadata["denied_by_reason"] == {"tool_not_allowed": 1, "request_limit": 1}
    assert source_limit(8) == 8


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


async def test_workflow_review_survives_restart_and_publishes_once(tmp_path, monkeypatch):
    from app.api import routes
    from app.main import app

    path = tmp_path / "workflow.sqlite3"
    archive = WikiArchive(path)
    worker = FakeOrchestrator(_response())
    runtime = HarnessRuntime(orchestrator=worker, wiki_service=WikiService(archive=archive))
    initial = ResearchWorkflows(path, runtime)
    monkeypatch.setattr(routes, "workflows", initial)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test",
    ) as client:
        start = await client.post("/api/workflows", json={
            "task_id": "wiki-topic-builder", "question": "How do reviewers assess evidence?",
        })
        assert start.status_code == 202
        job_id = start.json()["id"]
        await asyncio.wait_for(initial._active[job_id], timeout=10)
        assert archive.list() == []

        restarted = ResearchWorkflows(path, runtime)
        monkeypatch.setattr(routes, "workflows", restarted)
        pending = await client.get(f"/api/workflows/{job_id}")
        assert pending.json()["status"] == "awaiting_review"
        listing = await client.get("/api/workflows")
        assert [item["id"] for item in listing.json()] == [job_id]

        review_url = f"/api/workflows/{job_id}/review"
        for _ in range(2):
            reviewed = await client.post(review_url, json={"decision": "approve"})
            assert reviewed.status_code == 200
            assert reviewed.json()["status"] == "published"
            assert reviewed.json()["run"]["wiki_page"]["version"] == 1

        rejected = await client.post(review_url, json={"decision": "reject"})
        assert rejected.status_code == 409
        assert archive.list()[0].status == "published"
        assert worker.calls == 1
        restored = WikiArchive(path).list()[0]
        assert restored.source_trace_id == worker.response.trace_id
        assert restored.source_workflow_id == job_id


async def test_workflow_continues_after_cancelled_research_and_can_reject(tmp_path):
    entered = asyncio.Event()

    class InterruptedResearch:
        async def run(self, *args, **kwargs):
            entered.set()
            await asyncio.Future()

    path = tmp_path / "resume.sqlite3"
    archive = WikiArchive(path)
    wiki = WikiService(archive=archive)
    failed_process = ResearchWorkflows(path, HarnessRuntime(orchestrator=InterruptedResearch(), wiki_service=wiki))
    job = await failed_process.create(HarnessRunRequest(
        question="What research is available?", task_id="wiki-topic-builder",
    ))
    await asyncio.wait_for(entered.wait(), timeout=10)
    await failed_process.shutdown()
    worker = FakeOrchestrator(_response())
    restarted = ResearchWorkflows(path, HarnessRuntime(orchestrator=worker, wiki_service=wiki))
    assert (await restarted.get(job.id)).status == "paused"

    with pytest.raises(ValueError):
        await restarted.review(job.id, WorkflowReview(decision="approve"))
    assert (await restarted.continue_job(job.id)).status == "running"
    await asyncio.wait_for(restarted._active[job.id], timeout=10)
    rejected = await restarted.review(job.id, WorkflowReview(decision="reject"))
    assert rejected.status == "rejected"
    assert archive.list() == []
    assert worker.calls == 1
