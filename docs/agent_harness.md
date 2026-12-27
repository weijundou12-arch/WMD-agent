# Agent Harness, Skills, and Evidence Wiki

## Purpose

The harness adds repeatable execution around the existing Web Search and Medical RAG agents. It does not replace retrieval. It defines what task is being run, which procedural skills are active, what budgets apply, which guardrails must pass, and what durable artifact is produced.

## Runtime model

```text
HarnessRunRequest
  -> Task template selection
  -> Skill discovery (name + description only)
  -> Progressive activation (load selected SKILL.md bodies)
  -> Explicit execution plan
  -> Existing Web / Medical / Hybrid orchestrator
  -> Citation and confidence guardrails
  -> Tool, source, retry, and runtime budget report
  -> Trace persistence
  -> Optional versioned Wiki draft
```

`AgentOrchestrator` remains the shared execution surface for chat and harness runs. The Workflows page wraps it in a LangGraph state machine with an asynchronous SQLite checkpointer.

```mermaid
flowchart LR
    A["Create job and save checkpoint"] --> B["Run research and evidence checks"]
    B -->|Eligible Wiki snapshot| C["Interrupt for human review"]
    B -->|No publishable snapshot| D["Finish and retain outcome"]
    C -->|Approve| E["Persist Wiki version"]
    C -->|Reject| D
```

The browser polls the job by ID. The research node checkpoints its output before the review node pauses. Approving a pending job after a restart reuses the saved result, and a publication write is idempotent on its source trace ID. If the process stops inside a retrieval call, continuing the job reruns the unfinished research node. `/api/harness/run` remains the synchronous API.

## Skills

Skills live under `skills/<skill-id>/SKILL.md`. Each directory follows the Agent Skills convention: YAML frontmatter declares discovery metadata, and the Markdown body contains the instructions loaded only after activation.

Current skills:

- `query-planning`
- `live-web-research`
- `medical-literature-review`
- `evidence-reranking`
- `citation-verification`
- `contradiction-check`
- `grounded-synthesis`
- `wiki-publisher`

The list endpoint returns summary metadata. The detail endpoint returns the full instructions for a selected skill. At runtime, query planning, answer synthesis, and independent citation verification consume the applicable activated skill bodies. Each model trace lists the skill IDs actually supplied. Evidence ranking and Wiki writes run in application code. Skill text does not grant models tool access.

## Guardrails and budgets

Each run records:

- citation coverage;
- Evidence Gate result;
- actual outbound HTTP dispatches, status classes and denials by tool category;
- source count;
- retry count;
- elapsed time;
- provider-reported input and output tokens when available, plus a context size estimate.

Citation-required runs fail closed when no verifiable evidence is returned. A confidence score below the configured threshold produces a warning or block rather than being hidden behind fluent writing.

The harness cancels research at the configured runtime deadline. A request-scoped policy reserves HTTP slots before dispatch, including on redirects and across concurrent Hybrid branches. The allowed tool categories are `literature`, `web`, `model`, and `ranking`. An explicit request allowlist can narrow a task's built-in capabilities. Disabling web fallback skips Web enrichment for Hybrid tasks. The retry budget caps dispatched text-model fallbacks. Outbound calls for planning or search leave a small reserve for configured synthesis and verification stages.

The source ceiling is applied before the answer is built. Citations keep the evidence panel's numeric indices when input passages are compacted. The verification stage supplies each referenced passage once. The audit records aggregate counts rather than raw provider payloads or credentials.

These policies apply to HTTP requests made using the application's governed client within a Harness execution. A process restart can rerun an unfinished research node with a fresh budget. The policies cover request and context limits, whereas user identity, network isolation and multi-tenant permissions require deployment controls.

## Evidence Wiki

The Wiki is an artifact view over a completed run, not a second source of truth. A page stores:

- stable topic slug;
- version and review state;
- overview, evidence synthesis, and limitations;
- structured evidence objects;
- source trace ID;
- task and activated Skill IDs.

Workflow publication waits for explicit approval. The synchronous Wiki generation endpoint can still create a draft. The SQLite archive assigns versions in a transaction and keeps the existing topic slug. Workflow publications link back to the checkpointed research record.

## Framework adapter boundaries

The core contracts map cleanly to current agent platforms:

| WMD harness concept | OpenAI Agents SDK | LangGraph | MCP |
| --- | --- | --- | --- |
| Task template | manager agent / workflow | state graph | user-selected prompt |
| Skill | agent instructions / tool bundle | node policy | prompt + resources |
| Tool budget | run config / tool guardrail | state + conditional edge | client policy |
| Human review | interruption / approval | `interrupt()` + resume | elicitation |
| Trace | trace / span | checkpoint + LangSmith trace | OpenTelemetry metadata |
| Wiki evidence | session or application store | durable state store | resource |

The LangGraph checkpoint and review integration runs locally. The OpenAI Agents SDK and MCP columns describe extension points.

## Primary references

- [Agent Skills specification](https://agentskills.io/specification)
- [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/)
- [OpenAI Agents SDK tracing](https://openai.github.io/openai-agents-python/tracing/)
- [LangGraph durable execution](https://docs.langchain.com/oss/python/langgraph/durable-execution)
- [Model Context Protocol](https://modelcontextprotocol.io/specification/)
- [MCP Python SDK](https://py.sdk.modelcontextprotocol.io/)
