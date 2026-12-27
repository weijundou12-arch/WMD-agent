# WMD-agent

> Web & Medical Discovery Agent: an evidence-first workspace for live web search, medical literature RAG, and agent engineering research.

[![Next.js](https://img.shields.io/badge/Next.js-15-111111?logo=nextdotjs)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-05998b?logo=fastapi)](https://fastapi.tiangolo.com/)
[![Python](https://img.shields.io/badge/Python-3.11+-3776ab?logo=python&logoColor=white)](https://www.python.org/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178c6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)

[快速开始](#快速开始) · [Agent 研究 Wiki](#agent-工程研究-wiki) · [评估](docs/evaluation.md) · [Docker 部署](#docker-compose)

| 工作区 | 证据来源 | 产物 |
| --- | --- | --- |
| **Web Search** `/web-search` | 在线搜索索引与可读网页 | 动态问答、引用与来源卡片 |
| **Medical RAG** `/medical-rag` | PubMed / Europe PMC 论文摘要与元数据 | 经过多轮重排和 Evidence Gate 的医学回答 |
| **Agent Engineering Research** `/wiki` | arXiv、官方工程文章与文档 | 可审阅的研究简报、待验证实验与 Wiki 版本 |

Web 与 Medical 可以通过 Hybrid 组合，但网页不会进入医学结论。Agent 工程研究使用独立流程，不写入医学索引。三者共用 **Agent Harness**：任务模板定义目标，`SKILL.md` 按需加载，Harness 记录工具预算、执行轨迹与人工审批。

核心原则只有一句：**先找证据，再判断证据是否足够，最后回答。**

## 项目亮点

- Web Search 与 Medical RAG 使用独立页面、独立接口和独立证据面板。
- Basic / Advanced 两种运行级别，可直观看到检索策略差异。
- 同一会话具备上下文能力，追问会结合最近对话转换成独立检索问题。
- 每次运行显示 Route、Agent Timeline、Evidence Gate、延迟和来源卡片。
- Medical RAG 严格过滤非 PubMed / Europe PMC 记录，不用网页百科或演示数据代替医学证据。
- Advanced Medical RAG 最多执行三轮 query rewrite 与召回；达到默认 `0.70` 门槛后直接生成答案。
- 回答与证据分栏：中间区域只呈现面向用户的最终回答，右侧集中展示 PMID、DOI、期刊、研究类型、snippet 和分数。
- 新开页面默认创建空白会话；历史会话保存在浏览器本地，可从 History 页面恢复。
- 支持 Google Custom Search、SerpAPI、Tavily、Brave Search、Exa，以及不稳定的无密钥 HTML fallback。
- Web、Medical 和 Hybrid 共用结构化模型网关。每条生成结论附带可回查的原文引句，医学和 Advanced 模式追加独立模型复核。
- 内置 6 个研究任务模板和 9 个可移植 Skill，按任务加载指令。
- Agent Harness 统一记录任务计划、激活技能、工具预算、引用检查、置信度门槛和 Wiki 产物。
- LLM Wiki 从真实研究 run 生成草稿，保留来源 trace、证据卡片、版本号和人工发布步骤。

## 系统架构

```mermaid
flowchart LR
    U["User"] --> UI["Next.js Agent Workspace"]
    UI --> API["FastAPI API"]
    API --> R["Query Router"]
    API --> TH["Agent Harness"]
    TH --> TS["Task Templates"]
    TH --> SK["Progressive Skills"]
    TH --> R
    TH --> AR["Agent Engineering Research"]
    AR --> AS["arXiv + First-party Engineering Sources"]
    AS --> AB["Cited Brief + Proposed Experiments"]

    R --> W["Web Search Agent"]
    R --> M["Medical RAG Agent"]
    R --> H["Hybrid / Safe Response"]

    W --> WP["Query Planning"]
    WP --> WS["Google / SerpAPI / Tavily / Brave / Exa"]
    WS --> WX["Page Extraction"]
    WX --> WR["Source Ranking + Cross-check"]
    WR --> WG["Evidence Gate"]
    WG --> WA["Grounded Answer"]

    M --> MQ["Clinical Query Rewrite"]
    MQ --> DB["PubMed + Europe PMC"]
    DB --> MR["Coarse Recall + Fine Rerank"]
    MR --> MG["Weighted Evidence Gate"]
    MG --> MA["Cited Medical Answer"]

    H --> W
    H --> M

    WA --> EV["Evidence / Trace / Evaluation"]
    MA --> EV
    EV --> UI
    TH --> GU["Budgets + Guardrails"]
    EV --> WK["Versioned Evidence Wiki"]
    AB --> WK
    WK --> UI

    API -. deployment services .-> PG["PostgreSQL"]
    API -. deployment services .-> QD["Qdrant"]
    API -. deployment services .-> RD["Redis"]
    API -. deployment services .-> S3["MinIO"]
```

> 普通问答运行记录仍使用内存存储，浏览器会话历史使用 `localStorage`。可恢复工作流、审批状态和 Wiki 修订使用 SQLite 持久化。PostgreSQL、Qdrant、Redis 和 MinIO 已包含在部署骨架中，尚未作为默认存储路径。

## 两条 Agent 流程

### Web Search Agent

```text
Question
  -> Conversation Context Resolution
  -> Search Query Planning
  -> Multi-provider Online Search
  -> Page Extraction (Advanced)
  -> Source Credibility Ranking
  -> Evidence Sentence Selection
  -> Cross-source Verification
  -> Evidence Sufficiency Check
  -> LLM Grounded Synthesis
  -> Cited Final Answer
```

Web Agent 不是固定问题模板。它接收任意通用问题，并在每次请求时重新在线检索。`SEARCH_PROVIDER=auto` 会按配置尝试：

```text
Google Custom Search -> SerpAPI Google -> Tavily -> Brave -> Exa
```

随后再尝试 DuckDuckGo / Bing HTML fallback。公共 HTML 搜索可能触发反爬限制，因此正式部署至少应配置一个搜索 API。要获得“搜索后再由大模型总结”的完整体验，还需配置 `OPENAI_API_KEY`；没有模型密钥时，系统会退回到确定性 evidence synthesizer，并明确显示实际使用的模型版本。

### Medical RAG Agent

```text
Medical Question
  -> Conversation Context Resolution
  -> Medical Concept Expansion
  -> PubMed / Europe PMC Search
  -> Authoritative Source Audit
  -> BM25 + Biomedical Terminology Matching
  -> Optional Dense Embeddings + Reciprocal Rank Fusion
  -> Optional Cross-Encoder Reranking
  -> Top-K Evidence Selection
  -> Weighted Evidence Gate
  -> Cited Final Answer or Conservative Refusal
```

Basic 与 Advanced 的区别：

| 能力 | Basic RAG | Advanced RAG |
| --- | --- | --- |
| Query | 单条医学概念 query | Multi-query rewrite，最多 3 轮 |
| 召回 | 单轮粗召回 | 扩展召回池并逐轮去重 |
| 排序 | BM25、术语匹配与规则重排 | BM25 和 dense 召回 + RRF 融合 + 可选模型重排 |
| 证据判断 | 单轮 Evidence Gate | 每轮 Gate，低于门槛继续召回 |
| 失败行为 | 保守回答或证据不足 | 三轮后仍不足则拒绝强结论 |
| 来源 | PubMed / Europe PMC | PubMed / Europe PMC |

Medical RAG 的医学结论只使用 PubMed / Europe PMC 文献。Hybrid 并发执行文献和网页检索。医学问题按论文证据打分和生成结论，网页证据单独保留在来源面板。

Advanced 用 `text-embedding-3-large` 计算语义向量，并用 RRF 融合词法和向量排名。配置 `COHERE_API_KEY` 后，`rerank-v5.0-pro` 对去重后的候选重排。证据卡单独显示模型相关性分数，引用审核与医学证据门控保留原有规则。每个模型阶段有独立时限。无凭据、超时或返回格式错误时，会保留可用的排序并在 trace 标记回退。

向量阶段可使用独立的 `RAG_EMBEDDING_BASE_URL` 和 `RAG_EMBEDDING_API_KEY`。启用外部检索模型时，该供应商会收到检索问题与论文片段。模型与融合方法见 [OpenAI Embeddings](https://developers.openai.com/api/docs/guides/embeddings)、[Cohere Rerank](https://docs.cohere.com/v2/docs/rerank) 和 [RRF](https://learn.microsoft.com/en-us/azure/search/hybrid-search-ranking)。

### 模型与引文校验

| 阶段 | OpenAI 默认模型 |
| --- | --- |
| Advanced 查询规划与引用复核 | `gpt-6-luna` |
| Basic 回答 | `gpt-6.2-sol` |
| Advanced 回答 | `gpt-6.3-astra`，API 不可用或响应不完整时可回退到 `gpt-6.2-sol` |

模型网关按规划、普通回答、深度回答和引文复核四阶段选择供应商。默认使用 OpenAI Responses，也支持原生 Claude Messages、Gemini Interactions 和兼容 JSON 模式的 Chat Completions。使用 OpenAI Responses 和 Gemini Interactions 时启用 `store: false`。每条路线的运营方决定允许的供应商和尝试顺序，模型没有选取网关权限。Medical RAG 和识别为医学的问题再应用一层供应商白名单。

模型输出在服务端统一通过 JSON Schema 合约及引文校验。引文复核接收有编号的共享证据，避免同一片段在多个结论中重复传输。网络失败或限流可以触发已明确列出的备用模型。模型拒绝或政策阻断会结束这一阶段。没有通过验证的答案时，系统提供可核验的证据摘录。

示例后端环境配置：

```dotenv
LLM_STAGE_ROUTES='{"planning":["gemini","primary"],"advanced":["anthropic","primary"],"verification":["primary"]}'
LLM_MEDICAL_PROVIDERS='["primary"]'
```

`primary` 代表现有 OpenAI 或兼容端点配置。示例中，Claude 和 Gemini 仅作为通用任务的候选。部署者可以在审查数据处理要求后为医学任务明确添加供应商。嵌入和重排仍由各自的开关与密钥选择。设置页显示阶段优先级、配置状态和医学路由权限。

协议见 [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)、[Claude Structured Outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) 和 [Gemini Interactions](https://aistudio.google.com/docs/interactions-overview)。

## Agent Harness、Skills 与 LLM Wiki

Harness 是 Web Search、Medical RAG 和 Agent Engineering Research 共用的执行层：

```text
Task Template
  -> Discover skill name + description
  -> Activate only selected SKILL.md instructions
  -> Build an explicit execution plan
  -> Run the task's isolated evidence pipeline
  -> Enforce request budgets and tool policy before dispatch
  -> Validate citations and evidence strength
  -> Persist trace and review state
  -> Create a versioned Wiki draft when requested
```

当前任务模板：

| Task | Route | Main deliverable |
| --- | --- | --- |
| Agent Engineering Research | arXiv + 一手工程来源 | 论文、工业案例、待验证实验与可追溯 Wiki |
| Deep Research Brief | Hybrid | 多来源研究简报与 Wiki 草稿 |
| Systematic Literature Map | Medical RAG | 研究类型、结局与证据缺口地图 |
| Clinical Evidence Brief | Medical RAG | 严格门控的临床证据摘要 |
| Live Claim Fact Check | Web Search | 当前事实核查与矛盾来源 |
| Evidence Wiki Builder | Hybrid | 可更新、可审阅的知识页面 |

`skills/*/SKILL.md` 遵循开放的 Agent Skills 目录约定：列表接口只返回名称和描述；任务真正激活 Skill 时才加载完整 instructions。这样既能控制上下文成本，也能让 Skill 独立版本化、审查和迁移。

### 可恢复工作流

`/workflows` 使用 LangGraph 的 SQLite 检查点。启动任务即返回任务 ID，页面轮询实际运行状态。刷新后可从 Recent runs 打开，进程中断后可从已保存的节点继续。如果中断发生在未完成的检索节点，该节点会重新执行。

成功生成的 Wiki 候选会暂停等待人工审核。批准后复用已保存的答案、证据和 trace 发布 Wiki 版本。重复批准不创建新版本。拒绝或证据不足的产物保留在运行记录中，不进入 Wiki。Wiki 页面可跳回相应的研究任务。

工作流使用实际 HTTP 调用额度，涵盖检索、相关性模型、LLM 和重定向。重试额度约束文本模型备用请求，来源上限在答案生成前生效。混合流程共享额度。可通过 `allowed_tools` 缩小任务可用工具类别。运行记录展示发送、拒绝及供应商返回的 token 用量。

`AGENT_STATE_DB` 配置 SQLite 路径。本地默认 `backend/data/agent-state.sqlite3`，Docker Compose 通过挂载卷保留该文件。当前运行器适合单后端进程。检查点包含研究问题、答案与证据，和应用本身使用相同的访问边界。

节点继续与人工审核的语义见 [LangGraph Persistence](https://docs.langchain.com/oss/python/langgraph/persistence) 和 [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)。

### Agent 工程研究 Wiki

在 [Wiki](http://localhost:3000/wiki) 选择 `Agent Engineering`，或在 [Workflows](http://localhost:3000/workflows) 选择 `Agent Engineering Research` 启动可恢复任务。论文与工业来源并行检索，单路覆盖不足时独立补搜；Wiki 分开呈现论文、工业来源、可转化为本地测试的建议和证据边界。预印本、同行评审论文、厂商案例和文档分别标记。在线结果不可用时，明确标记经整理的原始来源笔记。

对同一页面执行 `Research again` 会创建新草稿版本。使用 `Revision` 查看旧版本及其独立引用，发布需要人工确认。启用模型凭据后，沿用结构化合成与独立引文验证；无凭据时显示来源笔记和真实综合器版本。Wiki 沉淀研究知识，不会训练模型或自动执行论文中的工具。见 [研究方法与验证计划](docs/agent_research.md)。

本地可用以下主题复现试跑。GitHub 不包含本地 SQLite、抓取缓存或用户会话：

- Agent Harness 如何做可恢复执行、上下文管理与质量门控？
- Deep Research Agent 如何做多路检索、引用验证和质量评估？

## Evidence Gate

每条医学证据不是只看相似度，而是进行加权评分：

```text
Evidence Score =
  0.30 * Rerank Score
+ 0.20 * Retrieval Similarity
+ 0.20 * Source Quality
+ 0.15 * Evidence Directness
+ 0.10 * Recency
+ 0.05 * Study Type Quality
```

回答等级：

| 等级 | 条件 | 系统行为 |
| --- | --- | --- |
| Strong | `score >= 0.70` 且至少 3 条证据 | 生成正常的带引用回答 |
| Moderate | `score >= 0.55` 且至少 2 条证据 | 回答，同时明确限制 |
| Weak | `score >= 0.40` | Advanced 模式继续改写和召回 |
| Insufficient | `score < 0.40` | 不输出确定医学结论 |

`RAG_CONFIDENCE_THRESHOLD` 控制 Advanced Medical RAG 的直接返回门槛，默认值为 `0.70`。

## 页面

| 路径 | 用途 |
| --- | --- |
| `/` | 项目入口与核心能力概览 |
| `/web-search` | 独立的在线 Web QA 工作区 |
| `/medical-rag` | 独立的医学文献 RAG 工作区 |
| `/chat` | Auto / Web / Medical / Hybrid 路由工作区 |
| `/workflows` | Task Templates、持久运行历史、恢复执行及人工审核 |
| `/wiki` | 版本化 Evidence Wiki、人工审阅和证据侧栏 |
| `/literature` | PubMed / Europe PMC 文献搜索与导入 |
| `/evidence` | 已记录证据浏览 |
| `/evaluation` | Trace 派生的 MVP 指标面板 |
| `/history` | 本地会话历史、筛选、恢复与删除 |
| `/settings` | 运行配置说明 |

工作区采用三栏布局：

```text
+-------------------+----------------------------+----------------------+
| Route / Controls  | Final answer conversation  | Evidence Review      |
| Current step      | Previous turns             | Source cards         |
| Basic / Advanced  | Current grounded answer    | PMID / DOI / scores  |
+-------------------+----------------------------+----------------------+
```

## 技术栈

**Frontend**

- Next.js 15 + React 19 + TypeScript
- Tailwind CSS
- TanStack React Query
- Lucide icons

**Backend**

- FastAPI + Pydantic Settings
- HTTPX + BeautifulSoup + lxml
- PubMed NCBI E-utilities + Europe PMC REST API
- OpenAI-compatible chat completion endpoint
- Framework-independent task harness with OpenAI Agents SDK / LangGraph adapter boundaries
- Agent Skills-compatible `SKILL.md` packages
- pytest + Ruff

**Deployment services**

- PostgreSQL 16
- Qdrant
- Redis 7 + RQ worker
- MinIO
- Docker Compose

## 项目结构

```text
.
├── frontend/
│   ├── app/                       # App Router pages
│   ├── components/
│   │   ├── chat/                  # Agent workspace
│   │   ├── evidence/              # Evidence cards
│   │   ├── layout/                # Global application shell
│   │   └── ui/                    # Shared UI controls
│   ├── lib/
│   │   ├── api.ts                 # Backend client
│   │   ├── chat-history.ts        # Browser session persistence
│   │   └── types.ts               # API types
│   └── package.json
├── backend/
│   ├── app/
│   │   ├── agents/                # Router, context, web workflow
│   │   ├── api/                   # FastAPI routes
│   │   ├── core/                  # Runtime settings
│   │   ├── db/                    # Persistence models / session layer
│   │   ├── harness/               # Skill registry, tasks, budgets, guardrails
│   │   ├── rag/                   # Retrieval, rerank, confidence gate
│   │   ├── schemas/               # Request / response contracts
│   │   ├── search/                # Web and literature clients
│   │   ├── services/              # LLM, orchestration, synthesis, run store
│   │   ├── wiki/                  # Versioned evidence wiki builder
│   │   └── main.py
│   ├── tests/
│   ├── Dockerfile
│   └── pyproject.toml
├── skills/                         # Portable SKILL.md workflow packages
├── worker/                         # Background worker entry point
├── docs/                           # Architecture, RAG, evaluation, UI notes
├── docker-compose.yml
├── .env.example
└── README.md
```

## 快速开始

首次从 GitHub 运行：

```bash
git clone https://github.com/weijundou12-arch/WMD-agent.git
cd WMD-agent
```

### 1. 准备环境变量

```bash
cp .env.example .env
```

不配置密钥也能启动并试用 Agent 研究 Wiki。完整体验建议配置至少一个搜索供应商和一个模型供应商；无模型密钥时只展示可核验的来源笔记：

```env
# Grounded answer synthesis
OPENAI_API_KEY=your_key
LLM_BASE_URL=https://api.openai.com/v1
LLM_API=auto
LLM_FAST_MODEL=gpt-6.2-sol
LLM_ADVANCED_MODEL=gpt-6.3-astra
LLM_UTILITY_MODEL=gpt-6-luna

# Choose at least one search provider
TAVILY_API_KEY=your_key
# BRAVE_SEARCH_API_KEY=your_key
# EXA_API_KEY=your_key
# SERPAPI_API_KEY=your_key
# GOOGLE_SEARCH_API_KEY=your_key
# GOOGLE_SEARCH_CX=your_search_engine_id

# Recommended for NCBI usage identification / higher rate limits
NCBI_EMAIL=you@example.com
NCBI_API_KEY=
```

不要把 `.env` 提交到 Git。所有搜索和模型密钥只应存在后端环境中。

### 2. 启动后端

需要 Python 3.11 或更高版本。

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
```

检查：

```bash
curl http://localhost:8000/api/health
```

预期返回：

```json
{"status":"ok","service":"wmd-agent-backend"}
```

### 3. 启动前端

新开一个终端：

```bash
cd frontend
npm install
npm run dev
```

访问：

- Web UI: [http://localhost:3000](http://localhost:3000)
- Web Search Agent: [http://localhost:3000/web-search](http://localhost:3000/web-search)
- Medical RAG Agent: [http://localhost:3000/medical-rag](http://localhost:3000/medical-rag)
- Agent Research Wiki: [http://localhost:3000/wiki](http://localhost:3000/wiki)
- 可恢复研究任务: [http://localhost:3000/workflows](http://localhost:3000/workflows)
- API Docs: [http://localhost:8000/docs](http://localhost:8000/docs)

当前 MVP 的 Web / Medical 问答路径无需先启动 PostgreSQL 或 Qdrant；这些服务用于后续持久化和真实向量检索。

## Docker Compose

启动完整服务栈：

```bash
cp .env.example .env
docker compose up --build
```

后台启动：

```bash
docker compose up -d --build
docker compose ps
```

停止服务：

```bash
docker compose down
```

如需同时删除数据库、向量库和对象存储卷，请明确确认数据不再需要后再执行：

```bash
docker compose down -v
```

## 关键环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `OPENAI_API_KEY` | empty | 开启模型规划、问答与复核 |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible API 根地址 |
| `LLM_API` | `auto` | OpenAI 走 Responses，自定义地址走 Chat Completions，可显式指定 |
| `LLM_MODEL` | empty | 可选的兼容配置，固定答案模型。在自定义 Chat Completions 地址上用于全部阶段 |
| `LLM_FAST_MODEL` / `LLM_ADVANCED_MODEL` / `LLM_UTILITY_MODEL` | 见上方模型表 | 分阶段覆盖模型 |
| `LLM_TIMEOUT_SECONDS` | `60` | 单模型阶段的总时限（含可能的回退） |
| `LLM_STAGE_ROUTES` / `LLM_MEDICAL_PROVIDERS` | 主供应商 | 阶段供应商顺序及医学白名单 |
| `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL` | 空 / `claude-opus-5-6` | Claude Messages |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | 空 / `gemini-4-neon` | Gemini Interactions |
| `LLM_COMPATIBLE_API_KEY` | 空 | 自定义兼容端点专用凭据 |
| `LLM_EVIDENCE_MAX_CHARS` | `12000` | 证据原文字符预算，不含问题及元数据 |
| `RAG_EMBEDDING_MODEL` | `text-embedding-3-large` | Advanced 的 dense 召回模型 |
| `RAG_EMBEDDING_ENABLED` | `true` | 关闭时保留词法召回 |
| `RAG_CROSS_ENCODER_MODEL` | `rerank-v5.0-pro` | 可选的重排模型，由 `COHERE_API_KEY` 启用 |
| `RAG_MODEL_TIMEOUT_SECONDS` | `10` | 每个检索模型调用的时限 |
| `CORS_ORIGINS` | local frontend URLs | 允许访问后端的前端来源，逗号分隔 |
| `SEARCH_PROVIDER` | `auto` | `auto/google/serpapi/tavily/brave/exa/html` |
| `GOOGLE_SEARCH_API_KEY` | empty | Google Custom Search API key |
| `GOOGLE_SEARCH_CX` | empty | Programmable Search Engine ID |
| `SERPAPI_API_KEY` | empty | SerpAPI Google 搜索 |
| `TAVILY_API_KEY` | empty | Tavily 搜索 |
| `BRAVE_SEARCH_API_KEY` | empty | Brave Search API |
| `EXA_API_KEY` | empty | Exa 搜索与内容结果 |
| `NCBI_EMAIL` | empty | NCBI 请求身份信息 |
| `NCBI_API_KEY` | empty | NCBI API key |
| `RAG_DEFAULT_TOP_K` | `20` | 每轮文献候选规模基准 |
| `RAG_RERANK_TOP_K` | `8` | 最终保留证据数量 |
| `RAG_CONFIDENCE_THRESHOLD` | `0.70` | Advanced RAG 直接返回门槛 |
| `DEMO_MODE` | `false` | 显式演示模式；生产应保持关闭 |
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000` | 浏览器访问后端的公开地址 |

## API

主要接口：

| Method | Endpoint | Description |
| --- | --- | --- |
| `POST` | `/api/web/ask` | 强制执行 Web Search Agent |
| `POST` | `/api/medical/ask` | 强制执行 Medical RAG Agent |
| `POST` | `/api/chat` | Auto / Web / Medical / Hybrid 路由 |
| `POST` | `/api/search/web` | 原始 Web 搜索结果 |
| `POST` | `/api/search/pubmed` | PubMed / Europe PMC 文献搜索 |
| `POST` | `/api/rag/ask` | Medical RAG 兼容入口 |
| `POST` | `/api/rag/ingest` | 将论文及可选全文切分并登记 |
| `GET` | `/api/papers` | 已登记论文 |
| `GET` | `/api/papers/{paper_id}` | 单篇论文 metadata |
| `GET` | `/api/evidence/{answer_id}` | 某次回答的证据 |
| `GET` | `/api/traces/{run_id}` | Route 与 Agent trace |
| `GET` | `/api/skills` | Skill discovery metadata（渐进披露） |
| `GET` | `/api/skills/{skill_id}` | 激活并读取完整 Skill instructions |
| `GET` | `/api/tasks` | 可运行的研究任务模板 |
| `POST` | `/api/harness/run` | 运行 Task + Skills + budgets + guardrails |
| `GET` | `/api/harness/runs` | Harness 运行历史 |
| `POST` | `/api/workflows` | 创建持久运行，返回 202 和任务 ID |
| `GET` | `/api/workflows`、`/api/workflows/{job_id}` | 运行历史或运行详情 |
| `POST` | `/api/workflows/{job_id}/continue` | 从已保存节点继续运行 |
| `POST` | `/api/workflows/{job_id}/review` | 提交 `approve` 或 `reject` |
| `GET` | `/api/wiki/pages` | Wiki 页面列表 |
| `POST` | `/api/wiki/pages/generate` | 从证据研究生成 Wiki 草稿 |
| `GET` | `/api/wiki/pages/{slug}/versions` | Wiki 修订目录 |
| `GET` | `/api/wiki/pages/{slug}?version=2` | 读取指定版本及其证据 |
| `POST` | `/api/wiki/pages/{slug}/publish` | 人工确认后发布 Wiki 页面 |
| `GET` | `/api/eval/runs` | Evaluation runs |
| `GET` | `/api/eval/retrieval` | 已保存的检索基准报告 |
| `POST` | `/api/eval/run` | 创建一次 MVP evaluation 汇总 |
| `GET` | `/api/health` | 健康检查 |
| `GET` | `/api/runtime/models` | 无密钥的模型路由与检索配置状态 |

### Web Search 示例

```bash
curl -X POST http://localhost:8000/api/web/ask \
  -H 'Content-Type: application/json' \
  -d '{
    "question": "德国司美格鲁肽目前多少钱？",
    "mode": "web_search",
    "retrieval_level": "advanced",
    "evidence_strictness": "high",
    "language": "zh",
    "conversation_history": []
  }'
```

### Medical RAG 示例

```bash
curl -X POST http://localhost:8000/api/medical/ask \
  -H 'Content-Type: application/json' \
  -d '{
    "question": "GLP-1 药物和骨密度之间有什么研究证据？",
    "mode": "medical_rag",
    "retrieval_level": "advanced",
    "evidence_strictness": "high",
    "language": "zh",
    "filters": {
      "year_from": 2020,
      "study_type": ["clinical trial", "meta-analysis"],
      "open_access_only": false
    },
    "conversation_history": []
  }'
```

响应核心结构：

```json
{
  "answer": "...",
  "confidence": "moderate",
  "confidence_score": 0.64,
  "route": "medical_literature_rag",
  "evidence": [
    {
      "title": "...",
      "pmid": "...",
      "doi": "...",
      "journal": "...",
      "year": 2025,
      "study_type": "Review",
      "snippet": "...",
      "support_level": "direct",
      "retrieval_score": 0.78,
      "rerank_score": 0.86,
      "source_quality_score": 1.0
    }
  ],
  "limitations": ["..."],
  "trace_id": "run_xxx",
  "trace": ["..."],
  "latency_ms": 4200,
  "model_version": "gpt-6.2-sol"
}
```

### Agent Harness 示例

```bash
curl -X POST http://localhost:8000/api/harness/run \
  -H 'Content-Type: application/json' \
  -d '{
    "question": "2026 年 GLP-1 对骨骼健康的最新证据是什么？",
    "task_id": "deep-research-brief",
    "selected_skill_ids": [],
    "language": "zh",
    "filters": {"study_type": [], "open_access_only": false},
    "conversation_history": [],
    "policy": {
      "max_tool_calls": 18,
      "max_sources": 12,
      "max_retries": 3,
      "max_runtime_seconds": 180,
      "minimum_confidence": 0.70,
      "require_citations": true,
      "allow_web_fallback": true,
      "human_review_for_write": true
    },
    "publish_to_wiki": true
  }'
```

返回结构额外包含 `task`、`activated_skills`、`plan`、`guardrails`、`budget` 和可选的 `wiki_page`。默认 Wiki 写入先生成 `draft`，用户在 `/wiki` 审阅后再发布。

### 上下文追问

API 通过 `conversation_history` 接收最近对话。前端会自动传递同一会话中的历史轮次：

```json
{
  "question": "再推荐几个饭店",
  "conversation_history": [
    {
      "question": "介绍一下中国山东菏泽市",
      "answer": "...",
      "route": "web_search",
      "confidence": "strong",
      "evidence_titles": ["菏泽市人民政府", "菏泽市文化和旅游局"]
    }
  ]
}
```

后端先将追问转换为可独立检索的问题，再进入 query planning，避免把上一轮的地点、疾病或药物主题错误替换掉。

## 测试与质量检查

后端：

```bash
cd backend
source .venv/bin/activate
pytest
ruff check app tests
```

前端：

```bash
cd frontend
npm run typecheck
npm run build
```

本次更新通过 35 项后端测试、Ruff 检查和前端生产构建。测试覆盖严格医学来源过滤、多轮追问、工具预算、一手来源过滤、按分支补充检索与 Wiki 历史版本读取。另进行了两次在线研究主题的实跑，验证了来源标记和修订记录。本地未配置可用的模型凭据，这两次保留的是来源笔记，不计为模型综合或性能评测。

## 当前完成度

| 模块 | 状态 | 说明 |
| --- | --- | --- |
| Web 多供应商在线搜索 | Available | 正式效果依赖至少一个 API key |
| Advanced 页面正文抽取 | Available | 抽取顶部候选页面的可读文本 |
| 来源排序与证据卡片 | Available | authority / relevance / recency 等信号 |
| Web / Medical / Hybrid 模型综合 | Available | 需要 `OPENAI_API_KEY`，无凭据时提供确定性证据输出 |
| PubMed / Europe PMC 检索 | Available | metadata + abstract 级别 |
| 严格医学来源审计 | Available | 排除 demo / web / wiki / commercial |
| 三轮 query rewrite + Evidence Gate | Available | Advanced Medical RAG |
| 会话上下文与 History | Available | 浏览器本地保存，最多 80 个 session |
| Task Templates + Agent Harness | Available | 6 个任务，工具预算、执行轨迹、检查点与审批 |
| Agent Skills | Available | 9 个可移植 `SKILL.md`，按任务激活 |
| Agent Engineering Research | Available | arXiv 与官方工程来源分别检索、补搜与去重 |
| LLM Wiki | Available | 草稿审阅、原始来源、历史修订与人工发布 |
| PostgreSQL / Qdrant / Redis / MinIO | Scaffolded | Compose 已配置，尚未成为默认问答存储路径 |
| Dense embedding / cross-encoder reranker | Available | Advanced 模式，模型凭据可按阶段配置 |
| BEIR 检索对照 | Available | 固定论文候选池，报告真实 Recall、MRR、nDCG 与排名延迟 |
| PMC OA 全文 RAG | Planned | 仅使用合规 OA bulk/OAI/FTP/cloud 来源 |
| RAGAS / DeepEval | Planned | 当前 dashboard 指标是 trace-derived MVP estimates |
| 用户登录与云端会话同步 | Planned | 当前无账号体系 |

## Roadmap

1. 在 Qdrant 建立持久化的医学语料索引，并对比线上候选池与预索引语料的召回。
2. 在相同模型与请求预算下对照新研究流程，分别报告答案准确率、引文精度、延迟和成本。
3. 使用 PMC Open Access Subset 的官方 OAI/FTP/cloud 渠道导入 XML/BioC 全文。
4. 增加 section-aware contextual chunking、研究类型识别和 entity expansion。
5. 将 run、paper、chunk、evidence、session 持久化到 PostgreSQL / Qdrant / MinIO。
6. 将持久运行器扩展到共享 PostgreSQL 检查点与多 Worker 调度。
7. 将外部检索能力暴露为 MCP tools，把 Wiki 和论文库暴露为 MCP resources。
8. 引入 RAGAS / DeepEval 数据集评估，并区分 faithfulness、citation precision、recall@k、MRR、nDCG、延迟和成本。
9. 增加认证、日志脱敏、速率限制、任务队列和生产监控。

## 生产部署建议

- 搜索 API 和模型 API key 只放在后端；不要使用 `NEXT_PUBLIC_*` 暴露密钥。
- 仅公开 Frontend 与 Backend，PostgreSQL、Qdrant、Redis、MinIO 应保留在内网。
- 使用 Nginx、Caddy 或云负载均衡器提供 HTTPS 与域名。
- 设置生产域名对应的 `CORS_ORIGINS` 和 `NEXT_PUBLIC_API_BASE_URL`，然后重新构建前端。
- 在保存真实用户问答前增加登录、权限、数据保留策略和敏感信息脱敏。
- 默认禁止上传带身份信息的病历；医学输出必须保留证据链接与非诊断声明。
- PMC 全文只能通过允许 text mining / reuse 的 Open Access 数据与官方批量渠道获取。

推荐反向代理关系：

```text
https://your-domain.example/      -> frontend:3000
https://your-domain.example/api/  -> backend:8000
```

## 医疗与版权说明

WMD-agent 是研究与工程演示项目，不提供个人诊断、处方或治疗建议。任何涉及症状、用药、检查或治疗决策的问题，都应由合格医疗专业人员结合完整病史判断。

PubMed / Europe PMC metadata 与摘要应按各数据源条款使用。PMC 中并非所有文章都允许批量 text mining 或再利用；全文导入应限制在 PMC Open Access Subset 及其官方提供的 OAI-PMH、FTP 或 Cloud Service 渠道。

---

**WMD-agent: search broadly, rank carefully, answer only as strongly as the evidence allows.**
