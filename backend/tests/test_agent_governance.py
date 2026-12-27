import asyncio
import json

import httpx

from app.core.config import Settings
from app.core.egress import OutboundDenied, OutboundLedger, outbound_client, outbound_scope
from app.services.grounding import SearchPlan
from app.services.model_gateway import ModelGateway


async def test_native_provider_fallback_keeps_credentials_and_formats_separate():
    hosts = []

    def handle(request):
        body = json.loads(request.content)
        hosts.append(request.url.host)
        if request.url.host == "api.anthropic.com":
            assert request.headers["authorization"] == "Bearer claude-test"
            assert request.headers["anthropic-version"] == "2026-10-21"
            assert "x-goog-api-key" not in request.headers
            assert body["model"] == "claude-opus-5-6"
            assert body["output_config"]["format"]["type"] == "json_schema"
            return httpx.Response(429)
        assert request.url.path == "/v1beta/interactions"
        assert "authorization" not in request.headers
        assert request.headers["x-goog-api-key"] == "google-test"
        assert body["response_format"]["mime_type"] == "application/json"
        assert body["store"] is False
        return httpx.Response(200, json={
            "status": "completed", "model": "gemini-4-neon",
            "steps": [
                {"type": "thought", "content": [{"type": "text", "text": "unused"}]},
                {"type": "model_output", "content": [{"type": "text", "text": '{"queries":["mobility outcomes"]}'}]},
            ],
            "usage": {"total_input_tokens": 40, "total_output_tokens": 8},
        })

    trace = []
    gateway = ModelGateway(Settings(
        _env_file=None, anthropic_api_key="claude-test", gemini_api_key="google-test",
        llm_stage_routes={"planning": ["anthropic", "gemini"]},
    ), transport=httpx.MockTransport(handle))
    result, model = await gateway.generate("planning", SearchPlan, "Plan.", {}, trace, [])
    assert result and result.queries == ["mobility outcomes"]
    assert model == "gemini-4-neon"
    assert hosts == ["api.anthropic.com", "generativelanguage.googleapis.com"]
    assert trace[0].metadata["error"] == "http_429"
    assert trace[1].metadata["usage"] == {"input_tokens": 40, "output_tokens": 8}
    assert trace[1].metadata["fallback"] is True


async def test_medical_scope_skips_other_providers_and_native_refusal_stops_fallback():
    hosts = []

    def handle(request):
        hosts.append(request.url.host)
        if request.url.host == "api.anthropic.com":
            return httpx.Response(200, json={
                "stop_reason": "refusal", "content": [{"type": "text", "text": "refusal"}],
            })
        assert request.url.host == "api.openai.com"
        return httpx.Response(200, json={
            "status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": '{"queries":["public literature"]}'},
            ]}],
        })

    gateway = ModelGateway(Settings(
        _env_file=None, openai_api_key="primary-test", anthropic_api_key="claude-test",
        llm_stage_routes={"planning": ["anthropic", "primary"]},
    ), transport=httpx.MockTransport(handle))
    medical, _ = await gateway.generate("planning", SearchPlan, "Plan.", {}, [], [], medical=True)
    assert medical and medical.queries == ["public literature"]
    trace = []
    general, _ = await gateway.generate("planning", SearchPlan, "Plan.", {}, trace, [])
    assert general is None
    assert hosts == ["api.openai.com", "api.anthropic.com"]
    assert trace[0].metadata["error"] == "refused"


async def test_concurrent_requests_and_redirects_share_the_dispatch_limit():
    sent = []

    async def handle(request):
        sent.append(request.url.path)
        await asyncio.sleep(0)
        if request.url.path == "/redirect":
            return httpx.Response(302, headers={"Location": "/target"})
        return httpx.Response(200)

    ledger = OutboundLedger(
        allowed=frozenset({"literature"}), request_limit=2, retry_limit=0, source_limit=1,
    )
    with outbound_scope(ledger):
        async with outbound_client(
            "literature", transport=httpx.MockTransport(handle), follow_redirects=True,
        ) as client:
            results = await asyncio.gather(
                *(client.get("https://example.test/redirect") for _ in range(3)),
                return_exceptions=True,
            )
        async with outbound_client("web", transport=httpx.MockTransport(handle)) as blocked:
            try:
                await blocked.get("https://example.test/forbidden")
            except OutboundDenied:
                pass
            else:
                raise AssertionError("Blocked tool reached the transport")
    assert sent == ["/redirect", "/redirect"]
    assert all(isinstance(item, OutboundDenied) for item in results)
    assert ledger.request_count == 2
    assert ledger.denied == {"request_limit": 3, "tool_not_allowed": 1}
    assert ledger.responses == {"literature:3xx": 2}


async def test_model_retry_policy_blocks_alternate_provider_before_dispatch():
    hosts = []

    def handler(request):
        hosts.append(request.url.host)
        return httpx.Response(503)

    gateway = ModelGateway(Settings(
        _env_file=None, openai_api_key="primary-test", anthropic_api_key="claude-test",
        llm_stage_routes={"planning": ["primary", "anthropic"]},
    ), transport=httpx.MockTransport(handler))
    ledger = OutboundLedger(
        allowed=frozenset({"model"}), request_limit=5, retry_limit=0, source_limit=1,
    )
    with outbound_scope(ledger):
        trace = []
        await gateway.generate("planning", SearchPlan, "Plan.", {}, trace, [])
    assert hosts == ["api.openai.com"]
    assert ledger.denied["model_retry_limit"] == 1
    assert trace[-1].metadata["error"] == "blocked_by_workflow_policy"
