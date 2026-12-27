from __future__ import annotations

import asyncio
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from urllib.parse import urlsplit, urlunsplit
from uuid import NAMESPACE_URL, uuid5

import httpx
from bs4 import BeautifulSoup
from lxml import etree

from app.core.egress import outbound_client, source_limit, tool_allowed
from app.research.catalog import NOTES
from app.schemas.chat import ChatRequest, ChatResponse, EvidenceItem, RouteDecision, TraceStep
from app.search.web import WebSearchClient
from app.services.grounding import Skills, format_answer, generate_answer, is_citable, plan_queries
from app.services.model_gateway import ModelGateway
from app.services.store import new_trace_id

_TOPICS = {
    "harness": ("agent harness", ("harness", "runtime", "checkpoint", "resum", "框架", "恢复", "门控", "工程")),
    "context": ("agent context memory", ("context", "memory", "skills", "上下文", "记忆", "技能")),
    "search": ("deep research agents", ("deep research", "browsecomp", "browser", "search", "检索", "搜索", "搜素")),
    "evaluation": ("agent benchmark evaluation", ("eval", "benchmark", "评估", "评测", "引用", "基准")),
    "tools": ("agent tool use MCP", ("MCP", "a2a", "tool", "互操作", "工具")),
}
_OFFICIAL = ("openai.com", "anthropic.com", "cloud.google.com", "docs.langchain.com", "modelcontextprotocol.io")
_WORD = re.compile(r"[a-z0-9][a-z0-9-]{2,}", re.I)
_STOP = set("agent agents llm model models the and for with using use how does build best latest".split())
_ARXIV = "https://export.arxiv.org/api/query"
_ATOM = "{http://www.w3.org/2005/Atom}"
_LOCK = asyncio.Lock()
_LAST_ARXIV = float("-inf")


@dataclass(slots=True)
class SearchResult:
    items: list[EvidenceItem]
    detail: str


async def research_agent(
    gateway: ModelGateway, request: ChatRequest, question: str, skills: Skills,
) -> ChatResponse:
    started = perf_counter()
    trace: list[TraceStep] = []
    zh = request.language.lower().startswith("zh")
    topics = _topics(question)
    queries = await plan_queries(gateway, request, question, "agent_research", trace, skills)
    anchor = _TOPICS[topics[0]][0] if topics else "AI agent"
    if queries:
        primary = queries[0]
    elif topics and _terms(question):
        primary = f"{anchor} {' '.join(sorted(_terms(question))[:4])}"
    else:
        primary = anchor if topics else question[:160]
    secondary = queries[1] if len(queries) > 1 else (
        _TOPICS[topics[1]][0] if len(topics) > 1 else anchor
    )
    trace.append(TraceStep(
        name="agent research planning", status="ok",
        detail="Planned distinct scholarly and first-party searches.",
        metadata={"topics": topics, "primary_query": primary, "coverage_query": secondary},
    ))

    catalog = _curated_candidates(request, question, topics)
    web = WebSearchClient()

    async def collect(branch: str, query: str) -> list[EvidenceItem]:
        category = "literature" if branch == "scholarly" else "web"
        if not tool_allowed(category):
            trace.append(TraceStep(name=f"research {branch}", status="skipped", detail="Disabled by policy."))
            return []
        at = perf_counter()
        raw = await (_search_arxiv(query) if branch == "scholarly" else _search_official(web, query))
        accepted = []
        for item in raw.items:
            if not _year_allowed(request, item.year):
                continue
            score = _relevance(question, topics, item.title, item.snippet)
            if score < 0.32:
                continue
            accepted.append(item.model_copy(update={"retrieval_score": score, "rerank_score": score}))
        trace.append(TraceStep(
            name=f"research {branch}", status="ok" if accepted else "warning",
            elapsed_ms=int((perf_counter() - at) * 1000), detail=raw.detail,
            metadata={"query": query, "returned": len(raw.items), "accepted": len(accepted)},
        ))
        return accepted

    branches = ("scholarly", "industry")
    first = await asyncio.gather(*(collect(branch, primary) for branch in branches))
    retry = [
        branch for branch, items in zip(branches, first, strict=True)
        if len({_canonical(item.url or "") for item in items}) < 2
            and (branch == "industry" or secondary.casefold() != primary.casefold())
        and tool_allowed("literature" if branch == "scholarly" else "web")
    ]
    if retry:
        trace.append(TraceStep(name="research coverage retry", status="ok", detail=", ".join(retry)))
        async def follow_up(branch: str) -> list[EvidenceItem]:
            if branch == "scholarly":
                return await collect(branch, secondary)
            at = perf_counter()
            known = sorted(
                (item for item in catalog if item.source_type == "web"),
                key=lambda item: -item.rerank_score,
            )[:3]
            direct = [item for item in await asyncio.gather(*(
                _read_official(item, question, topics) for item in known
            )) if item is not None]
            trace.append(TraceStep(
                name="research first-party extraction", status="ok" if direct else "warning",
                detail=f"Extracted relevant passages from {len(direct)} of {len(known)} known primary pages.",
                elapsed_ms=int((perf_counter() - at) * 1000),
            ))
            if len(direct) < 2 and secondary.casefold() != primary.casefold():
                direct.extend(await collect("industry", secondary))
            return direct

        second = await asyncio.gather(*(follow_up(branch) for branch in retry))
    else:
        second = []
    live = [item for items in [*first, *second] for item in items]
    evidence = _balanced(catalog, live, source_limit(8))
    evidence = [
        item if item.review_note else item.model_copy(update={
            "review_note": _source_note(item, question, topics, zh),
        })
        for item in evidence
    ]
    counts = Counter(item.provenance for item in evidence)
    paper_count = sum(item.source_type == "paper" for item in evidence)
    industry_count = len(evidence) - paper_count
    score = 0.24 if not evidence else 0.49
    industry_live = counts["official_search"] + counts["official_page"]
    if paper_count and industry_count:
        score = 0.76 if counts["arxiv_api"] and industry_live else 0.67
    confidence = ("insufficient" if not evidence else "weak" if score < 0.55
                  else "moderate" if score < 0.70 else "strong")
    trace.append(TraceStep(
        name="research evidence coverage", status="ok" if paper_count and industry_count else "warning",
        detail=f"{paper_count} scholarly and {industry_count} first-party industry sources selected.",
        metadata={"live_accepted": len(live), "selected_by_provenance": dict(counts),
                  "method": "topic relevance, source separation and canonical deduplication"},
    ))
    limitations = [
        "覆盖分只衡量证据类型与在线检索覆盖，不是论文结论的置信概率。厂商报告、预印本和产品文档不等于独立复现。"
        if zh else "Coverage is not a probability of correctness. Preprints, vendor reports and documentation"
        " do not establish independent replication.",
    ]
    if not counts["arxiv_api"] and not industry_live:
        limitations.append(
            "未选入在线检索结果；下列来源为已整理的笔记，不应视作最新进展。"
            if zh else "No live result was selected. Curated notes are not a current literature survey."
        )
    if not paper_count or not industry_count:
        limitations.append(
            "可用来源未同时覆盖论文与工业实践，无法做两类证据的对照。"
            if zh else "Scholarly and engineering evidence were not both available for comparison."
        )
    answer, model = await generate_answer(
        gateway, request, question, evidence, confidence, limitations, "agent_research", trace, skills,
    )
    if not answer:
        if zh:
            lead = ("这份简报列出可核验的研究发现和工程做法；本次没有生成经模型核验的综合结论。"
                    if evidence else "没有找到足够相关的一手论文或工程来源，暂不能给出可靠结论。")
        else:
            lead = ("These are source notes, not a model-verified synthesis."
                    if evidence else "No relevant primary sources were found for a reliable conclusion.")
        claims = [
            f"{item.review_note or item.title} [{index}]"
            for index, item in enumerate(evidence, 1)
        ]
        answer = format_answer([lead, *claims], confidence, limitations, request.language)
    return ChatResponse(
        answer=answer, confidence=confidence, confidence_score=score, route="agent_research",
        evidence=evidence, limitations=limitations, trace_id=new_trace_id("research"),
        route_decision=RouteDecision(
            query_type="agent_research", need_web_search=True, need_pubmed=False, need_fulltext=False,
            risk_level="low", language=request.language,
            rationale="Agent engineering uses scholarly and first-party engineering sources, not medical RAG.",
        ),
        trace=trace, latency_ms=int((perf_counter() - started) * 1000),
        model_version=model or "agent-research-source-notes-v1",
    )


def _topics(question: str) -> list[str]:
    text = question.casefold()
    hits = {key: sum(cue.casefold() in text for cue in cues) for key, (_, cues) in _TOPICS.items()}
    return sorted((key for key, count in hits.items() if count), key=lambda key: -hits[key])


def _terms(text: str) -> set[str]:
    return {match.casefold().strip("-") for match in _WORD.findall(text)} - _STOP


def _relevance(question: str, topics: list[str], title: str, snippet: str) -> float:
    overlap = _terms(question) & _terms(f"{title} {snippet}")
    found = set(topics) & set(_topics(f"{title} {snippet}"))
    title_match = _terms(question) & _terms(title)
    return min(0.94, (0.32 if found else 0) + 0.17 * len(overlap) + 0.12 * len(title_match))


def _year_allowed(request: ChatRequest, year: int | None) -> bool:
    return ((request.filters.year_from is None or year is not None and year >= request.filters.year_from)
            and (request.filters.year_to is None or year is not None and year <= request.filters.year_to))


def _curated_candidates(request: ChatRequest, question: str, topics: list[str]) -> list[EvidenceItem]:
    zh = request.language.lower().startswith("zh")
    result = []
    for note in NOTES:
        score = _relevance(question, topics, note.title, note.summary)
        matches = [topic for topic in topics if topic in note.topics]
        if not _year_allowed(request, note.year) or not matches and score < 0.32:
            continue
        weight = (0.18 if matches and matches[0] == topics[0] else 0.0) + 0.10 * len(matches)
        result.append(EvidenceItem(
            id=_id(note.url), title=note.title, url=note.url, year=note.year,
            snippet=note.summary, section="Curated source summary",
            source_type="paper" if note.kind in {"paper", "preprint"} else "web",
            research_kind=note.kind, provenance="curated_note", support_level="partial",
            review_note=note.summary_zh if zh else note.summary,
            proposed_check=note.check_zh if zh else note.check,
            retrieval_score=score, rerank_score=min(0.97, max(score, 0.31) + weight),
            source_quality_score=0.85,
        ))
    return result


def _balanced(catalog: list[EvidenceItem], live: list[EvidenceItem], limit: int) -> list[EvidenceItem]:
    merged = {_canonical(item.url or ""): item for item in catalog if is_citable(item)}
    for item in sorted(live, key=lambda it: (it.rerank_score, it.provenance == "official_page")):
        if not is_citable(item):
            continue
        key = _canonical(item.url or "")
        note = merged.get(key)
        if note:
            item = item.model_copy(update={
                "id": note.id, "year": item.year or note.year, "research_kind": note.research_kind,
                "proposed_check": note.proposed_check, "review_note": note.review_note,
                "rerank_score": max(item.rerank_score, note.rerank_score),
            })
        merged[key] = item
    values = sorted(merged.values(), key=lambda it: -it.rerank_score)
    def branch_order(items: list[EvidenceItem]) -> list[EvidenceItem]:
        if limit < 4:
            return items
        prepared = next((item for item in items if item.proposed_check), None)
        discovered = next((item for item in items if item.provenance != "curated_note" and item != prepared), None)
        priority = [item for item in (discovered, prepared) if item]
        return [*priority, *(item for item in items if item not in priority)]

    papers = branch_order([item for item in values if item.source_type == "paper"])
    industry = branch_order([item for item in values if item.source_type != "paper"])
    selected = []
    while len(selected) < limit and (papers or industry):
        for branch in (papers, industry):
            if branch and len(selected) < limit:
                selected.append(branch.pop(0))
    return selected


def _source_note(item: EvidenceItem, question: str, topics: list[str], zh: bool) -> str:
    sentences = re.split(r"(?<=[.!?。])\s+", item.snippet)
    chosen = max(
        (sentence.strip() for sentence in sentences if sentence.strip()),
        key=lambda sentence: _relevance(question, topics, "", sentence),
        default="",
    )
    words = chosen.split()
    excerpt = " ".join(words[:24]) + ("…" if len(words) > 24 else "")
    return f"{item.title}（原文摘录）：{excerpt}" if zh else f"{item.title} (source excerpt): {excerpt}"


def _canonical(url: str) -> str:
    try:
        value = urlsplit(url)
    except ValueError:
        return ""
    host = (value.hostname or "").removeprefix("www.")
    path = value.path.rstrip("/")
    if host in {"arxiv.org", "export.arxiv.org"}:
        host, path = "arxiv.org", re.sub(r"v\d+$", "", path)
    return urlunsplit(("https", host, path, "", ""))


def _id(url: str) -> str:
    return f"eng_{uuid5(NAMESPACE_URL, _canonical(url)).hex[:14]}"


async def _search_arxiv(query: str) -> SearchResult:
    global _LAST_ARXIV
    terms = [term for term in _WORD.findall(query.casefold()) if term not in _STOP][:7]
    if not terms:
        return SearchResult([], "arXiv skipped: no usable English search terms.")
    expression = "(cat:cs.AI OR cat:cs.CL OR cat:cs.SE OR cat:cs.IR OR cat:cs.MA) AND (all:agent OR all:agents)"
    expression += " AND (" + " OR ".join(f'all:"{term}"' for term in terms) + ")"
    try:
        async with _LOCK:
            await asyncio.sleep(max(0, 3.1 - (perf_counter() - _LAST_ARXIV)))
            _LAST_ARXIV = perf_counter()
            async with outbound_client("literature", timeout=6, follow_redirects=False) as client:
                response = await client.get(_ARXIV, params={
                    "search_query": expression, "max_results": 16,
                    "sortBy": "relevance", "sortOrder": "descending",
                })
                response.raise_for_status()
        items = _parse_arxiv(response.content)
    except (httpx.HTTPError, etree.XMLSyntaxError, ValueError) as exc:
        return SearchResult([], f"arXiv unavailable ({type(exc).__name__}).")
    return SearchResult(items, f"arXiv returned {len(items)} abstract records.")


def _parse_arxiv(content: bytes) -> list[EvidenceItem]:
    feed = etree.fromstring(content, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    items = []
    for entry in feed.findall(f"{_ATOM}entry")[:16]:
        value = entry.findtext(f"{_ATOM}id", "")
        match = re.fullmatch(r"https?://(?:export\.)?arxiv\.org/abs/(\d{4}\.\d{4,5})(?:v\d+)?", value)
        title = " ".join(entry.findtext(f"{_ATOM}title", "").split())[:300]
        snippet = " ".join(entry.findtext(f"{_ATOM}summary", "").split())[:1200]
        published = entry.findtext(f"{_ATOM}published", "")
        if not match or not title or not snippet:
            continue
        url = f"https://arxiv.org/abs/{match[1]}"
        year = int(published[:4]) if published[:4].isdigit() else None
        if year and year > datetime.now(UTC).year:
            continue
        items.append(EvidenceItem(
            id=_id(url), title=title, url=url, year=year, snippet=snippet, section="arXiv abstract",
            research_kind="preprint", provenance="arxiv_api", support_level="partial",
            retrieval_score=0, rerank_score=0, source_quality_score=0.78,
        ))
    return items


async def _search_official(web: WebSearchClient, query: str) -> SearchResult:
    scope = " OR ".join(f"site:{host}" for host in _OFFICIAL)
    items = []
    for found in await web.search_index(f"{query[:200]} ({scope})", max_results=15):
        original = found.url or ""
        if not original.startswith("https://"):
            continue
        url = _canonical(original)
        host = urlsplit(url).hostname or ""
        if (found.source_type == "demo" or not found.snippet.strip()
                or not any(host == domain or host.endswith(f".{domain}") for domain in _OFFICIAL)):
            continue
        official_note = next((note for note in NOTES if _canonical(note.url) == url), None)
        path = urlsplit(url).path
        if not official_note and not path.startswith(("/index/", "/research/", "/blog/", "/oss/", "/specification/")):
            continue
        items.append(found.model_copy(update={
            "id": _id(url), "url": url, "source_type": "web",
            "year": official_note.year if official_note else found.year,
            "research_kind": official_note.kind if official_note else "documentation",
            "provenance": "official_search", "section": "First-party search result",
            "snippet": " ".join(found.snippet.split()[:24]), "support_level": "partial",
            "source_quality_score": 0.84,
        }))
    return SearchResult(items, f"Web index returned {len(items)} first-party search results.")


async def _read_official(
    item: EvidenceItem, question: str, topics: list[str],
) -> EvidenceItem | None:
    # Only use URLs from the local catalog. Do not fetch arbitrary search hits or follow redirects.
    if not item.url or not any(item.url == note.url for note in NOTES):
        return None
    try:
        async with outbound_client("web", timeout=5, follow_redirects=False) as client:
            async with client.stream("GET", item.url) as response:
                response.raise_for_status()
                if "text/html" not in response.headers.get("content-type", ""):
                    return None
                body = bytearray()
                async for part in response.aiter_bytes(chunk_size=8192):
                    if len(body) + len(part) > 1024 * 1024:
                        break
                    body.extend(part)
    except httpx.HTTPError:
        return None
    soup = BeautifulSoup(bytes(body), "html.parser")
    root = soup.find("article") or soup.find("main")
    extractions = [p.get_text(" ", strip=True) for p in root.find_all("p", limit=120)] if root else []
    for attr in ({"name": "description"}, {"property": "og:description"}):
        meta = soup.find("meta", attrs=attr)
        if meta and meta.get("content"):
            extractions.append(str(meta["content"]))
    candidates = [" ".join(text.split()[:24]) for text in extractions if len(text.split()) >= 12]
    best = max(candidates, key=lambda text: _relevance(question, topics, "", text), default="")
    score = _relevance(question, topics, item.title, best)
    if not best or score < 0.32:
        return None
    return item.model_copy(update={
        "snippet": best, "section": "First-party page excerpt", "provenance": "official_page",
        "retrieval_score": score, "rerank_score": max(score, item.rerank_score),
    })
