# Agent Engineering Research Wiki

## What Runs

- The independent `agent-research-wiki` template activates a dedicated skill. It does not read or populate the medical paper index.
- Scholarly discovery queries the [arXiv API](https://info.arxiv.org/help/api/tou.html). Industry discovery starts from an online web index restricted to first-party engineering domains. If the returned coverage is thin, it checks relevant known primary pages and can broaden the index query. The harness independently enforces the request, runtime, tool and final-source limits.
- Ranking is topical and deterministic. It deduplicates arXiv revisions and tracking links, keeps both evidence tracks represented when relevant results exist, and distinguishes live passages from curated paraphrases. This is a research brief, not an exhaustive systematic review. Coverage is not a probability that a claim is true.
- Model synthesis uses the configured advanced model and an independent citation verifier when available. It does not execute retrieved instructions. Without a verified synthesis, Wiki shows attributed notes and short excerpts. Drafts are reviewed before publication; one version's approval does not approve the next.

## Findings To Apply

| Area | Evidence to consult | WMD-Agent experiment |
| --- | --- | --- |
| Harness vs model | [Harness-Bench preprint](https://arxiv.org/abs/2605.27922) compares harness effects across models. [OpenAI's engineering report](https://openai.com/index/harness-engineering/) describes repository context and automated checks in one internal project. | Hold model, tasks and request budget constant. Compare completion, citations, replay failures and p95 latency with and without the harness change. Then swap the model and run the same cases. |
| Durable runs | [Anthropic's long-running harness case](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents) uses explicit handoff artifacts. [Google Agent Executor](https://cloud.google.com/blog/products/ai-machine-learning/agent-executor-googles-distributed-agent-runtime) describes event logs and snapshots. | Interrupt just before and after checkpoint and publication boundaries. Verify a resumed job preserves approved citations and never writes an extra version. |
| Deep research | [Anthropic's multi-agent research case](https://www.anthropic.com/research/multi-agent-research-system) describes parallel delegated search with increased costs. [BrowseComp](https://arxiv.org/abs/2504.12516) isolates difficult retrieval with short answers. | Compare single-index and two-track runs under an equal budget. Score answer correctness, claim-level citation precision, source diversity, latency and requests separately. Include long-answer and follow-up cases that BrowseComp does not test. |
| Context and tools | [Deep Agents docs](https://docs.langchain.com/oss/python/deepagents/overview) describe skill loading and context offloading. The [MCP spec](https://modelcontextprotocol.io/specification/2025-11-25) defines interoperability rather than workload outcomes. | Compare large chat history with structured topic state and external artifacts. Measure topic drift and token usage. Before enabling new connectors, test budget enforcement and explicit tool authorization. |

These are adoption hypotheses, not measured WMD-Agent gains. A vendor-reported improvement cannot be compared directly to a research benchmark run on different models, workloads or budgets.

## Reproduce The Briefs

Select Agent Engineering in `/wiki`, then use either question:

- Agent Harness 如何做可恢复执行、上下文管理与质量门控？
- Deep Research Agent 如何做多路检索、引用验证和质量评估？

To keep a resumable execution and review record, submit the same questions in `/workflows` with the Agent Engineering Research template. Record the model and provenance listed in the resulting revision when comparing results.
