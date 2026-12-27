from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from app.schemas.chat import ChatResponse, EvalRun, Paper
from app.schemas.harness import HarnessRun, WikiPage


class InMemoryStore:
    """Small development store used before wiring PostgreSQL persistence."""

    def __init__(self) -> None:
        self.papers: dict[str, Paper] = {}
        self.runs: dict[str, ChatResponse] = {}
        self.eval_runs: list[EvalRun] = []
        self.harness_runs: dict[str, HarnessRun] = {}
        self.wiki_pages: dict[str, WikiPage] = {}

    def add_paper(self, paper: Paper) -> Paper:
        self.papers[paper.id] = paper
        return paper

    def list_papers(self) -> list[Paper]:
        return sorted(self.papers.values(), key=lambda item: item.created_at, reverse=True)

    def get_paper(self, paper_id: str) -> Paper | None:
        return self.papers.get(paper_id)

    def add_run(self, response: ChatResponse) -> ChatResponse:
        self.runs[response.trace_id] = response
        for evidence in response.evidence:
            if evidence.source_type == "paper" and evidence.research_kind is None:
                self.papers.setdefault(
                    evidence.id,
                    Paper(
                        id=evidence.id,
                        pmid=evidence.pmid,
                        pmcid=evidence.pmcid,
                        doi=evidence.doi,
                        title=evidence.title,
                        abstract=evidence.snippet,
                        journal=evidence.journal,
                        publication_year=evidence.year,
                        publication_type=evidence.study_type,
                        source="answer_evidence",
                        url=evidence.url,
                    ),
                )
        return response

    def get_run(self, run_id: str) -> ChatResponse | None:
        return self.runs.get(run_id)

    def list_runs(self) -> list[ChatResponse]:
        return list(self.runs.values())

    def add_eval_run(self, run: EvalRun) -> EvalRun:
        self.eval_runs.insert(0, run)
        return run

    def list_eval_runs(self) -> list[EvalRun]:
        return self.eval_runs

    def add_harness_run(self, run: HarnessRun) -> HarnessRun:
        self.harness_runs[run.id] = run
        return run

    def get_harness_run(self, run_id: str) -> HarnessRun | None:
        return self.harness_runs.get(run_id)

    def list_harness_runs(self) -> list[HarnessRun]:
        return sorted(
            self.harness_runs.values(),
            key=lambda item: item.created_at,
            reverse=True,
        )

    def add_wiki_page(self, page: WikiPage) -> WikiPage:
        self.wiki_pages[page.slug] = page
        return page

    def get_wiki_page(self, slug: str) -> WikiPage | None:
        return self.wiki_pages.get(slug)

    def list_wiki_pages(self) -> list[WikiPage]:
        return sorted(
            self.wiki_pages.values(),
            key=lambda item: item.updated_at,
            reverse=True,
        )


store = InMemoryStore()


def new_trace_id(prefix: str = "run") -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


def now_utc() -> datetime:
    return datetime.now(UTC)
