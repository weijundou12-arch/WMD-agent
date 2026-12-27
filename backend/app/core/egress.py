from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Literal

import httpx

ToolCategory = Literal["literature", "web", "model", "ranking"]


class OutboundDenied(httpx.RequestError):
    """Raised before a request is dispatched by the workflow HTTP client."""


@dataclass(slots=True)
class OutboundLedger:
    allowed: frozenset[ToolCategory]
    request_limit: int
    retry_limit: int
    source_limit: int
    model_reserve: int = 0
    sent: Counter[str] = field(default_factory=Counter)
    denied: Counter[str] = field(default_factory=Counter)
    responses: Counter[str] = field(default_factory=Counter)
    retries: int = 0
    reserved_used: int = 0

    @property
    def request_count(self) -> int:
        return sum(self.sent.values())

    def authorize(
        self, request: httpx.Request, category: ToolCategory, *, retry: bool, final: bool,
    ) -> None:
        available = self.request_limit
        if not final:
            available -= max(0, self.model_reserve - self.reserved_used)
        if category not in self.allowed:
            reason = "tool_not_allowed"
        elif self.request_count >= available:
            reason = "request_limit" if available == self.request_limit else "model_reserve"
        elif retry and self.retries >= self.retry_limit:
            reason = "model_retry_limit"
        else:
            self.sent[category] += 1
            self.retries += int(retry)
            self.reserved_used += int(final)
            return
        self.denied[reason] += 1
        raise OutboundDenied(reason, request=request)


_ledger: ContextVar[OutboundLedger | None] = ContextVar("outbound_ledger", default=None)


@contextmanager
def outbound_scope(ledger: OutboundLedger) -> Iterator[OutboundLedger]:
    token = _ledger.set(ledger)
    try:
        yield ledger
    finally:
        _ledger.reset(token)


def source_limit(default: int) -> int:
    ledger = _ledger.get()
    return min(default, ledger.source_limit) if ledger else default


def tool_allowed(category: ToolCategory) -> bool:
    ledger = _ledger.get()
    return ledger is None or category in ledger.allowed


def outbound_client(
    category: ToolCategory, *, retry: bool = False, final: bool = False, **kwargs,
) -> httpx.AsyncClient:
    ledger = _ledger.get()
    if ledger is None:
        return httpx.AsyncClient(**kwargs)

    async def authorize(request: httpx.Request) -> None:
        # The check and reservation are one operation on the event loop, even across Hybrid branches.
        ledger.authorize(request, category, retry=retry, final=final)

    async def record(response: httpx.Response) -> None:
        ledger.responses[f"{category}:{response.status_code // 100}xx"] += 1

    return httpx.AsyncClient(event_hooks={"request": [authorize], "response": [record]}, **kwargs)
