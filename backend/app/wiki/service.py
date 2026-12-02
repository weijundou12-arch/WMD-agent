from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import UTC, datetime

from app.schemas.chat import ChatResponse
from app.schemas.harness import TaskTemplate, WikiPage, WikiSection
from app.services.store import InMemoryStore, new_trace_id, store


class WikiService:
    def __init__(self, repository: InMemoryStore | None = None) -> None:
        self.repository = repository or store

    def publish(
        self,
        *,
        question: str,
        response: ChatResponse,
        task: TaskTemplate,
        skill_ids: list[str],
    ) -> WikiPage:
        slug = _slugify(question)
        existing = self.repository.get_wiki_page(slug)
        now = datetime.now(UTC)
        evidence_ids = [item.id for item in response.evidence]
        summary = _summary_from_answer(response.answer)
        limitations = "\n".join(f"- {item}" for item in response.limitations)
        sections = [
            WikiSection(
                id="overview",
                heading="Overview",
                content=summary,
                citation_ids=evidence_ids[:3],
            ),
            WikiSection(
                id="evidence-synthesis",
                heading="Evidence synthesis",
                content=response.answer,
                citation_ids=evidence_ids,
            ),
            WikiSection(
                id="limitations",
                heading="Limitations",
                content=limitations or "No additional limitations were recorded.",
                citation_ids=[],
            ),
        ]
        page = WikiPage(
            id=existing.id if existing else new_trace_id("wiki"),
            slug=slug,
            title=_title_from_question(question),
            question=question,
            summary=summary,
            status="draft" if response.confidence == "insufficient" else "published",
            confidence=response.confidence,
            confidence_score=response.confidence_score,
            sections=sections,
            evidence=response.evidence,
            tags=_tags_from_response(response),
            task_id=task.id,
            skill_ids=skill_ids,
            source_trace_id=response.trace_id,
            version=(existing.version + 1) if existing else 1,
            created_at=existing.created_at if existing else now,
            updated_at=now,
        )
        return self.repository.add_wiki_page(page)

    def set_status(self, slug: str, status: str) -> WikiPage | None:
        page = self.repository.get_wiki_page(slug)
        if not page or status not in {"draft", "published"}:
            return None
        updated = page.model_copy(
            update={"status": status, "updated_at": datetime.now(UTC)}
        )
        return self.repository.add_wiki_page(updated)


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
