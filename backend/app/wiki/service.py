from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import UTC, datetime

from app.schemas.chat import ChatResponse
from app.schemas.harness import TaskTemplate, WikiPage, WikiSection, WikiVersion
from app.services.store import InMemoryStore, new_trace_id, store
from app.wiki.archive import WikiArchive, validate_status_change


class WikiService:
    def __init__(
        self, repository: InMemoryStore | None = None, *, archive: WikiArchive | None = None,
    ) -> None:
        self.repository = repository or store
        self.archive = archive

    def build_page(
        self,
        *,
        question: str,
        response: ChatResponse,
        task: TaskTemplate,
        skill_ids: list[str],
        review_required: bool = False,
    ) -> WikiPage:
        slug = _slugify(f"agent-research {question}" if task.research_profile else question)
        now = datetime.now(UTC)
        summary = _summary_from_answer(response.answer)
        limitations = "\n".join(f"- {item}" for item in response.limitations)
        sections = [
            WikiSection(
                id="overview",
                heading="Overview",
                content=summary,
                citation_ids=_citation_ids(summary, response),
            ),
            WikiSection(
                id="evidence-synthesis",
                heading="Evidence synthesis",
                content=response.answer,
                citation_ids=_citation_ids(response.answer, response),
            ),
            WikiSection(
                id="limitations",
                heading="Limitations",
                content=limitations or "No additional limitations were recorded.",
                citation_ids=[],
            ),
        ]
        if task.research_profile == "agent_engineering":
            sections = _research_sections(response)
        return WikiPage(
            id=new_trace_id("wiki"),
            slug=slug,
            title=_title_from_question(question),
            question=question,
            summary=summary,
            status="draft" if review_required or response.confidence == "insufficient" else "published",
            confidence=response.confidence,
            confidence_score=response.confidence_score,
            sections=sections,
            evidence=response.evidence,
            tags=_tags_from_response(response),
            task_id=task.id,
            skill_ids=skill_ids,
            source_trace_id=response.trace_id,
            model_version=response.model_version,
            research_trace=response.trace if task.research_profile else [],
            created_at=now,
            updated_at=now,
        )

    def save(self, page: WikiPage) -> WikiPage:
        if self.archive:
            return self.archive.save(page)
        existing = self.get(page.slug)
        if existing:
            page = page.model_copy(update={
                "id": existing.id, "version": existing.version + 1, "created_at": existing.created_at,
            })
        return self.repository.add_wiki_page(page)

    def get(self, slug: str, version: int | None = None) -> WikiPage | None:
        if self.archive:
            return self.archive.get(slug, version)
        page = self.repository.get_wiki_page(slug)
        return page if version is None or page and page.version == version else None

    def versions(self, slug: str) -> list[WikiVersion]:
        if self.archive:
            return self.archive.versions(slug)
        page = self.get(slug)
        return [WikiVersion.model_validate(page, from_attributes=True)] if page else []

    def list(self) -> list[WikiPage]:
        return self.archive.list() if self.archive else self.repository.list_wiki_pages()

    def set_status(self, slug: str, status: str, version: int | None = None) -> WikiPage | None:
        if status not in {"draft", "published"}:
            return None
        if self.archive:
            return self.archive.set_status(slug, status, version)
        page = self.get(slug)
        if not page:
            return None
        validate_status_change(page, status, version)
        updated = page.model_copy(
            update={"status": status, "updated_at": datetime.now(UTC)}
        )
        return self.repository.add_wiki_page(updated)


def _research_sections(response: ChatResponse) -> list[WikiSection]:
    zh = response.route_decision.language.lower().startswith("zh")
    sections = []
    if response.model_version != "agent-research-source-notes-v1":
        sections.append(WikiSection(
            id="synthesis", heading="经核验的综合结论" if zh else "Verified synthesis",
            content=response.answer, citation_ids=_citation_ids(response.answer, response),
        ))
    for key, heading, predicate in [
        ("papers", "论文与预印本" if zh else "Papers and preprints", lambda item: item.source_type == "paper"),
        ("industry", "工业实践与官方文档" if zh else "Industry cases and documentation",
         lambda item: item.source_type != "paper"),
        ("adoption", "WMD-Agent 待验证实验" if zh else "Proposed WMD-Agent experiments",
         lambda item: bool(item.proposed_check)),
    ]:
        matches = [(index, item) for index, item in enumerate(response.evidence, 1) if predicate(item)]
        if key == "adoption":
            notes = [f"- {item.proposed_check} [{index}]" for index, item in matches]
        else:
            notes = [f"- {item.review_note or item.title} [{index}]" for index, item in matches]
        sections.append(WikiSection(
            id=key, heading=heading, content="\n".join(notes) or (
                "本轮没有选出符合条件的条目。" if zh else "No qualifying entry was selected."
            ),
            citation_ids=[item.id for _, item in matches],
        ))
    return [*sections, WikiSection(
        id="limitations", heading="证据边界" if zh else "Evidence limits",
        content="\n".join(f"- {item}" for item in response.limitations),
    )]


def _slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    readable = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")[:52]
    digest = hashlib.sha1(value.strip().encode("utf-8")).hexdigest()[:8]
    return f"{readable}-{digest}" if readable else f"topic-{digest}"


def _title_from_question(question: str) -> str:
    title = re.sub(r"\s+", " ", question).strip().rstrip("?？。!")
    return title[:96] if len(title) > 96 else title


def _summary_from_answer(answer: str) -> str:
    paragraphs = [line.strip() for line in answer.splitlines() if line.strip()]
    summary = paragraphs[0] if paragraphs else "No synthesis was generated."
    prefixes = ("Direct Answer：", "Direct Answer:", "Answer：", "Answer:")
    for prefix in prefixes:
        if summary.startswith(prefix):
            summary = summary.removeprefix(prefix).strip()
            break
    return summary[:500]


def _tags_from_response(response: ChatResponse) -> list[str]:
    tags = [response.route, response.confidence]
    for evidence in response.evidence:
        tags.append(evidence.source_type)
        if evidence.study_type:
            tags.append(evidence.study_type.lower())
    return list(dict.fromkeys(tags))[:12]


def _citation_ids(text: str, response: ChatResponse) -> list[str]:
    indices = [int(value) for value in re.findall(r"\[([1-9][0-9]?)\]", text)]
    return list(dict.fromkeys(
        response.evidence[index - 1].id for index in indices if index <= len(response.evidence)
    ))
