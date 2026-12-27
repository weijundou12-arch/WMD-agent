from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.core.config import get_settings
from app.core.egress import OutboundLedger, outbound_scope
from app.harness.runtime import HarnessRuntime
from app.research import agent
from app.schemas.chat import ChatRequest, EvidenceItem
from app.schemas.harness import HarnessPolicy, HarnessRunRequest
from app.services.model_gateway import ModelGateway
from app.services.store import InMemoryStore
from app.wiki.archive import WikiArchive
from app.wiki.service import WikiService


def _article(url: str, title: str = "Agent Harness documentation") -> EvidenceItem:
    return EvidenceItem(
        id=url, url=url, title=title, snippet="Agent harness checkpoint execution and recovery.",
        source_type="web", retrieval_score=0, rerank_score=0,
    )


def test_arxiv_parses_versioned_primary_records_only():
    feed = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
      <id>http://arxiv.org/abs/2605.27922v2</id><title>Harness Bench</title>
      <summary>Evaluation of the effect of agent harnesses.</summary>
      <published>2026-05-01T10:00:00Z</published></entry>
      <entry><id>https://unrelated.example/abs/2605.88888</id><title>Invalid</title>
      <summary>Do not cite.</summary></entry></feed>"""
    paper, = agent._parse_arxiv(feed)
    assert paper.url == "https://arxiv.org/abs/2605.27922"
    assert paper.research_kind == "preprint"
    assert paper.provenance == "arxiv_api"


async def test_official_search_rejects_mirrors_and_demo():
    search = AsyncMock()
    search.search_index.return_value = [
        _article("https://openai.com.bad.example/index/harness"),
        _article("https://evilopenai.com/index/harness"),
        _article("https://openai.com/index/demo").model_copy(update={"source_type": "demo"}),
        _article("https://openai.com/index/harness-engineering/?tracking=x"),
    ]
    result = await agent._search_official(search, "agent harness")
    item, = result.items
    assert item.url == "https://openai.com/index/harness-engineering"
    assert item.research_kind == "case_study"


async def test_coverage_retry_only_calls_the_sparse_branch(monkeypatch):
    source = _article("https://openai.com/index/harness-engineering").model_copy(
        update={"research_kind": "case_study", "provenance": "official_search"},
    )
    web = AsyncMock(return_value=agent.SearchResult([
        source, source.model_copy(update={"url": "https://anthropic.com/research/checkpoints"}),
    ], "first-party sources"))
    paper = source.model_copy(update={
        "id": "preprint", "title": "Harness Bench",
        "url": "https://arxiv.org/abs/2605.27922v2", "source_type": "paper",
        "research_kind": "preprint", "provenance": "arxiv_api",
    })
    arxiv = AsyncMock(side_effect=[agent.SearchResult([], "empty"), agent.SearchResult([paper], "retry")])
    monkeypatch.setattr(agent, "_search_official", web)
    monkeypatch.setattr(agent, "_search_arxiv", arxiv)
    monkeypatch.setattr(agent, "plan_queries", AsyncMock(return_value=["agent checkpoint", "agent harness"]))
    monkeypatch.setattr(agent, "generate_answer", AsyncMock(return_value=(None, None)))
    response = await agent.research_agent(
        ModelGateway(get_settings()), ChatRequest(question="Agent Harness 可恢复执行"),
        "Agent Harness 可恢复执行", None,
    )
    assert arxiv.await_count == 2 and web.await_count == 1
    assert response.route == "agent_research" and not response.route_decision.need_pubmed
    assert sum("2605.27922" in (item.url or "") for item in response.evidence) == 1
    assert any(step.name == "research coverage retry" for step in response.trace)
    assert response.model_version == "agent-research-source-notes-v1"


async def test_engineering_wiki_is_isolated_versioned_and_reviewed(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "plan_queries", AsyncMock(return_value=[]))
    monkeypatch.setattr(agent, "generate_answer", AsyncMock(return_value=(None, None)))
    arxiv = AsyncMock()
    web = AsyncMock()
    monkeypatch.setattr(agent, "_search_arxiv", arxiv)
    monkeypatch.setattr(agent, "_search_official", web)
    repo = InMemoryStore()
    archive = WikiArchive(tmp_path / "test.sqlite3")
    wiki = WikiService(repo, archive=archive)
    runtime = HarnessRuntime(repository=repo, wiki_service=wiki)
    request = HarnessRunRequest(
        question="Agent Harness 如何做可恢复执行？",
        task_id="agent-research-wiki",
        policy=HarnessPolicy(allowed_tools=set(), max_sources=4, human_review_for_write=False),
    )
    first = await runtime.run(request)
    second = await runtime.run(request)
    assert first.wiki_page and second.wiki_page
    assert first.wiki_page.status == second.wiki_page.status == "draft"
    assert arxiv.await_count == web.await_count == 0
    assert first.budget.tool_calls == 0 and not repo.list_papers()
    assert len(first.response.evidence) == 4
    assert all(item.provenance == "curated_note" for item in first.response.evidence)
    slug = second.wiki_page.slug
    assert [version.version for version in wiki.versions(slug)] == [2, 1]
    prior = wiki.get(slug, 1)
    assert prior and prior.source_trace_id == first.response.trace_id
    assert "adoption" in {section.id for section in prior.sections}
    with pytest.raises(ValueError, match="newer Wiki version"):
        wiki.set_status(slug, "published", 1)
    published = wiki.set_status(slug, "published", 2)
    assert published and published.status == "published"


async def test_unknown_topic_does_not_invent_sources(monkeypatch):
    monkeypatch.setattr(agent, "plan_queries", AsyncMock(return_value=[]))
    monkeypatch.setattr(agent, "generate_answer", AsyncMock(return_value=(None, None)))
    question = "这道菜怎么烤最好吃？"
    ledger = OutboundLedger(allowed=frozenset(), request_limit=1, retry_limit=0, source_limit=1)
    with outbound_scope(ledger):
        response = await agent.research_agent(
            ModelGateway(get_settings()), ChatRequest(question=question), question, None,
        )
    assert response.confidence == "insufficient"
    assert response.evidence == []
