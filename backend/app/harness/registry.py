from __future__ import annotations

from app.core.config import BACKEND_ROOT, PROJECT_ROOT
from app.schemas.harness import SkillDefinition, TaskTemplate


_SKILLS = [
    SkillDefinition(
        id="agent-engineering-research",
        name="Agent Engineering Research",
        description="Compares agent papers with first-party engineering case studies.",
        category="retrieval",
        triggers=["agent", "harness", "deep research", "eval", "智能体", "工业实践"],
        allowed_tools=["arxiv-search", "official-source-search"],
        input_contract=["research question", "source budget"],
        output_contract=["paper evidence", "industrial sources", "transfer tests"],
        source_path="skills/agent-engineering-research/SKILL.md",
        metadata={"medical_evidence": "excluded", "publication": "human-review"},
    ),
    SkillDefinition(
        id="query-planning",
        name="Query Planning",
        description="Turns an open-ended question into bounded research questions and search queries.",
        category="planning",
        triggers=["research", "compare", "latest", "evidence", "综述", "最新", "比较"],
        allowed_tools=["query-router"],
        input_contract=["question", "conversation context", "task policy"],
        output_contract=["research plan", "query variants", "route decision"],
        source_path="skills/query-planning/SKILL.md",
        metadata={"standard": "Agent Skills", "context_strategy": "progressive-disclosure"},
    ),
    SkillDefinition(
        id="live-web-research",
        name="Live Web Research",
        description="Runs current web research with page extraction, source ranking, and cross-checking.",
        category="retrieval",
        triggers=["current", "price", "policy", "news", "today", "价格", "政策", "新闻"],
        allowed_tools=["web-search", "page-extractor", "source-ranker"],
        input_contract=["search queries", "source policy", "time sensitivity"],
        output_contract=["ranked web evidence", "source metadata", "coverage notes"],
        source_path="skills/live-web-research/SKILL.md",
        metadata={"sources": "live-web", "side_effects": "none"},
    ),
    SkillDefinition(
        id="medical-literature-review",
        name="Medical Literature Review",
        description="Retrieves biomedical evidence from PubMed and Europe PMC with study metadata.",
        category="retrieval",
        triggers=["clinical", "drug", "disease", "trial", "医学", "药物", "疾病", "论文"],
        allowed_tools=["pubmed-search", "europe-pmc-search", "medical-rag"],
        input_contract=["PICO-style question", "date filters", "study-type filters"],
        output_contract=["paper candidates", "PMID/DOI citations", "study metadata"],
        source_path="skills/medical-literature-review/SKILL.md",
        metadata={"sources": "PubMed,Europe PMC", "evidence_policy": "medical-strict"},
    ),
    SkillDefinition(
        id="evidence-reranking",
        name="Evidence Reranking",
        description="Combines relevance, source quality, directness, recency, and study design.",
        category="ranking",
        triggers=["rank", "best evidence", "quality", "排序", "证据质量"],
        allowed_tools=["hybrid-retriever", "weighted-evidence-gate"],
        input_contract=["candidate evidence", "question", "policy threshold"],
        output_contract=["reranked evidence", "weighted score", "gate decision"],
        source_path="skills/evidence-reranking/SKILL.md",
        metadata={"fusion": "hybrid", "gate": "weighted"},
    ),
    SkillDefinition(
        id="citation-verification",
        name="Citation Verification",
        description="Checks that important claims have traceable, directly supporting sources.",
        category="verification",
        triggers=["citation", "verify", "fact check", "引用", "核验", "事实核查"],
        allowed_tools=["citation-checker", "evidence-gate"],
        input_contract=["draft answer", "evidence items"],
        output_contract=["citation coverage", "unsupported claims", "verification status"],
        source_path="skills/citation-verification/SKILL.md",
        metadata={"failure_mode": "fail-closed"},
    ),
    SkillDefinition(
        id="contradiction-check",
        name="Contradiction Check",
        description="Finds disagreements across sources and preserves uncertainty in the answer.",
        category="verification",
        triggers=["conflict", "controversy", "mixed evidence", "冲突", "争议", "不一致"],
        allowed_tools=["cross-source-verifier"],
        input_contract=["ranked evidence", "claims"],
        output_contract=["agreement map", "conflicts", "uncertainty notes"],
        source_path="skills/contradiction-check/SKILL.md",
        metadata={"output_style": "calibrated"},
    ),
    SkillDefinition(
        id="grounded-synthesis",
        name="Grounded Synthesis",
        description="Produces a direct answer, evidence summary, limitations, and confidence statement.",
        category="synthesis",
        triggers=["answer", "brief", "summary", "回答", "简报", "总结"],
        allowed_tools=["llm-synthesizer"],
        input_contract=["verified evidence", "limitations", "language"],
        output_contract=["grounded answer", "limitations", "confidence"],
        source_path="skills/grounded-synthesis/SKILL.md",
        metadata={"citation_required": "true"},
    ),
    SkillDefinition(
        id="wiki-publisher",
        name="Evidence Wiki Publisher",
        description="Turns a completed research run into a versioned, citation-backed wiki page.",
        category="publishing",
        triggers=["wiki", "knowledge base", "publish", "知识库", "发布", "沉淀"],
        allowed_tools=["wiki-store"],
        input_contract=["answer", "evidence", "trace", "task metadata"],
        output_contract=["wiki page", "version", "source trace link"],
        risk="controlled_write",
        source_path="skills/wiki-publisher/SKILL.md",
        metadata={"artifact": "wiki-page", "reviewable": "true"},
    ),
]


_TASKS = [
    TaskTemplate(
        id="agent-research-wiki",
        title="Agent Engineering Research",
        description="Research agent papers and first-party deployments; propose testable upgrades.",
        category="knowledge",
        default_mode="web_search",
        research_profile="agent_engineering",
        skill_ids=["query-planning", "agent-engineering-research", "citation-verification",
                   "contradiction-check", "grounded-synthesis", "wiki-publisher"],
        pipeline=["Plan the research", "Search scholarly and first-party sources",
                  "Deduplicate and check coverage", "Verify and synthesize",
                  "Prepare Wiki draft for review"],
        deliverables=["Paper findings", "Engineering cases", "Transfer checks", "Versioned Wiki"],
        suggested_questions=[
            "Agent Harness 如何做可恢复执行、上下文管理与质量门控？",
            "Deep Research Agent 如何做多路检索、引用验证和质量评估？",
        ],
    ),
    TaskTemplate(
        id="deep-research-brief",
        title="Deep Research Brief",
        description="Multi-source research with query planning, verification, and a cited executive brief.",
        category="research",
        default_mode="hybrid",
        skill_ids=[
            "query-planning",
            "live-web-research",
            "medical-literature-review",
            "evidence-reranking",
            "citation-verification",
            "contradiction-check",
            "grounded-synthesis",
            "wiki-publisher",
        ],
        pipeline=[
            "Scope the question",
            "Plan multiple search queries",
            "Search literature and the live web",
            "Rerank and deduplicate evidence",
            "Check citations and contradictions",
            "Synthesize a cited brief",
            "Publish a versioned wiki page",
        ],
        deliverables=["Direct answer", "Evidence brief", "Limitations", "Wiki page"],
        suggested_questions=[
            "2026 年 GLP-1 对骨骼健康的最新证据是什么？",
            "Compare current EU AI Act medical-device implications with recent guidance.",
        ],
    ),
    TaskTemplate(
        id="systematic-literature-map",
        title="Systematic Literature Map",
        description="Maps a medical topic by study type, publication year, outcome, and evidence strength.",
        category="medical",
        default_mode="medical_rag",
        skill_ids=[
            "query-planning",
            "medical-literature-review",
            "evidence-reranking",
            "citation-verification",
            "contradiction-check",
            "grounded-synthesis",
            "wiki-publisher",
        ],
        pipeline=[
            "Translate the question into biomedical concepts",
            "Retrieve PubMed and Europe PMC records",
            "Group by study design and outcome",
            "Rerank with medical evidence weights",
            "Identify agreement, gaps, and conflicts",
            "Publish a literature map",
        ],
        deliverables=["Evidence map", "Study-type summary", "Research gaps", "PMID/DOI references"],
        suggested_questions=[
            "HPV 与 sarcopenia 有哪些直接和间接研究证据？",
            "Map studies of robotic navigation in ACL reconstruction since 2020.",
        ],
    ),
    TaskTemplate(
        id="clinical-evidence-brief",
        title="Clinical Evidence Brief",
        description="Creates a concise medical evidence brief with a strict evidence gate.",
        category="medical",
        default_mode="medical_rag",
        skill_ids=[
            "medical-literature-review",
            "evidence-reranking",
            "citation-verification",
            "grounded-synthesis",
        ],
        pipeline=[
            "Retrieve biomedical evidence",
            "Apply study-design weights",
            "Run the 70% evidence gate",
            "Generate a concise cited answer",
        ],
        deliverables=["Direct clinical answer", "Evidence quality", "Limitations", "References"],
        suggested_questions=["司美格鲁肽会影响骨密度吗？"],
        publish_to_wiki=False,
    ),
    TaskTemplate(
        id="live-fact-check",
        title="Live Claim Fact Check",
        description="Verifies a current claim against independent live sources and reports uncertainty.",
        category="verification",
        default_mode="web_search",
        skill_ids=[
            "query-planning",
            "live-web-research",
            "evidence-reranking",
            "citation-verification",
            "contradiction-check",
            "grounded-synthesis",
        ],
        pipeline=[
            "Decompose the claim",
            "Search independent current sources",
            "Rank authority and recency",
            "Cross-check support and contradiction",
            "Return a cited verdict",
        ],
        deliverables=["Verdict", "Supporting evidence", "Contradictions", "Confidence"],
        suggested_questions=["核查：德国目前所有法定医保都报销减重用司美格鲁肽。"],
        publish_to_wiki=False,
    ),
    TaskTemplate(
        id="wiki-topic-builder",
        title="Evidence Wiki Builder",
        description="Builds a durable knowledge page from medical and live web evidence.",
        category="knowledge",
        default_mode="hybrid",
        skill_ids=[
            "query-planning",
            "live-web-research",
            "medical-literature-review",
            "evidence-reranking",
            "citation-verification",
            "grounded-synthesis",
            "wiki-publisher",
        ],
        pipeline=[
            "Define the topic boundary",
            "Collect authoritative evidence",
            "Build a source-backed synthesis",
            "Create sections and citation links",
            "Publish or update the wiki page",
        ],
        deliverables=["Wiki overview", "Evidence sections", "Limitations", "Versioned citations"],
        suggested_questions=["创建一个关于 GLP-1 与骨骼健康的证据 Wiki。"],
    ),
]


class SkillRegistry:
    def __init__(self) -> None:
        self._skills = {skill.id: skill for skill in _SKILLS}
        self._tasks = {task.id: task for task in _TASKS}

    def list_skills(self) -> list[SkillDefinition]:
        return [skill.model_copy(deep=True) for skill in self._skills.values()]

    def get_skill(self, skill_id: str, *, activate: bool = False) -> SkillDefinition | None:
        skill = self._skills.get(skill_id)
        if not skill:
            return None
        if not activate:
            return skill.model_copy(deep=True)
        return skill.model_copy(
            update={
                "disclosure": "active",
                "instructions": self._load_instructions(skill),
            },
            deep=True,
        )

    def activate(self, skill_ids: list[str]) -> list[SkillDefinition]:
        activated: list[SkillDefinition] = []
        for skill_id in dict.fromkeys(skill_ids):
            skill = self.get_skill(skill_id, activate=True)
            if not skill:
                raise KeyError(f"Unknown skill: {skill_id}")
            activated.append(skill)
        return activated

    def list_tasks(self) -> list[TaskTemplate]:
        return [task.model_copy(deep=True) for task in self._tasks.values()]

    def get_task(self, task_id: str) -> TaskTemplate | None:
        task = self._tasks.get(task_id)
        return task.model_copy(deep=True) if task else None

    @staticmethod
    def _load_instructions(skill: SkillDefinition) -> str:
        path = PROJECT_ROOT / skill.source_path
        if not path.exists():
            path = BACKEND_ROOT / skill.source_path
        if not path.is_file():
            return ""
        content = path.read_text(encoding="utf-8")
        if not content.startswith("---"):
            return content.strip()
        parts = content.split("---", 2)
        return parts[2].strip() if len(parts) == 3 else content.strip()


skill_registry = SkillRegistry()
