from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query

from app.core.config import get_settings
from app.harness.graph import ResearchWorkflows
from app.harness.registry import skill_registry
from app.harness.runtime import HarnessRuntime
from app.rag.evaluation import RetrievalReport, report_path
from app.rag.retrieval import paper_to_chunks
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    EvalRun,
    IngestRequest,
    IngestResponse,
    PubMedSearchRequest,
    WebSearchRequest,
)
from app.schemas.harness import (
    HarnessRun,
    HarnessRunRequest,
    WikiGenerateRequest,
    WikiPage,
    WikiVersion,
    WorkflowJob,
    WorkflowReview,
    WorkflowSummary,
)
from app.search.pubmed import LiteratureSearchClient
from app.search.web import WebSearchClient
from app.services.orchestrator import AgentOrchestrator
from app.services.store import new_trace_id, store
from app.wiki.archive import WikiArchive
from app.wiki.service import WikiService

router = APIRouter()
orchestrator = AgentOrchestrator()
state_path = get_settings().agent_state_db
wiki_service = WikiService(store, archive=WikiArchive(state_path))
harness_runtime = HarnessRuntime(orchestrator=orchestrator, repository=store, wiki_service=wiki_service)
workflows = ResearchWorkflows(state_path, harness_runtime)
literature_client = LiteratureSearchClient()
web_client = WebSearchClient()


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "wmd-agent-backend"}


@router.get("/runtime/models")
async def model_routes() -> dict:
    ranker = orchestrator.medical_pipeline.ranker
    settings = get_settings()
    return {
        **orchestrator.model.describe_routes(),
        "retrieval": {
            "embedding": {"model": settings.rag_embedding_model, "configured": ranker.embedding_configured},
            "reranking": {"model": settings.rag_cross_encoder_model, "configured": ranker.reranker_configured},
        },
    }


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    return store.add_run(await orchestrator.run(request))


@router.post("/search/web")
async def search_web(request: WebSearchRequest):
    return {
        "query": request.query,
        "results": await web_client.search(request.query, request.max_results),
    }


@router.post("/search/pubmed")
async def search_pubmed(request: PubMedSearchRequest):
    papers = await literature_client.search(request.query, request.max_results, request.filters)
    for paper in papers:
        store.add_paper(paper)
    return {"query": request.query, "results": papers}


@router.post("/rag/ask", response_model=ChatResponse)
async def rag_ask(request: ChatRequest) -> ChatResponse:
    return store.add_run(await orchestrator.run(request, mode_override="medical_rag"))


@router.post("/medical/ask", response_model=ChatResponse)
async def medical_ask(request: ChatRequest) -> ChatResponse:
    return store.add_run(await orchestrator.run(request, mode_override="medical_rag"))


@router.post("/web/ask", response_model=ChatResponse)
async def web_ask(request: ChatRequest) -> ChatResponse:
    return store.add_run(await orchestrator.run(request, mode_override="web_search"))


@router.post("/rag/ingest", response_model=IngestResponse)
async def rag_ingest(request: IngestRequest) -> IngestResponse:
    status = "updated" if store.get_paper(request.paper.id) else "stored"
    store.add_paper(request.paper)
    chunks = paper_to_chunks(request.paper, request.full_text)
    return IngestResponse(paper_id=request.paper.id, chunk_count=len(chunks), status=status)


@router.get("/skills")
async def list_skills():
    return {"results": skill_registry.list_skills()}


@router.get("/skills/{skill_id}")
async def get_skill(skill_id: str):
    skill = skill_registry.get_skill(skill_id, activate=True)
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    return skill


@router.get("/tasks")
async def list_tasks():
    return {"results": skill_registry.list_tasks()}


@router.post("/harness/run", response_model=HarnessRun)
async def run_harness(request: HarnessRunRequest) -> HarnessRun:
    try:
        return await harness_runtime.run(request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Research exceeded the workflow runtime limit") from exc


@router.get("/harness/runs")
async def list_harness_runs():
    return {"results": store.list_harness_runs()}


@router.get("/harness/runs/{run_id}", response_model=HarnessRun)
async def get_harness_run(run_id: str) -> HarnessRun:
    run = store.get_harness_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Harness run not found")
    return run


@router.post("/workflows", response_model=WorkflowJob, status_code=202)
async def start_workflow(request: HarnessRunRequest) -> WorkflowJob:
    try:
        return await workflows.create(request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Unknown task or skill") from exc


@router.get("/workflows", response_model=list[WorkflowSummary])
async def list_workflows() -> list[WorkflowSummary]:
    return await workflows.list()


@router.get("/workflows/{job_id}", response_model=WorkflowJob)
async def get_workflow(job_id: str) -> WorkflowJob:
    try:
        return await workflows.get(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Workflow not found") from exc


@router.post("/workflows/{job_id}/continue", response_model=WorkflowJob, status_code=202)
async def continue_workflow(job_id: str) -> WorkflowJob:
    try:
        return await workflows.continue_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Workflow not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/workflows/{job_id}/review", response_model=WorkflowJob)
async def review_workflow(job_id: str, review: WorkflowReview) -> WorkflowJob:
    try:
        return await workflows.review(job_id, review)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Workflow not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/wiki/pages")
def list_wiki_pages():
    return {"results": wiki_service.list()}


@router.post("/wiki/pages/generate", response_model=WikiPage)
async def generate_wiki_page(request: WikiGenerateRequest) -> WikiPage:
    try:
        run = await harness_runtime.run(request)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Research exceeded the workflow runtime limit") from exc
    if not run.wiki_page:
        raise HTTPException(status_code=422, detail="The selected task did not create a wiki page")
    return run.wiki_page


@router.get("/wiki/pages/{slug}", response_model=WikiPage)
def get_wiki_page(slug: str, version: int | None = Query(default=None, ge=1)) -> WikiPage:
    page = wiki_service.get(slug, version)
    if not page:
        raise HTTPException(status_code=404, detail="Wiki page not found")
    return page


@router.get("/wiki/pages/{slug}/versions", response_model=list[WikiVersion])
def list_wiki_versions(slug: str) -> list[WikiVersion]:
    versions = wiki_service.versions(slug)
    if not versions:
        raise HTTPException(status_code=404, detail="Wiki page not found")
    return versions


@router.post("/wiki/pages/{slug}/publish", response_model=WikiPage)
def publish_wiki_page(slug: str, version: int | None = Query(default=None, ge=1)) -> WikiPage:
    try:
        page = wiki_service.set_status(slug, "published", version)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not page:
        raise HTTPException(status_code=404, detail="Wiki page not found")
    return page


@router.get("/papers")
async def list_papers():
    return {"results": store.list_papers()}


@router.get("/papers/{paper_id}")
async def get_paper(paper_id: str):
    paper = store.get_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    return paper


@router.get("/evidence/{answer_id}")
async def get_evidence(answer_id: str):
    run = store.get_run(answer_id)
    if not run:
        raise HTTPException(status_code=404, detail="Answer trace not found")
    return {"answer_id": answer_id, "evidence": run.evidence}


@router.get("/traces/{run_id}")
async def get_trace(run_id: str):
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Trace not found")
    return {
        "trace_id": run.trace_id,
        "route_decision": run.route_decision,
        "trace": run.trace,
        "latency_ms": run.latency_ms,
        "confidence_score": run.confidence_score,
    }


@router.get("/eval/runs")
async def list_eval_runs():
    return {"results": store.list_eval_runs()}


@router.get("/eval/retrieval", response_model=RetrievalReport | None)
def get_retrieval_evaluation() -> RetrievalReport | None:
    try:
        data = report_path(get_settings()).read_bytes()
    except FileNotFoundError:
        return None
    return RetrievalReport.model_validate_json(data)


@router.post("/eval/run", response_model=EvalRun)
async def create_eval_run() -> EvalRun:
    runs = store.list_runs()
    if runs:
        mean_latency = sum(run.latency_ms for run in runs) / len(runs)
        citation_precision = sum(1 for run in runs if run.evidence) / len(runs)
        faithfulness = sum(run.confidence_score for run in runs) / len(runs)
        answer_relevancy = sum(1 for run in runs if run.confidence != "insufficient") / len(runs)
    else:
        mean_latency = 0.0
        citation_precision = 0.0
        faithfulness = 0.0
        answer_relevancy = 0.0
    eval_run = EvalRun(
        id=new_trace_id("eval"),
        created_at=datetime.now(UTC),
        total_runs=len(runs),
        faithfulness=round(faithfulness, 3),
        citation_precision=round(citation_precision, 3),
        answer_relevancy=round(answer_relevancy, 3),
        mean_latency_ms=round(mean_latency, 1),
        notes=[
            "MVP metric estimates are trace-derived placeholders.",
            "Wire RAGAS or DeepEval here for dataset-based evaluation.",
        ],
    )
    return store.add_eval_run(eval_run)
