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

The implementation is framework-independent. `AgentOrchestrator` remains the single execution surface for normal chat and harness runs, so route behavior cannot silently diverge between the UI modes.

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

The list endpoint returns summary metadata. The detail endpoint activates a skill and returns its full instructions. This is deliberate progressive disclosure: unrelated procedures do not consume the model context.

## Guardrails and budgets

Each run records:

- citation coverage;
- Evidence Gate result;
- estimated tool-call usage;
- source count;
- retry count;
- elapsed time;
- estimated context/output tokens.

Citation-required runs fail closed when no verifiable evidence is returned. A confidence score below the configured threshold produces a warning or block rather than being hidden behind fluent writing.

The current adapters report tool budgets after the existing pipelines finish. A future durable-runner adapter should enforce these limits before every tool dispatch.

## Evidence Wiki

The Wiki is an artifact view over a completed run, not a second source of truth. A page stores:

- stable topic slug;
- version and review state;
- overview, evidence synthesis, and limitations;
- structured evidence objects;
- source trace ID;
- task and activated Skill IDs.

Wiki writes default to `draft` when human review is enabled. Re-running the same topic updates the stable slug and increments the version. Insufficient-evidence pages remain drafts.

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

The project intentionally keeps these as adapters instead of making a cloud SDK mandatory for local evidence retrieval.

## Primary references

- [Agent Skills specification](https://agentskills.io/specification)
- [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/)
- [OpenAI Agents SDK tracing](https://openai.github.io/openai-agents-python/tracing/)
- [LangGraph durable execution](https://docs.langchain.com/oss/python/langgraph/durable-execution)
- [Model Context Protocol](https://modelcontextprotocol.io/specification/)
- [MCP Python SDK](https://py.sdk.modelcontextprotocol.io/)
