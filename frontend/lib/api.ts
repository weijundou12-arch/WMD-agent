import type {
  ChatRequest,
  ChatResponse,
  EvalRun,
  EvidenceItem,
  HarnessRun,
  HarnessRunRequest,
  ModelRoutes,
  Paper,
  RetrievalReport,
  SkillDefinition,
  TaskTemplate,
  WikiPage,
  WikiVersion,
  WorkflowJob,
  WorkflowSummary
} from "./types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {})
    }
  });

  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || `Request failed: ${response.status}`);
  }

  return response.json() as Promise<T>;
}

export function sendChat(request: ChatRequest) {
  return apiFetch<ChatResponse>("/api/chat", {
    method: "POST",
    body: JSON.stringify(request)
  });
}

export function sendWebAsk(request: ChatRequest) {
  return apiFetch<ChatResponse>("/api/web/ask", {
    method: "POST",
    body: JSON.stringify(request)
  });
}

export function sendMedicalAsk(request: ChatRequest) {
  return apiFetch<ChatResponse>("/api/medical/ask", {
    method: "POST",
    body: JSON.stringify(request)
  });
}

export function searchPapers(query: string) {
  return apiFetch<{ query: string; results: Paper[] }>("/api/search/pubmed", {
    method: "POST",
    body: JSON.stringify({
      query,
      max_results: 12,
      filters: { study_type: [], open_access_only: false }
    })
  });
}

export function listPapers() {
  return apiFetch<{ results: Paper[] }>("/api/papers");
}

export function getEvidence(answerId: string) {
  return apiFetch<{ answer_id: string; evidence: EvidenceItem[] }>(`/api/evidence/${answerId}`);
}

export function listEvalRuns() {
  return apiFetch<{ results: EvalRun[] }>("/api/eval/runs");
}

export function getModelRoutes() {
  return apiFetch<ModelRoutes>("/api/runtime/models");
}

export function getRetrievalReport() {
  return apiFetch<RetrievalReport | null>("/api/eval/retrieval");
}

export function runEvaluation() {
  return apiFetch<EvalRun>("/api/eval/run", { method: "POST" });
}

export function listSkills() {
  return apiFetch<{ results: SkillDefinition[] }>("/api/skills");
}

export function getSkill(skillId: string) {
  return apiFetch<SkillDefinition>(`/api/skills/${skillId}`);
}

export function listTasks() {
  return apiFetch<{ results: TaskTemplate[] }>("/api/tasks");
}

export function listWorkflows() {
  return apiFetch<WorkflowSummary[]>("/api/workflows");
}

export function getWorkflow(id: string) {
  return apiFetch<WorkflowJob>(`/api/workflows/${encodeURIComponent(id)}`);
}

export function startWorkflow(request: HarnessRunRequest) {
  return apiFetch<WorkflowJob>("/api/workflows", {
    method: "POST",
    body: JSON.stringify(request)
  });
}

export function continueWorkflow(id: string) {
  return apiFetch<WorkflowJob>(`/api/workflows/${encodeURIComponent(id)}/continue`, {
    method: "POST"
  });
}

export function reviewWorkflow(id: string, decision: "approve" | "reject") {
  return apiFetch<WorkflowJob>(`/api/workflows/${encodeURIComponent(id)}/review`, {
    method: "POST",
    body: JSON.stringify({ decision })
  });
}

export function runHarness(request: HarnessRunRequest) {
  return apiFetch<HarnessRun>("/api/harness/run", {
    method: "POST",
    body: JSON.stringify(request)
  });
}

export function listHarnessRuns() {
  return apiFetch<{ results: HarnessRun[] }>("/api/harness/runs");
}

export function listWikiPages() {
  return apiFetch<{ results: WikiPage[] }>("/api/wiki/pages");
}

export function generateWikiPage(request: HarnessRunRequest) {
  return apiFetch<WikiPage>("/api/wiki/pages/generate", {
    method: "POST",
    body: JSON.stringify(request)
  });
}

export function listWikiVersions(slug: string) {
  return apiFetch<WikiVersion[]>(`/api/wiki/pages/${encodeURIComponent(slug)}/versions`);
}

export function getWikiVersion(slug: string, version: number) {
  return apiFetch<WikiPage>(`/api/wiki/pages/${encodeURIComponent(slug)}?version=${version}`);
}

export function publishWikiPage({ slug, version }: { slug: string; version: number }) {
  return apiFetch<WikiPage>(`/api/wiki/pages/${encodeURIComponent(slug)}/publish?version=${version}`, {
    method: "POST"
  });
}

export const apiBaseUrl = API_BASE;
