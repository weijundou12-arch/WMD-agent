import json

import httpx
import pytest

from app.core.config import Settings
from app.rag.evaluation import ranking_metrics
from app.rag.semantic import LiteratureRanker, RankingSession, reciprocal_rank_fusion
from app.schemas.chat import Paper


QUESTION = "Treatment approaches for nearsightedness"
PAPERS = [
    Paper(id="lexical", title="Nearsightedness treatment and appointment scheduling",
          abstract="A report about clinic scheduling."),
    Paper(id="semantic", title="Myopia management",
          abstract="An analysis of optical correction techniques."),
    Paper(id="other", title="Sports injuries", abstract="A paper about shoulder mobility."),
]


async def _rank(ranker, trace, *, papers=PAPERS, session=None, advanced=True):
    return await ranker.rank(
        question=QUESTION, lexical_query=QUESTION, papers=papers, top_k=2,
        pool_size=8, advanced=advanced, trace=trace, session=session,
    )


async def test_dense_recall_reranking_and_query_local_cache():
    embedding_batches = []

    def handler(request):
        body = json.loads(request.content)
        if request.url.path == "/v1/embeddings":
            assert body["model"] == "text-embedding-3-large"
            assert body["dimensions"] == 1024
            embedding_batches.append(body["input"])
            return httpx.Response(200, json={"data": list(reversed([
                {"index": index, "embedding": [1.0, 0.0] if text == QUESTION
                 or text.startswith("Myopia") else [0.0, 1.0]}
                for index, text in enumerate(body["input"])
            ]))})
        assert request.url.path == "/v2/rerank"
        assert body["model"] == "rerank-v5.0-pro"
        return httpx.Response(200, json={"results": [
            {"index": index, "relevance_score": 0.99 if doc.startswith("Myopia") else 0.40}
            for index, doc in enumerate(body["documents"])
        ]})

    settings = Settings(openai_api_key="openai-test", cohere_api_key="cohere-test", _env_file=None)
    ranker = LiteratureRanker(settings, transport=httpx.MockTransport(handler))
    session = RankingSession()
    trace = []
    assert [item.id for item in await _rank(ranker, trace, advanced=False)] == ["lexical"]
    response = await _rank(ranker, trace, session=session)
    target = response[0]
    assert target.id == "semantic"
    assert target.model_relevance_score == 0.99
    assert target.rerank_score < 0.30 and target.support_level == "background"
    assert any(step.name == "reciprocal_rank_fusion" for step in trace)

    later = Paper(id="later", title="Binocular optical methods")
    await _rank(ranker, [], session=session, papers=[*PAPERS, later])
    assert len(embedding_batches) == 2
    assert embedding_batches[1][0].startswith("Binocular optical methods")
    assert len(embedding_batches[1]) == 1
    await _rank(ranker, [])
    assert embedding_batches[2] == [QUESTION]


async def test_broken_embedding_falls_back_without_repeating_calls_in_later_rounds():
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.0, 0.0]}]})

    ranker = LiteratureRanker(
        Settings(openai_api_key="test", _env_file=None), transport=httpx.MockTransport(handler),
    )
    trace = []
    session = RankingSession()
    for _ in range(2):
        assert [item.id for item in await _rank(ranker, trace, session=session)] == ["lexical"]
    assert len(requests) == 1
    assert trace[0].name == "dense_retrieval" and trace[0].status == "warning"


async def test_rerank_bad_indices_leaves_lexical_order():
    def handler(request):
        assert request.url.path == "/v2/rerank"
        return httpx.Response(200, json={"results": [{"index": -1, "relevance_score": 1}]})

    ranker = LiteratureRanker(
        Settings(cohere_api_key="test", _env_file=None), transport=httpx.MockTransport(handler),
    )
    other = Paper(id="lexical_two", title="A nearsightedness treatment overview")
    papers = [*PAPERS, other]
    trace = []
    baseline = await _rank(ranker, [], papers=papers, advanced=False)
    result = await _rank(ranker, trace, papers=papers)
    assert result == baseline
    assert trace[-1].name == "cross_encoder_rerank" and trace[-1].status == "warning"


def test_rrf_and_graded_relevance_metrics():
    assert reciprocal_rank_fusion([1, 2, 2], [3, 2]) == [2, 1, 3]
    recall, mrr, ndcg = ranking_metrics(["noise", "relevant", "relevant"], {"relevant": 2, "missed": 1}, 2)
    assert recall == 0.5
    assert mrr == 0.5
    assert ndcg == pytest.approx((3 / 1.584962500721156) / (3 + 1 / 1.584962500721156))
