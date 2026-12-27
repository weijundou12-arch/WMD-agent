from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from time import perf_counter
from typing import TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel

from app.core.config import ModelProvider, ModelStage, Settings
from app.core.egress import OutboundDenied, outbound_client
from app.schemas.chat import TraceStep

Output = TypeVar("Output", bound=BaseModel)
STAGES: tuple[ModelStage, ...] = ("planning", "basic", "advanced", "verification")
TOKEN_LIMITS = {"planning": 900, "basic": 2200, "advanced": 4600, "verification": 1400}


class ModelRefusal(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ModelTarget:
    provider: ModelProvider
    model: str


class ModelGateway:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.transport = transport
        origin = urlsplit(settings.llm_base_url)
        self.official = origin.scheme == "https" and origin.hostname == "api.openai.com"
        self.responses = settings.llm_api == "responses" or (
            settings.llm_api == "auto" and self.official
        )

    def _primary_models(self, stage: ModelStage) -> list[str]:
        settings = self.settings
        if not self.official and not self.responses:
            return [settings.llm_model or "gpt-4o-mini"]
        if stage in {"planning", "verification"}:
            return [settings.llm_utility_model]
        if settings.llm_model:
            return [settings.llm_model]
        if stage == "advanced":
            return list(dict.fromkeys([settings.llm_advanced_model, settings.llm_fast_model]))
        return [settings.llm_fast_model]

    def _credential(self, provider: ModelProvider) -> str | None:
        settings = self.settings
        if provider == "anthropic":
            key = settings.anthropic_api_key
        elif provider == "gemini":
            key = settings.gemini_api_key
        else:
            key = settings.llm_compatible_api_key if not self.official else None
            if not key:
                return settings.openai_api_key
        return key.get_secret_value() if key else None

    def _targets(self, stage: ModelStage) -> list[ModelTarget]:
        routes = self.settings.llm_stage_routes.get(stage, ["primary"])
        targets = []
        for provider in dict.fromkeys(routes):
            if provider == "primary":
                models = self._primary_models(stage)
            elif provider == "anthropic":
                models = [self.settings.anthropic_model]
            else:
                models = [self.settings.gemini_model]
            targets.extend(ModelTarget(provider, model) for model in models)
        return targets

    def available(self, stage: ModelStage, *, medical: bool = False) -> bool:
        return not self.settings.demo_mode and any(
            self._credential(target.provider) and self._permitted(target.provider, medical)
            for target in self._targets(stage)
        )

    def _permitted(self, provider: ModelProvider, medical: bool) -> bool:
        return not medical or provider in self.settings.llm_medical_providers

    def describe_routes(self) -> dict:
        return {
            "stages": [{
                "stage": stage,
                "targets": [{
                    "provider": target.provider,
                    "model": target.model,
                    "configured": bool(self._credential(target.provider)) and not self.settings.demo_mode,
                    "medical_allowed": self._permitted(target.provider, True),
                } for target in self._targets(stage)],
            } for stage in STAGES],
            "primary_protocol": "responses" if self.responses else "chat_completions",
        }

    async def generate(
        self,
        stage: ModelStage,
        schema: type[Output],
        instructions: str,
        data: dict,
        trace: list[TraceStep],
        skill_ids: list[str],
        *,
        medical: bool = False,
    ) -> tuple[Output | None, str | None]:
        targets = [target for target in self._targets(stage)
                   if self._credential(target.provider) and self._permitted(target.provider, medical)]
        if not targets or self.settings.demo_mode:
            trace.append(TraceStep(
                name=f"model_{stage}", status="skipped",
                detail="No configured provider is permitted for this model stage.",
                metadata={"medical_scope": medical},
            ))
            return None, None

        schema_format = {
            "name": schema.__name__, "strict": True, "schema": schema.model_json_schema(),
        }
        messages = [
            {"role": "system", "content": instructions},
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
        ]
        deadline = perf_counter() + self.settings.llm_timeout_seconds
        exhausted: set[ModelProvider] = set()
        for index, target in enumerate(targets):
            if target.provider in exhausted:
                continue
            started = perf_counter()
            remaining = deadline - started
            if remaining <= 0:
                break
            alternatives = sum(other.provider not in exhausted for other in targets[index + 1:])
            timeout = remaining / (1 + 0.5 * alternatives)
            metadata: dict = {
                "provider": target.provider, "requested_model": target.model, "skill_ids": skill_ids,
                "medical_scope": medical, "fallback": index > 0,
            }
            try:
                async with asyncio.timeout(timeout):
                    result = await self._request(
                        target, stage, schema_format, messages, timeout, retry=index > 0,
                    )
                actual_model = result.get("model") or target.model
                metadata.update(model=actual_model, usage=_usage(result))
                output = schema.model_validate_json(self._output_text(target.provider, result), strict=True)
            except httpx.HTTPStatusError as exc:
                error = f"http_{exc.response.status_code}"
                if exc.response.status_code in {401, 429}:
                    exhausted.add(target.provider)
            except (TimeoutError, httpx.TimeoutException):
                error = "timeout"
            except OutboundDenied:
                error = "blocked_by_workflow_policy"
            except httpx.RequestError:
                error = "network_error"
            except ModelRefusal:
                error = "refused"
            except (ValueError, KeyError, TypeError, AttributeError, IndexError):
                error = "invalid_or_incomplete_output"
            else:
                trace.append(TraceStep(
                    name=f"model_{stage}", status="ok", detail="Received structured model output.",
                    elapsed_ms=int((perf_counter() - started) * 1000), metadata=metadata,
                ))
                return output, actual_model

            trace.append(TraceStep(
                name=f"model_{stage}", status="warning", detail=f"Model attempt failed ({error}).",
                elapsed_ms=int((perf_counter() - started) * 1000),
                metadata={**metadata, "error": error},
            ))
            if error in {"http_400", "http_403", "http_422", "refused", "blocked_by_workflow_policy"}:
                break
        return None, None

    async def _request(
        self, target: ModelTarget, stage: ModelStage, schema_format: dict,
        messages: list[dict], timeout: float, *, retry: bool,
    ) -> dict:
        model = target.model
        key = self._credential(target.provider)
        token_limit = TOKEN_LIMITS[stage]
        schema = schema_format["schema"]
        if target.provider == "anthropic":
            url = "https://api.anthropic.com/v1/messages"
            headers = {"Authorization": f"Bearer {key}", "anthropic-version": "2026-10-21"}
            payload = {
                "model": model, "system": messages[0]["content"], "messages": messages[1:],
                "max_tokens": max(2200, token_limit),
                "output_config": {"format": {"type": "json_schema", "schema": schema}},
            }
            if model == "claude-opus-5-6":
                payload["output_config"]["effort"] = "medium" if stage == "advanced" else "low"
        elif target.provider == "gemini":
            url = "https://generativelanguage.googleapis.com/v1beta/interactions"
            headers = {"x-goog-api-key": key or "", "Api-Revision": "2026-05-20"}
            payload = {
                "model": model, "system_instruction": messages[0]["content"],
                "input": messages[1]["content"], "store": False,
                "response_format": {"type": "text", "mime_type": "application/json", "schema": schema},
                "generation_config": {"max_output_tokens": token_limit,
                                      "thinking_level": "medium" if stage == "advanced" else "low",
                                      "thinking_summaries": "none"},
            }
        elif self.responses:
            url = f"{self.settings.llm_base_url.rstrip('/')}/responses"
            headers = {"Authorization": f"Bearer {key}"}
            payload = {
                "model": model, "input": messages, "store": False,
                "text": {"format": {"type": "json_schema", **schema_format}},
                "max_output_tokens": token_limit,
            }
            if model.startswith(("gpt-5", "gpt-6")):
                payload["reasoning"] = {"effort": "medium" if stage == "advanced" else "low"}
        else:
            url = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
            headers = {"Authorization": f"Bearer {key}"}
            payload = {
                "model": model,
                "messages": [
                    {
                        **messages[0],
                        "content": messages[0]["content"] + "\nReturn JSON matching this schema: "
                        + json.dumps(schema),
                    },
                    messages[1],
                ],
                "response_format": {"type": "json_object"},
            }
            limit_key = "max_completion_tokens" if self.official else "max_tokens"
            payload[limit_key] = token_limit
        async with outbound_client(
            "model", headers=headers, transport=self.transport, timeout=timeout,
            retry=retry, final=stage in {"basic", "advanced", "verification"},
        ) as client:
            response = await client.post(url, json=payload)
            if response.status_code in {400, 403, 422} and _filtered_response(response):
                raise ModelRefusal
            response.raise_for_status()
            return response.json()

    def _output_text(self, provider: ModelProvider, result: dict) -> str:
        if provider == "anthropic":
            stop_reason = result.get("stop_reason")
            if stop_reason == "refusal":
                raise ModelRefusal
            if stop_reason != "end_turn":
                raise ValueError("Incomplete Claude response")
            return "".join(part["text"] for part in result["content"] if part.get("type") == "text")
        if provider == "gemini":
            if any(_policy_code(error.get("code")) for error in result.get("errors", [])):
                raise ModelRefusal
            if result.get("status") != "completed":
                raise ValueError("Incomplete Gemini response")
            return "".join(
                part["text"] for step in result["steps"] if step.get("type") == "model_output"
                for part in step["content"] if part.get("type") == "text"
            )
        if self.responses:
            if _policy_code((result.get("incomplete_details") or {}).get("reason")):
                raise ModelRefusal
            if result.get("status") != "completed":
                raise ValueError("Incomplete response")
            parts = [
                part for item in result["output"] if item.get("type") == "message"
                for part in item["content"]
            ]
            if any(part.get("type") == "refusal" for part in parts):
                raise ModelRefusal
            return "".join(part["text"] for part in parts if part.get("type") == "output_text")
        choice = result["choices"][0]
        if choice["message"].get("refusal") or choice.get("finish_reason") == "content_filter":
            raise ModelRefusal
        if choice.get("finish_reason") != "stop":
            raise ValueError("Incomplete response")
        return choice["message"]["content"]


def _usage(result: dict) -> dict[str, int]:
    usage = result.get("usage") or {}
    aliases = {"total_input_tokens": "input_tokens", "total_output_tokens": "output_tokens",
               "total_thought_tokens": "reasoning_tokens", "cache_read_input_tokens": "cached_input_tokens",
               "total_cached_tokens": "cached_input_tokens"}
    return {
        aliases.get(key, key): value
        for key, value in usage.items()
        if (key in aliases or key in {
            "input_tokens", "output_tokens", "prompt_tokens", "completion_tokens", "total_tokens",
        }) and type(value) is int and value >= 0
    }


def _policy_code(code: str | None) -> bool:
    normalized = (code or "").lower()
    return any(marker in normalized for marker in ("safety", "refusal", "content_filter", "prohibited"))


def _filtered_response(response: httpx.Response) -> bool:
    try:
        error = response.json().get("error") or {}
        return _policy_code(error.get("code") or error.get("type"))
    except (ValueError, AttributeError):
        return False
