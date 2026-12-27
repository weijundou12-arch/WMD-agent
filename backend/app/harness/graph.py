from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, StateSnapshot, interrupt

from app.harness.runtime import HarnessRuntime
from app.schemas.chat import TraceStep
from app.schemas.harness import (
    HarnessRun,
    HarnessRunRequest,
    WorkflowJob,
    WorkflowReview,
    WorkflowStatus,
    WorkflowSummary,
)
from app.services.store import new_trace_id

logger = logging.getLogger(__name__)


class WorkflowState(TypedDict, total=False):
    request: dict
    created_at: str
    run: dict
    status: WorkflowStatus
    error: str


def _config(job_id: str) -> RunnableConfig:
    return {"configurable": {"thread_id": job_id}, "recursion_limit": 12}


class ResearchWorkflows:
    def __init__(self, path: Path, runtime: HarnessRuntime) -> None:
        self.path = path
        self.runtime = runtime
        self._active: dict[str, asyncio.Task] = {}
        self._reviewing: set[str] = set()
        builder = StateGraph(WorkflowState)
        builder.add_node("prepare", lambda _: {"status": "running"})
        builder.add_node("research", self._research)
        builder.add_node("review", self._review)
        builder.add_node("publish", self._publish)
        builder.add_edge(START, "prepare")
        builder.add_edge("prepare", "research")
        builder.add_conditional_edges(
            "research", lambda state: "review" if state["status"] == "awaiting_review" else END,
            {"review": "review", END: END},
        )
        builder.add_conditional_edges(
            "review", lambda state: "publish" if state["status"] != "rejected" else END,
            {"publish": "publish", END: END},
        )
        builder.add_edge("publish", END)
        self._builder = builder

    @asynccontextmanager
    async def _open(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        serde = JsonPlusSerializer(allowed_msgpack_modules=[])
        async with AsyncSqliteSaver.from_conn_string(str(self.path)) as saver:
            saver.serde = serde
            await saver.conn.execute("PRAGMA busy_timeout = 5000")
            yield saver, self._builder.compile(checkpointer=saver)

    async def create(self, request: HarnessRunRequest) -> WorkflowJob:
        template = self.runtime.registry.get_task(request.task_id)
        if template is None:
            raise KeyError(request.task_id)
        for skill_id in request.selected_skill_ids:
            if self.runtime.registry.get_skill(skill_id) is None:
                raise KeyError(skill_id)
        job_id = new_trace_id("job")
        async with self._open() as (_, graph):
            await graph.ainvoke(
                {"request": request.model_dump(mode="json"), "created_at": datetime.now(UTC).isoformat()},
                _config(job_id), interrupt_before=["research"], durability="sync",
            )
            snapshot = await graph.aget_state(_config(job_id))
        self._schedule(job_id)
        return self._job(job_id, snapshot)

    async def get(self, job_id: str) -> WorkflowJob:
        async with self._open() as (_, graph):
            snapshot = await graph.aget_state(_config(job_id))
        return self._job(job_id, snapshot)

    async def list(self) -> list[WorkflowSummary]:
        async with self._open() as (saver, graph):
            job_ids = dict.fromkeys(
                [checkpoint.config["configurable"]["thread_id"]
                 async for checkpoint in saver.alist(None, filter={"source": "input"}, limit=20)]
            )
            summaries = []
            for job_id in job_ids:
                snapshot = await graph.aget_state(_config(job_id))
                summaries.append(WorkflowSummary.model_validate(self._summary(job_id, snapshot)))
        return summaries

    async def continue_job(self, job_id: str) -> WorkflowJob:
        async with self._open() as (_, graph):
            snapshot = await graph.aget_state(_config(job_id))
        job = self._job(job_id, snapshot)
        if job.status == "running":
            return job
        if job.status != "paused":
            raise ValueError("This workflow has no interrupted work to continue.")
        self._schedule(job_id)
        return job.model_copy(update={"status": "running"})

    async def review(self, job_id: str, decision: WorkflowReview) -> WorkflowJob:
        if job_id in self._reviewing:
            raise ValueError("This workflow is already processing a review.")
        self._reviewing.add(job_id)
        try:
            async with self._open() as (_, graph):
                snapshot = await graph.aget_state(_config(job_id))
                job = self._job(job_id, snapshot)
                expected = "published" if decision.decision == "approve" else "rejected"
                if job.status == expected:
                    return job
                if job.status != "awaiting_review":
                    raise ValueError("This workflow is not waiting for a review.")
                await graph.ainvoke(
                    Command(resume=decision.model_dump()), _config(job_id), durability="sync",
                )
                snapshot = await graph.aget_state(_config(job_id))
            return self._job(job_id, snapshot)
        finally:
            self._reviewing.discard(job_id)

    def _schedule(self, job_id: str) -> None:
        if job_id not in self._active:
            self._active[job_id] = asyncio.create_task(self._execute(job_id))

    async def _execute(self, job_id: str) -> None:
        try:
            async with self._open() as (_, graph):
                await graph.ainvoke(None, _config(job_id), durability="sync")
        except Exception:
            logger.exception("Workflow %s stopped before reaching its next checkpoint", job_id)
        finally:
            self._active.pop(job_id, None)

    async def shutdown(self) -> None:
        tasks = list(self._active.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _research(self, state: WorkflowState) -> WorkflowState:
        try:
            run = await self.runtime.run(HarnessRunRequest.model_validate(state["request"]), persist=False)
        except TimeoutError:
            return {"status": "failed", "error": "Research exceeded its runtime budget."}
        status: WorkflowStatus
        if run.status == "insufficient":
            status = "insufficient"
        elif run.wiki_page:
            status = "awaiting_review"
        else:
            status = "completed"
        return {"run": run.model_dump(mode="json"), "status": status}

    @staticmethod
    def _review(state: WorkflowState) -> WorkflowState:
        run = HarnessRun.model_validate(state["run"])
        decision = interrupt(
            {"action": "publish_wiki", "trace_id": run.response.trace_id},
            response_schema=WorkflowReview,
        )
        approved = decision.decision == "approve"
        run.response.trace.append(TraceStep(
            name="human_review",
            status="ok" if approved else "skipped",
            detail="Approved Wiki publication." if approved else "Rejected Wiki publication.",
        ))
        return {"status": "running" if approved else "rejected", "run": run.model_dump(mode="json")}

    async def _publish(self, state: WorkflowState, config: RunnableConfig) -> WorkflowState:
        run = HarnessRun.model_validate(state["run"])
        if run.wiki_page is None:
            raise RuntimeError("Approved workflow does not contain a Wiki page")
        approved = run.wiki_page.model_copy(
            update={
                "status": "published",
                "updated_at": datetime.now(UTC),
                "source_workflow_id": config["configurable"]["thread_id"],
            },
        )
        run.wiki_page = await asyncio.to_thread(self.runtime.wiki_service.save, approved)
        run.status = "completed"
        run.response.trace.append(TraceStep(
            name="wiki_publication", status="ok", detail=f"Published Wiki version {run.wiki_page.version}.",
            metadata={"wiki_slug": run.wiki_page.slug, "wiki_version": run.wiki_page.version},
        ))
        return {"status": "published", "run": run.model_dump(mode="json")}

    def _summary(self, job_id: str, snapshot: StateSnapshot) -> dict:
        values = snapshot.values
        if "request" not in values:
            raise KeyError(job_id)
        status = values.get("status", "running")
        if snapshot.interrupts:
            status = "awaiting_review"
        elif snapshot.next:
            status = "running" if job_id in self._active or job_id in self._reviewing else "paused"
        return {
            "id": job_id, "title": values["request"]["question"][:160],
            "task_id": values["request"]["task_id"], "created_at": values["created_at"],
            "status": status,
        }

    def _job(self, job_id: str, snapshot: StateSnapshot) -> WorkflowJob:
        return WorkflowJob.model_validate({
            **self._summary(job_id, snapshot), "run": snapshot.values.get("run"),
            "error": snapshot.values.get("error"),
        })
