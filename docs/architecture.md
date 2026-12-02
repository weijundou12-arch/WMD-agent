# Architecture

```mermaid
flowchart TD
  U["User"] --> F["Next.js Web UI"]
  F --> B["FastAPI Backend"]
  B --> H["Agent Harness"]
  H --> T["Task Templates"]
  H --> S["Progressive Skills"]
  B --> R["Query Router"]
  H --> R
  R --> MR["Medical RAG Pipeline"]
  R --> WS["Web Search Agent"]
  R --> HY["Hybrid Mode"]
  MR --> PM["PubMed / Europe PMC Search"]
  MR --> RET["Hybrid Retrieval + Reranking"]
  WS --> API["Tavily / Brave / no-key fallback"]
  WS --> CR["Source Credibility Ranking"]
  RET --> G["Evidence Confidence Gate"]
  CR --> G
  G --> A["Cited Answer"]
  A --> W["Versioned Evidence Wiki"]
  B --> PG["PostgreSQL"]
  B --> Q["Qdrant"]
  B --> RD["Redis"]
  B --> MN["MinIO"]
```

The MVP keeps persistence in memory so the app can be started quickly. The SQLAlchemy models and Docker services are already included so PostgreSQL/Qdrant integration can be added without changing the API contract.

The Agent Harness sits above the existing evidence pipelines. It selects a reusable task template, progressively activates portable `SKILL.md` procedures, applies run budgets and guardrails, and can persist the result as a versioned Evidence Wiki draft. See [agent_harness.md](agent_harness.md).

## Backend Modules

- `api/routes.py`: public API endpoints
- `agents/router.py`: query type and risk routing
- `agents/web_search_agent.py`: search planning, web search, source ranking, synthesis
- `harness/registry.py`: task templates and Skill discovery/activation
- `harness/runtime.py`: plans, budgets, guardrails, review state, and artifacts
- `rag/pipeline.py`: literature search, retrieval, confidence gate, answer generation
- `rag/confidence.py`: evidence gate formula and answer labels
- `search/pubmed.py`: Europe PMC client with explicit demo fallback only when live literature access fails
- `search/web.py`: Tavily/Brave client with no-key fallback and explicit insufficient-evidence failure state
- `services/orchestrator.py`: shared execution surface for chat and harness runs
- `services/store.py`: MVP in-memory trace and evidence store
- `wiki/service.py`: stable slugs, Wiki versions, sections, and review state

## Frontend Modules

- `/chat`: main agent workspace
- `/web-search`: dedicated dynamic Web Search Agent
- `/medical-rag`: dedicated Medical RAG Agent
- `/workflows`: task templates, Skill activation, budgets, and guardrails
- `/wiki`: versioned research artifacts with evidence review
- `/literature`: PubMed / Europe PMC search
- `/evidence`: local evidence library
- `/evaluation`: trace-derived metrics dashboard
- `/settings`: deployment and runtime configuration
