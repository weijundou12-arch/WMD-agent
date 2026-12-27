import json

import httpx

from app.core.config import Settings
from app.harness.registry import skill_registry
from app.rag.pipeline import MedicalRAGPipeline
from app.schemas.chat import ChatRequest, EvidenceItem, Paper
from app.services.grounding import SearchPlan, generate_answer, plan_queries
from app.services.model_gateway import ModelGateway


SNIPPET = "Adults in the intervention group had improved mobility after twelve weeks."


def _gateway(handler, **settings):
    return ModelGateway(
        Settings(openai_api_key="test-key", _env_file=None, **settings),
        transport=httpx.MockTransport(handler),
    )


def _reply(output, *, model="actual-model"):
    return httpx.Response(200, json={
        "status": "completed", "model": model, "usage": {"total_tokens": 123},
        "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(output)},
        ]}],
    })


async def test_grounded_answer_checks_quotes_and_semantic_support():
    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append(body)
        assert request.url.path == "/v1/responses"
        assert body["store"] is False
        assert body["text"]["format"]["strict"] is True
        if body["text"]["format"]["name"] == "Draft":
            return _reply({"claims": [
                {"text": "Adults had improved mobility.", "citations": [{"source": 2, "quote": SNIPPET}]},
                {"text": "Children had improved mobility.", "citations": [{"source": 2, "quote": SNIPPET}]},
                {"text": "Fake citation", "citations": [{"source": 2, "quote": "Invented trial results."}]},
                {"text": "Wrong source", "citations": [{"source": 1, "quote": SNIPPET}]},
            ]})
        claims = json.loads(body["input"][1]["content"])["claims"]
        assert set(claims) == {"1", "2"}
        return _reply({"supported_claims": [1, 3, 900]})

    evidence = [
        EvidenceItem(id="web", title="Web", url="https://example.org", source_type="web",
                     snippet=SNIPPET, retrieval_score=0.8, rerank_score=0.8),
        EvidenceItem(id="paper", title="Trial", pmid="42", snippet=SNIPPET,
                     retrieval_score=0.8, rerank_score=0.8),
    ]
    request = ChatRequest(question="Did mobility improve?", retrieval_level="advanced", language="en")
    trace = []
    answer, model = await generate_answer(
        _gateway(handler), request, request.question, evidence, "moderate", [],
        "medical", trace, skill_registry.activate(["grounded-synthesis", "citation-verification"]),
    )

    assert answer and "Adults had improved mobility. [2]" in answer
    assert "Children" not in answer and "Fake citation" not in answer and "Wrong source" not in answer
    assert model == "actual-model"
    assert seen[0]["model"] == "gpt-6.3-astra"
    assert seen[1]["model"] == "gpt-6-luna"
    assert "Grounded Synthesis" in seen[0]["input"][0]["content"]
    assert "Citation Verification" in seen[1]["input"][0]["content"]
    synthesis = next(step for step in trace if step.name == "model_advanced")
    assert synthesis.metadata["usage"]["total_tokens"] == 123
    assert trace[-1].metadata["accepted_claims"] == 1


async def test_advanced_falls_back_to_balanced_model():
    calls = []

    def handler(request):
        calls.append(json.loads(request.content)["model"])
        if len(calls) == 1:
            return httpx.Response(404)
        return _reply({"queries": ["retrieved phrase"]}, model="balanced-snapshot")

    trace = []
    result, model = await _gateway(handler).generate("advanced", SearchPlan, "Plan.", {}, trace, [])
    assert result and result.queries == ["retrieved phrase"]
    assert model == "balanced-snapshot"
    assert calls == ["gpt-6.3-astra", "gpt-6.2-sol"]
    assert [step.status for step in trace] == ["warning", "ok"]


async def test_compatible_provider_uses_existing_model_pin():
    def handler(request):
        body = json.loads(request.content)
        assert request.url.path == "/v1/chat/completions"
        assert body["model"] == "existing-deployment"
        assert body["response_format"]["type"] == "json_object"
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "stop", "message": {"content": '{"queries":["mobility trial","mobility trial"]}'},
        }]})

    gateway = _gateway(handler, llm_base_url="https://compatible.example/v1", llm_model="existing-deployment")
    request = ChatRequest(question="Did mobility improve?", retrieval_level="advanced")
    assert await plan_queries(gateway, request, request.question, "medical", [], []) == ["mobility trial"]


async def test_refused_model_does_not_retry_with_another_model():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={
            "status": "completed",
            "output": [{"type": "message", "content": [{"type": "refusal", "refusal": "test"}]}],
        })

    trace = []
    result, _ = await _gateway(handler).generate("advanced", SearchPlan, "Plan.", {}, trace, [])
    assert result is None
    assert len(calls) == 1
    assert trace[0].metadata["error"] == "refused"


async def test_medical_endpoint_generates_reviewed_claim_from_real_route(monkeypatch):
    from app.api.routes import orchestrator
    from app.main import app

    class LiteratureFixture:
        async def search(self, query, max_results, filters):
            return [
                Paper(id=f"paper-{index}", pmid=str(index), source="pubmed",
                      title=f"Exercise and mobility trial {index}", abstract=SNIPPET,
                      publication_year=2026, publication_type="Randomized Controlled Trial")
                for index in range(1, 4)
            ] + [
                Paper(id="unrelated", pmid="99", source="pubmed",
                      title="Molecular sequencing", abstract="A genomic analysis.")
            ]

    def handler(request):
        body = json.loads(request.content)
        if body["text"]["format"]["name"] == "Verification":
            return _reply({"supported_claims": [1]}, model="verified-by-luna")
        assert body["model"] == "gpt-6.2-sol"
        return _reply({"claims": [
            {"text": "Adults had improved mobility.", "citations": [{"source": 1, "quote": SNIPPET}]},
        ]}, model="sol-snapshot")

    pipeline = MedicalRAGPipeline(literature_client=LiteratureFixture())
    pipeline.model = _gateway(handler)
    monkeypatch.setattr(orchestrator, "medical_pipeline", pipeline)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test",
    ) as client:
        response = await client.post("/api/medical/ask", json={
            "question": "Did exercise improve mobility?", "language": "en",
        })
    assert response.status_code == 200
    body = response.json()
    assert "Adults had improved mobility. [1]" in body["answer"]
    assert body["model_version"] == "sol-snapshot"
    assert "99" not in {paper["pmid"] for paper in body["evidence"]}
    assert any(step["name"] == "claim_citation_check" for step in body["trace"])
