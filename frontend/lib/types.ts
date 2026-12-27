export type AgentMode = "auto" | "medical_rag" | "web_search" | "hybrid";
export type RetrievalLevel = "basic" | "advanced";
export type EvidenceStrictness = "low" | "medium" | "high";
export type ConfidenceLabel = "strong" | "moderate" | "weak" | "insufficient";

export interface SearchFilters {
  year_from?: number | null;
  year_to?: number | null;
  study_type: string[];
  open_access_only: boolean;
}

export interface ConversationTurn {
  question: string;
  answer?: string | null;
  route?: RouteDecision["query_type"] | null;
  confidence?: ConfidenceLabel | null;
  evidence_titles: string[];
}

export interface ChatRequest {
  question: string;
  mode: AgentMode;
  retrieval_level: RetrievalLevel;
  evidence_strictness: EvidenceStrictness;
  language: string;
  filters: SearchFilters;
  conversation_history: ConversationTurn[];
}

export interface RouteDecision {
  query_type: "medical_literature_rag" | "web_search" | "hybrid" | "safe_response" | "agent_research";
  need_web_search: boolean;
  need_pubmed: boolean;
  need_fulltext: boolean;
  risk_level: "low" | "medical_low" | "medical_high_stakes";
  language: string;
  rationale: string;
}

export interface EvidenceItem {
  id: string;
  title: string;
  source_type: "paper" | "web" | "guideline" | "demo";
  url?: string | null;
  pmid?: string | null;
  pmcid?: string | null;
  doi?: string | null;
  journal?: string | null;
  year?: number | null;
  study_type?: string | null;
  snippet: string;
  section?: string | null;
  support_level: "direct" | "partial" | "indirect" | "background" | "conflicting";
  retrieval_score: number;
  rerank_score: number;
  model_relevance_score?: number | null;
  source_quality_score: number;
  research_kind?: "paper" | "preprint" | "case_study" | "documentation" | null;
  provenance?: "arxiv_api" | "official_search" | "official_page" | "curated_note" | null;
}

export interface TraceStep {
  name: string;
  status: "ok" | "warning" | "skipped" | "error";
  detail: string;
  elapsed_ms?: number | null;
  metadata: Record<string, unknown>;
}

export interface ChatResponse {
  answer: string;
  confidence: ConfidenceLabel;
  confidence_score: number;
  route: RouteDecision["query_type"];
  evidence: EvidenceItem[];
  limitations: string[];
  trace_id: string;
  route_decision: RouteDecision;
  trace: TraceStep[];
  latency_ms: number;
  cost_usd: number;
  model_version: string;
}

export interface Paper {
  id: string;
  pmid?: string | null;
  pmcid?: string | null;
  doi?: string | null;
  title: string;
  abstract: string;
  journal?: string | null;
  publication_year?: number | null;
  authors: string[];
  mesh_terms: string[];
  publication_type?: string | null;
  is_open_access: boolean;
  source: string;
  url?: string | null;
  created_at: string;
}

export interface EvalRun {
  id: string;
  created_at: string;
  total_runs: number;
  faithfulness: number;
  citation_precision: number;
  answer_relevancy: number;
  mean_latency_ms: number;
  notes: string[];
}

export type SkillCategory =
  | "planning"
  | "retrieval"
  | "ranking"
  | "verification"
  | "synthesis"
  | "publishing";

export interface SkillDefinition {
  id: string;
  name: string;
  description: string;
  version: string;
  category: SkillCategory;
  triggers: string[];
  allowed_tools: string[];
  input_contract: string[];
  output_contract: string[];
  risk: "read_only" | "controlled_write" | "high_impact";
  source_path: string;
  disclosure: "summary" | "active";
  instructions?: string | null;
  metadata: Record<string, string>;
}

export interface TaskTemplate {
  id: string;
  title: string;
  description: string;
  category: "research" | "medical" | "verification" | "knowledge";
  default_mode: AgentMode;
  default_retrieval_level: RetrievalLevel;
  skill_ids: string[];
  pipeline: string[];
  deliverables: string[];
  suggested_questions: string[];
  publish_to_wiki: boolean;
  research_profile?: "agent_engineering" | null;
}

export interface HarnessPolicy {
  max_tool_calls: number;
  max_sources: number;
  max_retries: number;
  max_runtime_seconds: number;
  minimum_confidence: number;
  require_citations: boolean;
  allow_web_fallback: boolean;
  human_review_for_write: boolean;
  allowed_tools?: ("literature" | "web" | "model" | "ranking")[] | null;
}

export interface HarnessRunRequest {
  question: string;
  task_id: string;
  selected_skill_ids: string[];
  language: string;
  filters: SearchFilters;
  conversation_history: ConversationTurn[];
  policy: HarnessPolicy;
  publish_to_wiki?: boolean | null;
}

export interface HarnessPlanStep {
  id: string;
  label: string;
  skill_id?: string | null;
  status: "pending" | "running" | "completed" | "warning" | "skipped";
  detail: string;
}

export interface HarnessGuardrailResult {
  name: string;
  status: "passed" | "warning" | "blocked";
  detail: string;
}

export interface HarnessBudgetUsage {
  tool_calls: number;
  sources: number;
  retries: number;
  elapsed_ms: number;
  estimated_tokens: number;
  denied_calls?: number;
  requests_by_tool?: Record<string, number>;
  model_input_tokens?: number | null;
  model_output_tokens?: number | null;
}

export interface WikiSection {
  id: string;
  heading: string;
  content: string;
  citation_ids: string[];
}

export interface WikiPage {
  id: string;
  slug: string;
  title: string;
  question: string;
  summary: string;
  status: "draft" | "published";
  confidence: ConfidenceLabel;
  confidence_score: number;
  sections: WikiSection[];
  evidence: EvidenceItem[];
  tags: string[];
  task_id: string;
  skill_ids: string[];
  source_trace_id: string;
  source_workflow_id?: string | null;
  model_version?: string | null;
  research_trace?: TraceStep[];
  version: number;
  created_at: string;
  updated_at: string;
}

export type WikiVersion = Pick<WikiPage, "version" | "status" | "source_trace_id" | "updated_at">;

export interface HarnessRun {
  id: string;
  task: TaskTemplate;
  activated_skills: SkillDefinition[];
  status: "completed" | "needs_review" | "insufficient" | "failed";
  plan: HarnessPlanStep[];
  guardrails: HarnessGuardrailResult[];
  budget: HarnessBudgetUsage;
  response: ChatResponse;
  wiki_page?: WikiPage | null;
  metadata: Record<string, unknown>;
  created_at: string;
}
export type WorkflowStatus =
  | "running"
  | "paused"
  | "awaiting_review"
  | "completed"
  | "insufficient"
  | "published"
  | "rejected"
  | "failed";

export interface WorkflowSummary {
  id: string;
  title: string;
  task_id: string;
  status: WorkflowStatus;
  created_at: string;
}

export interface WorkflowJob extends WorkflowSummary {
  run: HarnessRun | null;
  error: string | null;
}
export type RetrievalProfile = "lexical" | "hybrid" | "cross_encoder";

export interface RetrievalReport {
  dataset: string;
  cases: number;
  depth: number;
  candidate_limit: number;
  pool_recall: number;
  seed: number;
  evaluated_at: string;
  skipped: RetrievalProfile[];
  profiles: {
    profile: RetrievalProfile;
    recall: number;
    mrr: number;
    ndcg: number;
    p50_ms: number;
    p95_ms: number;
    dense_cases: number;
    reranked_cases: number;
    embedding_model?: string | null;
    reranker_model?: string | null;
  }[];
}
export interface ModelRoutes {
  stages: {
    stage: "planning" | "basic" | "advanced" | "verification";
    targets: {
      provider: "primary" | "anthropic" | "gemini";
      model: string;
      configured: boolean;
      medical_allowed: boolean;
    }[];
  }[];
  primary_protocol: "responses" | "chat_completions";
  retrieval: Record<"embedding" | "reranking", { model: string; configured: boolean }>;
}
