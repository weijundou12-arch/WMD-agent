from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class ResearchNote:
    title: str
    url: str
    year: int | None
    kind: Literal["paper", "preprint", "case_study", "documentation"]
    topics: tuple[str, ...]
    summary: str
    summary_zh: str
    check: str
    check_zh: str


NOTES = (
    ResearchNote(
        "Harness-Bench: Measuring Harness Effects across Models in Realistic Agent Workflows",
        "https://arxiv.org/abs/2605.27922", 2026, "preprint", ("harness", "evaluation"),
        "The authors compare harnesses across models on workflow tasks, allowing harness effects to be"
        " evaluated separately from the choice of model.",
        "预印本在工作流任务上交叉比较模型和 Harness，将执行框架的贡献与模型选择分开评估。",
        "Hold the model, fixtures, and tool budget constant; compare task completion, requests and p95 latency.",
        "固定模型、任务样本和工具预算，对照记录任务完成率、请求量和 P95 延迟。",
    ),
    ResearchNote(
        "BrowseComp: A Simple Yet Challenging Benchmark for Browsing Agents",
        "https://arxiv.org/abs/2504.12516", 2025, "preprint", ("search", "evaluation"),
        "The benchmark tests difficult web discovery using short verifiable answers. It does not cover"
        " long-form synthesis or question ambiguity.",
        "基准用短而可核验的答案测试困难网页检索，不衡量长文综合或多轮问题消歧。",
        "Report short-answer accuracy separately from citation precision and multi-turn answer quality.",
        "把短答案准确率、逐句引文精度、多轮追问质量分开测量，不用单一总分替代。",
    ),
    ResearchNote(
        "ReAct: Synergizing Reasoning and Acting in Language Models",
        "https://arxiv.org/abs/2210.03629", 2022, "paper", ("harness", "search"),
        "ReAct interleaves reasoning and actions, letting tool observations inform subsequent steps"
        " in the evaluated tasks.",
        "ReAct 将推理和行动交错，在其实验任务中利用工具观察反馈决定后续步骤。",
        "Compare one-pass search with an observation-triggered retry using the same request budget.",
        "在同一请求预算下，对比单轮查询与按证据缺口触发的补充检索。",
    ),
    ResearchNote(
        "AgentBench: Evaluating LLMs as Agents",
        "https://arxiv.org/abs/2308.03688", 2023, "paper", ("evaluation",),
        "AgentBench evaluates agents in interactive environments, not just on the final textual answer.",
        "AgentBench 在交互环境中评估智能体，而不是仅评估最终生成文本。",
        "Add end-to-end sessions that verify tool actions, actual completed state, and citation correctness.",
        "用端到端用例同时验证工具动作、最终状态和引文支持，不只检查文本看起来对不对。",
    ),
    ResearchNote(
        "Harness Engineering: Leveraging Codex in an Agent-First World",
        "https://openai.com/index/harness-engineering/", 2026, "case_study", ("harness", "context"),
        "OpenAI's internal project made repository guidance, architecture checks and feedback"
        " accessible to coding agents. This is a first-party engineering report, not a controlled benchmark.",
        "OpenAI 内部项目把仓库知识、架构检查和运行反馈变成 Agent 可访问的资源。它是一手工程复盘，不是对照基准。",
        "Verify that a fresh session can discover the correct skill and reproduce acceptance checks without chat history.",
        "让全新会话只依赖仓库和技能目录重跑验收，检查能否找到正确 Skill、规范和测试入口。",
    ),
    ResearchNote(
        "Effective Harnesses for Long-Running Agents",
        "https://www.anthropic.com/research/effective-harnesses-for-long-running-agents",
        2025, "case_study", ("harness", "context"),
        "Anthropic's engineering example separates session initialization from incremental coding and"
        " records progress for later sessions.",
        "Anthropic 的工程案例把初始化和增量执行分开，用持久化进度让后续会话接手。",
        "Interrupt after writing a checkpoint and verify the next session resumes without redoing completed steps.",
        "在写入检查点后中断进程，验证新会话能恢复，而且不会重复执行已完成步骤。",
    ),
    ResearchNote(
        "How We Built Our Multi-Agent Research System",
        "https://www.anthropic.com/research/multi-agent-research-system",
        2025, "case_study", ("search", "evaluation"),
        "Anthropic reports a lead researcher delegating parallel searches and synthesizing the results."
        " The quality gains described are internal and come with added token cost.",
        "Anthropic 报告由主研究者分派并行搜索并综合结果；其质量增益来自内部评估，并伴随额外 token 开销。",
        "Compare single- and dual-branch runs at equal budgets for source diversity, supported claims and cost.",
        "在相同预算下比较单路和双路检索，测量来源多样性、受证据支持的主张比例和成本。",
    ),
    ResearchNote(
        "Agent Executor: Google's Distributed Agent Runtime",
        "https://cloud.google.com/blog/products/ai-machine-learning/agent-executor-googles-distributed-agent-runtime",
        2026, "case_study", ("harness", "context"),
        "Google's runtime architecture uses event logs and snapshots to resume and inspect runs."
        " The architecture announcement does not establish performance in this application.",
        "Google 的执行架构使用事件日志和快照恢复及检查执行记录；架构介绍不代表本项目已达到相同表现。",
        "Replay a killed workflow after an approval and assert publication is idempotent.",
        "在审批后终止运行再恢复，验证同一个 trace 不会发布多个版本。",
    ),
    ResearchNote(
        "Deep Agents Overview",
        "https://docs.langchain.com/oss/python/deepagents/overview", None, "documentation", ("context", "harness"),
        "Deep Agents documents planning, context offloading, skills and delegated subagents; features"
        " in documentation do not establish outcomes on a specific workload.",
        "Deep Agents 文档介绍规划、上下文卸载、Skills 和子代理，功能说明不代表在特定工作负载上有增益。",
        "Stress-test token use and grounded recall after moving long artifacts out of chat context.",
        "将长文档移出对话上下文后，比较 token 用量、已知证据召回率和错误继承率。",
    ),
    ResearchNote(
        "Model Context Protocol Specification",
        "https://modelcontextprotocol.io/specification/2025-11-25", 2025, "documentation", ("tools",),
        "MCP defines interoperable client-server primitives including tools, resources and prompts."
        " It is a protocol specification, not proof of safe deployment.",
        "MCP 规范定义工具、资源、提示等客户端和服务器交互；协议本身不是安全部署证明。",
        "Verify schema rejection and tool allowlist enforcement before enabling any new connector.",
        "在启用新连接器前，用测试验证参数校验与工具白名单确实在请求发出前执行。",
    ),
)
