from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import random
from collections import defaultdict
from datetime import UTC, datetime
from io import TextIOWrapper
from pathlib import Path
from statistics import mean, median
from tempfile import NamedTemporaryFile
from time import perf_counter
from typing import Literal
from zipfile import ZipFile

from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.rag.retrieval import retrieve_from_papers
from app.rag.semantic import EMBEDDING_LIMIT, LiteratureRanker
from app.schemas.chat import Paper, TraceStep

Profile = Literal["lexical", "hybrid", "cross_encoder"]


class RetrievalMetrics(BaseModel):
    profile: Profile
    recall: float
    mrr: float
    ndcg: float
    p50_ms: float
    p95_ms: float
    dense_cases: int
    reranked_cases: int
    embedding_model: str | None = None
    reranker_model: str | None = None


class RetrievalReport(BaseModel):
    dataset: str
    cases: int
    depth: int
    candidate_limit: int
    seed: int
    pool_recall: float
    profiles: list[RetrievalMetrics]
    skipped: list[Profile]
    evaluated_at: datetime


def report_path(settings: Settings) -> Path:
    return settings.agent_state_db.with_name("retrieval-eval.json")


def ranking_metrics(ranking: list[str], relevance: dict[str, int], k: int) -> tuple[float, float, float]:
    ranked = list(dict.fromkeys(ranking))[:k]
    grades = [relevance.get(paper_id, 0) for paper_id in ranked]
    total_relevant = sum(grade > 0 for grade in relevance.values())
    recall = sum(grade > 0 for grade in grades) / max(total_relevant, 1)
    mrr = next((1 / rank for rank, grade in enumerate(grades, 1) if grade > 0), 0.0)
    ideal = sorted(relevance.values(), reverse=True)[:k]
    ideal_dcg = _dcg(ideal)
    return recall, mrr, _dcg(grades) / ideal_dcg if ideal_dcg else 0.0


def _dcg(grades: list[int]) -> float:
    return sum((2 ** grade - 1) / math.log2(rank + 1) for rank, grade in enumerate(grades, 1))


def _read_beir(path: Path) -> tuple[dict[str, Paper], dict[str, str], dict[str, dict[str, int]]]:
    with ZipFile(path) as archive:
        prefix = next((
            name.removesuffix("corpus.jsonl") for name in archive.namelist()
            if name == "corpus.jsonl" or name.endswith("/corpus.jsonl")
        ), None)
        if prefix is None:
            raise ValueError("The BEIR archive is missing corpus.jsonl")
        with archive.open(prefix + "corpus.jsonl") as stream:
            corpus = {
                row["_id"]: Paper(
                    id=row["_id"], title=row["title"] or row["_id"], abstract=row["text"], source="benchmark",
                )
                for row in map(json.loads, stream)
            }
        with archive.open(prefix + "queries.jsonl") as stream:
            queries = {row["_id"]: row["text"] for row in map(json.loads, stream)}
        relevance: dict[str, dict[str, int]] = defaultdict(dict)
        with TextIOWrapper(archive.open(prefix + "qrels/test.tsv"), encoding="utf-8") as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                grade = int(row["score"])
                if 0 < grade <= 5 and row["query-id"] in queries and row["corpus-id"] in corpus:
                    relevance[row["query-id"]][row["corpus-id"]] = grade
    return corpus, queries, dict(relevance)


async def evaluate_beir(
    path: Path, settings: Settings, *, profiles: list[Profile], limit: int, k: int, seed: int,
) -> RetrievalReport:
    corpus, queries, relevance = _read_beir(path)
    if not relevance:
        raise ValueError("The BEIR test split contains no valid relevance judgments")
    sampled = random.Random(seed).sample(sorted(relevance), min(limit, len(relevance)))
    rankers: dict[Profile, LiteratureRanker] = {
        profile: LiteratureRanker(settings.model_copy(update={
            "cohere_api_key": settings.cohere_api_key if profile == "cross_encoder" else None,
        }))
        for profile in profiles
    }
    skipped = [
        profile for profile, ranker in rankers.items()
        if (profile == "hybrid" and not ranker.embedding_configured)
        or (profile == "cross_encoder" and not ranker.reranker_configured)
    ]
    for profile in skipped:
        del rankers[profile]

    metrics: dict[Profile, list[tuple[float, float, float]]] = {name: [] for name in rankers}
    latency: dict[Profile, list[float]] = {name: [] for name in rankers}
    dense: dict[Profile, int] = defaultdict(int)
    reranked: dict[Profile, int] = defaultdict(int)
    pool_recalls = []
    documents = list(corpus.values())

    for query_id in sampled:
        question = queries[query_id]
        gold = relevance[query_id]
        coarse = retrieve_from_papers(
            question, documents, top_k=EMBEDDING_LIMIT, candidate_pool_size=EMBEDDING_LIMIT * 4,
        )
        frozen = [corpus[item.id] for item in coarse]
        pool_recalls.append(len(gold.keys() & {paper.id for paper in frozen}) / len(gold))
        for profile, ranker in rankers.items():
            trace: list[TraceStep] = []
            started = perf_counter()
            evidence = await ranker.rank(
                question=question, lexical_query=question, papers=frozen,
                top_k=k, pool_size=80, advanced=profile != "lexical", trace=trace,
            )
            latency[profile].append((perf_counter() - started) * 1000)
            metrics[profile].append(ranking_metrics([item.id for item in evidence], gold, k))
            successes = {step.name for step in trace if step.status == "ok"}
            dense[profile] += int("dense_retrieval" in successes)
            reranked[profile] += int("cross_encoder_rerank" in successes)

    rows = []
    for profile, values in metrics.items():
        recalls, mrrs, ndcgs = zip(*values, strict=True)
        times = sorted(latency[profile])
        rows.append(RetrievalMetrics(
            profile=profile, recall=round(mean(recalls), 4), mrr=round(mean(mrrs), 4),
            ndcg=round(mean(ndcgs), 4), p50_ms=round(median(times), 1),
            p95_ms=round(times[math.ceil(0.95 * len(times)) - 1], 1),
            dense_cases=dense[profile], reranked_cases=reranked[profile],
            embedding_model=settings.rag_embedding_model if dense[profile] else None,
            reranker_model=settings.rag_cross_encoder_model if reranked[profile] else None,
        ))
    return RetrievalReport(
        dataset=path.stem, cases=len(sampled), depth=k, seed=seed, candidate_limit=EMBEDDING_LIMIT,
        pool_recall=round(mean(pool_recalls), 4), profiles=rows, skipped=skipped,
        evaluated_at=datetime.now(UTC),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare ranking strategies on a fixed BEIR test pool.")
    parser.add_argument("archive", type=Path, help="Local BEIR zip with corpus, queries and test qrels")
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--compare-models", action="store_true", help="Enable configured external model calls")
    parser.add_argument("--save", action="store_true", help="Save the result for the Evaluation dashboard")
    args = parser.parse_args()
    if args.limit < 1 or not 1 <= args.k <= 50:
        parser.error("--limit must be positive and --k must be between 1 and 50")
    settings = get_settings()
    profiles: list[Profile] = ["lexical", "hybrid", "cross_encoder"] if args.compare_models else ["lexical"]
    report = asyncio.run(evaluate_beir(
        args.archive, settings, profiles=profiles, limit=args.limit, k=args.k, seed=args.seed,
    ))
    serialized = report.model_dump_json(indent=2)
    if args.save:
        target = report_path(settings)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=target.parent, delete=False,
            ) as stream:
                temporary = Path(stream.name)
                stream.write(serialized)
            temporary.replace(target)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    print(serialized)


if __name__ == "__main__":
    main()
