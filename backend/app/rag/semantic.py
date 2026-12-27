from __future__ import annotations

import asyncio
import math
from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from time import perf_counter
from urllib.parse import urlsplit

import httpx

from app.core.config import Settings
from app.core.egress import outbound_client
from app.rag.retrieval import lexical_order, score_paper_passages, select_paper_evidence
from app.schemas.chat import EvidenceItem, Paper, TraceStep

EMBEDDING_LIMIT = 128
DOCUMENT_CACHE_SIZE = 384
MIN_COSINE = 0.30


@dataclass(slots=True)
class RankingSession:
    query_vector: tuple[float, ...] | None = None
    embedding_failed: bool = False
    rerank_failed: bool = False


def _official_openai(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.hostname == "api.openai.com"


class LiteratureRanker:
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.transport = transport
        self.embedding_url = settings.rag_embedding_base_url or "https://api.openai.com/v1"
        self.embedding_key = settings.rag_embedding_api_key
        if _official_openai(self.embedding_url) and _official_openai(settings.llm_base_url):
            self.embedding_key = self.embedding_key or settings.openai_api_key
        self._documents: OrderedDict[str, tuple[float, ...]] = OrderedDict()

    @property
    def embedding_configured(self) -> bool:
        local = (
            self.settings.rag_embedding_base_url
            and urlsplit(self.embedding_url).hostname in {"localhost", "127.0.0.1", "::1"}
        )
        return (
            not self.settings.demo_mode and self.settings.rag_embedding_enabled
            and bool(self.embedding_key or local)
        )

    @property
    def reranker_configured(self) -> bool:
        return not self.settings.demo_mode and bool(self.settings.cohere_api_key)

    async def rank(
        self, *, question: str, lexical_query: str, papers: list[Paper],
        top_k: int, pool_size: int, advanced: bool, trace: list[TraceStep],
        session: RankingSession | None = None,
    ) -> list[EvidenceItem]:
        passages = score_paper_passages(lexical_query, papers)
        baseline = lexical_order(passages, pool_size)
        if not advanced or not passages:
            return select_paper_evidence(baseline, top_k)

        session = session or RankingSession()
        candidates = await self._hybrid_candidates(question, passages, baseline, pool_size, trace, session)
        shortlist = select_paper_evidence(candidates, max(top_k, 24))
        if not self.reranker_configured or session.rerank_failed or len(shortlist) < 2:
            trace.append(TraceStep(
                name="cross_encoder_rerank", status="skipped",
                detail="Reranker unavailable or fewer than two candidates.",
            ))
            return shortlist[:top_k]

        started = perf_counter()
        model = self.settings.rag_cross_encoder_model
        try:
            ranked = await self._rerank(question, shortlist)
        except (httpx.HTTPError, TimeoutError, ValueError, TypeError, KeyError) as exc:
            session.rerank_failed = True
            trace.append(_provider_failure("cross_encoder_rerank", model, started, exc))
            return shortlist[:top_k]
        trace.append(TraceStep(
            name="cross_encoder_rerank", status="ok", detail="Reranked unique papers for query relevance.",
            elapsed_ms=_elapsed(started), metadata={"model": model, "candidate_count": len(ranked)},
        ))
        return ranked[:top_k]

    async def _hybrid_candidates(
        self, question: str, passages: list[EvidenceItem], baseline: list[EvidenceItem],
        pool_size: int, trace: list[TraceStep], session: RankingSession,
    ) -> list[EvidenceItem]:
        if not self.embedding_configured or session.embedding_failed:
            trace.append(TraceStep(
                name="dense_retrieval", status="skipped", detail="Using lexical retrieval.",
            ))
            return baseline

        started = perf_counter()
        model = self.settings.rag_embedding_model
        # Budget the first passage of each paper before adding continuation passages.
        batch = sorted(passages, key=lambda item: item.section != "Abstract")[:EMBEDDING_LIMIT]
        texts = [_passage_text(item) for item in batch]
        try:
            vector, document_vectors, cache_hits = await self._vectors(question, texts, session)
            similarities = [
                sum(a * b for a, b in zip(vector, document, strict=True))
                for document in document_vectors
            ]
        except (httpx.HTTPError, TimeoutError, ValueError, TypeError, KeyError, OverflowError) as exc:
            session.embedding_failed = True
            trace.append(_provider_failure("dense_retrieval", model, started, exc))
            return baseline

        dense = sorted(
            ((item, score) for item, score in zip(batch, similarities, strict=True)
             if score >= MIN_COSINE),
            key=lambda matched: matched[1], reverse=True,
        )[:pool_size]
        trace.append(TraceStep(
            name="dense_retrieval", status="ok",
            detail=f"Embedded {len(batch)} passages and matched {len(dense)} by cosine similarity.",
            elapsed_ms=_elapsed(started),
            metadata={"model": model, "scored_passages": len(batch), "cache_hits": cache_hits,
                      "cosine_floor": MIN_COSINE},
        ))
        if not dense:
            return baseline
        lexical = sorted(baseline, key=lambda item: item.retrieval_score, reverse=True)
        by_id = {id(item): item for item in passages}
        fused = reciprocal_rank_fusion(
            [id(item) for item in lexical], [id(item) for item, _ in dense],
        )
        cosine = {id(item): score for item, score in dense}
        ordered = []
        for key in fused[:pool_size]:
            item = by_id[key]
            # RRF determines order. Its rank score never enters the clinical evidence gate.
            if key in cosine:
                item = item.model_copy(update={
                    "retrieval_score": round(max(item.retrieval_score, 0.55 * min(cosine[key], 1)), 3),
                })
            ordered.append(item)
        trace.append(TraceStep(
            name="reciprocal_rank_fusion", status="ok", detail="Merged lexical and semantic rankings.",
            metadata={"lexical_count": len(lexical), "dense_count": len(dense), "fused_count": len(ordered)},
        ))
        return ordered

    async def _vectors(
        self, question: str, documents: list[str], session: RankingSession,
    ) -> tuple[tuple[float, ...], list[tuple[float, ...]], int]:
        unique = list(dict.fromkeys(documents))
        cached: dict[str, tuple[float, ...]] = {}
        for doc in unique:
            if doc in self._documents:
                cached[doc] = self._documents[doc]
                self._documents.move_to_end(doc)
        missing = [doc for doc in unique if doc not in cached]
        query = session.query_vector
        prefix = [] if query is not None else [question[:1200]]
        inputs = [*prefix, *missing]
        if not inputs and query is not None:
            return query, [cached[doc] for doc in documents], len(unique)
        payload = {
            "model": self.settings.rag_embedding_model,
            "input": inputs,
            "encoding_format": "float",
        }
        if _official_openai(self.embedding_url) and self.settings.rag_embedding_model.startswith("text-embedding-3"):
            payload["dimensions"] = self.settings.rag_embedding_dimensions
        data = await self._post(f"{self.embedding_url.rstrip('/')}/embeddings", self.embedding_key, payload)

        rows = data["data"]
        indexed: dict[int, tuple[float, ...]] = {}
        for row in rows:
            position = row["index"]
            if type(position) is not int or position in indexed:
                raise ValueError("Invalid embedding indices")
            indexed[position] = _unit_vector(row["embedding"])
        if set(indexed) != set(range(len(inputs))):
            raise ValueError("Incomplete embedding batch")
        query = query if query is not None else indexed[0]
        if any(len(vector) != len(query) for vector in [*cached.values(), *indexed.values()]):
            self._documents.clear()
            raise ValueError("Inconsistent embedding dimensions")
        session.query_vector = query
        for index, doc in enumerate(missing, start=len(prefix)):
            cached[doc] = indexed[index]
            self._documents[doc] = indexed[index]
        while len(self._documents) > DOCUMENT_CACHE_SIZE:
            self._documents.popitem(last=False)
        return query, [cached[doc] for doc in documents], len(unique) - len(missing)

    async def _rerank(self, question: str, shortlist: list[EvidenceItem]) -> list[EvidenceItem]:
        data = await self._post(
            "https://api.cohere.com/v2/rerank", self.settings.cohere_api_key, {
                "model": self.settings.rag_cross_encoder_model,
                "query": question[:1200],
                "documents": [_passage_text(item) for item in shortlist],
                "top_n": len(shortlist),
            },
        )
        scores: dict[int, float] = {}
        for row in data["results"]:
            index = row["index"]
            score = row["relevance_score"]
            if type(index) is not int or index in scores or type(score) not in {float, int} or not 0 <= score <= 1:
                raise ValueError("Invalid reranker response")
            scores[index] = score
        if set(scores) != set(range(len(shortlist))):
            raise ValueError("Incomplete reranking batch")
        return [
            shortlist[index].model_copy(update={"model_relevance_score": round(scores[index], 4)})
            for index in sorted(scores, key=lambda index: (-scores[index], index))
        ]

    async def _post(self, url: str, key: str | None, payload: dict) -> dict:
        timeout = self.settings.rag_model_timeout_seconds
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        async with asyncio.timeout(timeout), outbound_client(
            "ranking", headers=headers, transport=self.transport, timeout=timeout,
        ) as client:
            response = await client.post(url, json=payload)
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError("Invalid retrieval model response")
            return data


def reciprocal_rank_fusion(*rankings: list[int]) -> list[int]:
    scores: dict[int, float] = defaultdict(float)
    for ranking in rankings:
        for rank, item in enumerate(dict.fromkeys(ranking), start=1):
            scores[item] += 1 / (60 + rank)
    return sorted(scores, key=scores.__getitem__, reverse=True)


def _passage_text(item: EvidenceItem) -> str:
    return f"{item.title[:380]}\n{item.snippet}"


def _unit_vector(values: list[float]) -> tuple[float, ...]:
    if not values or len(values) > 8192 or not all(
        type(value) in {int, float} and math.isfinite(value) for value in values
    ):
        raise ValueError("Invalid vector")
    norm = math.hypot(*values)
    if not norm or not math.isfinite(norm):
        raise ValueError("Invalid vector norm")
    return tuple(value / norm for value in values)


def _elapsed(started: float) -> int:
    return int((perf_counter() - started) * 1000)


def _provider_failure(stage: str, model: str, started: float, exc: Exception) -> TraceStep:
    error = f"http_{exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
    return TraceStep(
        name=stage, status="warning", detail="Retrieval model failed. Retained the available ranking.",
        elapsed_ms=_elapsed(started), metadata={"requested_model": model, "error": error},
    )
