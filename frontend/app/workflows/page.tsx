"use client";

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpenCheck,
  CheckCircle2,
  CircleDashed,
  Clock3,
  LibraryBig,
  Play,
  ShieldCheck,
  Sparkles,
  Workflow,
  X
} from "lucide-react";
import { EvidenceCard } from "@/components/evidence/evidence-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { continueWorkflow, getWorkflow, listSkills, listTasks, listWorkflows, reviewWorkflow, startWorkflow } from "@/lib/api";
import type { HarnessPolicy, HarnessRun, TaskTemplate, WorkflowJob, WorkflowStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

const policy: HarnessPolicy = {
  max_tool_calls: 36,
  max_sources: 12,
  max_retries: 3,
  max_runtime_seconds: 180,
  minimum_confidence: 0.7,
  require_citations: true,
  allow_web_fallback: true,
  human_review_for_write: true
};

const jobLabels: Record<WorkflowStatus, string> = {
  running: "Running",
  paused: "Interrupted",
  awaiting_review: "Awaiting review",
  completed: "Completed",
  insufficient: "Insufficient evidence",
  published: "Published",
  rejected: "Rejected",
  failed: "Failed"
};

export default function WorkflowsPage() {
  const queryClient = useQueryClient();
  const tasksQuery = useQuery({ queryKey: ["task-templates"], queryFn: listTasks });
  const skillsQuery = useQuery({ queryKey: ["skills"], queryFn: listSkills });
  const [taskId, setTaskId] = useState("deep-research-brief");
  const [question, setQuestion] = useState("");
  const [publishToWiki, setPublishToWiki] = useState(true);
  const [requestLimit, setRequestLimit] = useState(String(policy.max_tool_calls));
  const validLimit = Number.isInteger(Number(requestLimit)) && Number(requestLimit) >= 1 && Number(requestLimit) <= 60;
  const [jobId, setJobId] = useState<string | null>(null);
  const jobsQuery = useQuery({
    queryKey: ["workflow-jobs"],
    queryFn: listWorkflows,
    refetchInterval: (query) => query.state.data?.some((job) => job.status === "running") ? 4000 : false
  });
  const jobQuery = useQuery({
    queryKey: ["workflow-job", jobId],
    queryFn: () => getWorkflow(jobId!),
    enabled: Boolean(jobId),
    refetchInterval: (query) => query.state.data?.status === "running" ? 1500 : false
  });
  const job = jobQuery.data;
  const result = job?.run ?? null;

  const tasks = tasksQuery.data?.results || [];
  const skills = skillsQuery.data?.results || [];
  const selectedTask = tasks.find((task) => task.id === taskId) || tasks[0];
  const selectedSkills = useMemo(
    () => skills.filter((skill) => selectedTask?.skill_ids.includes(skill.id)),
    [selectedTask, skills]
  );

  useEffect(() => {
    if (tasks.length && !tasks.some((task) => task.id === taskId)) {
      setTaskId(tasks[0].id);
    }
  }, [taskId, tasks]);

  useEffect(() => {
    if (selectedTask) setPublishToWiki(selectedTask.publish_to_wiki);
  }, [selectedTask]);

  useEffect(() => {
    setJobId(new URLSearchParams(window.location.search).get("job"));
  }, []);

  useEffect(() => {
    if (job?.status && job.status !== "running") {
      void queryClient.invalidateQueries({ queryKey: ["workflow-jobs"] });
    }
  }, [job?.status, queryClient]);

  function chooseJob(id: string | null) {
    const url = new URL(window.location.href);
    if (id) url.searchParams.set("job", id);
    else url.searchParams.delete("job");
    window.history.replaceState(null, "", url);
    setJobId(id);
  }

  function cacheJob(updated: WorkflowJob) {
    queryClient.setQueryData(["workflow-job", updated.id], updated);
    void queryClient.invalidateQueries({ queryKey: ["workflow-jobs"] });
    if (updated.status === "published") {
      void queryClient.invalidateQueries({ queryKey: ["wiki-pages"] });
    }
  }

  const runMutation = useMutation({
    mutationFn: startWorkflow,
    onSuccess: (started) => {
      cacheJob(started);
      chooseJob(started.id);
    }
  });

  const actionMutation = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "approve" | "reject" | "continue" }) =>
      action === "continue" ? continueWorkflow(id) : reviewWorkflow(id, action),
    onSuccess: cacheJob,
    onError: (_, { id }) => void queryClient.invalidateQueries({ queryKey: ["workflow-job", id] })
  });

  function runTask() {
    if (!selectedTask || question.trim().length < 2 || !validLimit) return;
    runMutation.mutate({
      question: question.trim(),
      task_id: selectedTask.id,
      selected_skill_ids: [],
      language: "zh",
      filters: { study_type: [], open_access_only: false },
      conversation_history: [],
      policy: { ...policy, max_tool_calls: Number(requestLimit) },
      publish_to_wiki: publishToWiki
    });
  }

  return (
    <div className="min-h-screen bg-[#eef2ef]">
      <header className="border-b border-[#d4ddd8] bg-[#fbfcfb]">
        <div className="mx-auto flex max-w-[1680px] flex-wrap items-end justify-between gap-5 px-5 py-6 lg:px-7">
          <div>
            <div className="flex items-center gap-2 text-xs font-black uppercase text-[#176b5c]">
              <Workflow size={15} /> Agent Harness
            </div>
            <h1 className="mt-2 text-3xl font-black text-ink">Research workflows</h1>
            <p className="mt-2 max-w-3xl text-sm leading-6 text-[#586872]">
              Research runs and publication reviews
            </p>
          </div>
          <div className="grid grid-cols-3 gap-2 text-center text-xs">
            <Metric label="Tasks" value={String(tasks.length || 5)} />
            <Metric label="Skills" value={String(skills.length || 8)} />
            <Metric label="Gate" value="70%" />
          </div>
        </div>
      </header>

      <main className="mx-auto grid max-w-[1680px] gap-5 p-5 lg:grid-cols-[280px_minmax(0,1fr)_360px] lg:p-7">
        <aside className="min-w-0">
          <SectionLabel icon={LibraryBig} label="Task library" />
          <div className="mt-3 grid gap-2">
            {tasks.map((task) => (
              <TaskButton
                key={task.id}
                task={task}
                active={task.id === selectedTask?.id}
                onClick={() => {
                  setTaskId(task.id);
                  chooseJob(null);
                  actionMutation.reset();
                }}
              />
            ))}
            {tasksQuery.isLoading ? <LoadingLine text="Loading task templates" /> : null}
          </div>
          <div className="mt-6">
            <SectionLabel icon={Clock3} label="Recent runs" />
            <div className="mt-3 divide-y divide-[#e3e9e6] rounded-md border border-[#d5ddd8] bg-white">
              {jobsQuery.data?.map((item) => (
                <button
                  type="button"
                  key={item.id}
                  aria-current={jobId === item.id ? "true" : undefined}
                  onClick={() => {
                    chooseJob(item.id);
                    actionMutation.reset();
                  }}
                  className={cn(
                    "focus-ring block w-full break-words p-3 text-left hover:bg-[#f1f7f3]",
                    jobId === item.id && "bg-[#e6f2ed]"
                  )}
                >
                  <span className="line-clamp-2 text-sm font-bold text-ink">{item.title}</span>
                  <span className="mt-1 block text-xs text-[#52616b]">{jobLabels[item.status]}</span>
                </button>
              ))}
              {jobsQuery.isLoading ? <LoadingLine text="Loading runs" /> : null}
              {jobsQuery.data?.length === 0 ? <p className="p-3 text-xs text-[#687782]">No runs yet.</p> : null}
              {jobsQuery.isError ? <p className="p-3 text-xs text-[#9b3d2c]">Could not load runs.</p> : null}
            </div>
          </div>
        </aside>

        <section className="min-w-0">
          <div className="rounded-md border border-[#d5ddd8] bg-white shadow-panel">
            <div className="border-b border-[#e1e7e4] p-5">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="neutral">{selectedTask?.category || "research"}</Badge>
                    <Badge tone="strong">{selectedTask?.default_mode || "hybrid"}</Badge>
                    <span className="text-xs font-bold text-[#687782]">
                      {selectedTask?.default_retrieval_level || "advanced"} retrieval
                    </span>
                  </div>
                  <h2 className="mt-3 text-xl font-black text-ink">
                    {selectedTask?.title || "Loading workflow"}
                  </h2>
                  <p className="mt-1 text-sm leading-6 text-[#5b6971]">{selectedTask?.description}</p>
                </div>
                <label className="flex items-center gap-2 text-xs font-bold text-[#52616b]">
                  <input
                    type="checkbox"
                    checked={publishToWiki}
                    onChange={(event) => setPublishToWiki(event.target.checked)}
                    className="h-4 w-4 accent-[#176b5c]"
                  />
                  Review for Wiki
                </label>
              </div>

              <textarea
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                placeholder="Define the research question or claim to investigate..."
                rows={5}
                className="focus-ring mt-5 w-full resize-y rounded-md border border-[#ccd7d3] bg-[#fbfcfb] p-4 text-sm leading-6 text-ink placeholder:text-[#8a979d]"
              />
              <label className="mt-3 flex flex-wrap items-center gap-2 text-xs font-bold text-[#52616b]">
                Request limit
                <input
                  type="number"
                  min={1}
                  max={60}
                  step={1}
                  value={requestLimit}
                  aria-invalid={!validLimit}
                  onChange={(event) => setRequestLimit(event.target.value)}
                  className="focus-ring h-8 w-20 rounded-md border border-[#ccd7d3] bg-white px-2 text-ink"
                />
              </label>
              <div className="mt-3 grid gap-3 sm:flex sm:flex-wrap sm:items-center sm:justify-between">
                <div className="grid min-w-0 gap-2 sm:flex sm:flex-1 sm:flex-wrap">
                  {selectedTask?.suggested_questions.slice(0, 2).map((suggestion) => (
                    <button
                      key={suggestion}
                      onClick={() => setQuestion(suggestion)}
                      className="focus-ring w-full max-w-full truncate rounded-md border border-[#dde4e0] bg-[#f7faf8] px-3 py-2 text-left text-xs font-semibold text-[#52616b] hover:border-[#9fc8b7] hover:text-[#176b5c] sm:w-auto sm:max-w-sm"
                      title={suggestion}
                    >
                      {suggestion}
                    </button>
                  ))}
                </div>
                <Button onClick={runTask} disabled={!selectedTask || question.trim().length < 2 || !validLimit || runMutation.isPending}>
                  {runMutation.isPending ? <CircleDashed className="animate-spin" size={17} /> : <Play size={17} />}
                  {runMutation.isPending ? "Running harness" : "Run workflow"}
                </Button>
              </div>
              {runMutation.isError ? (
                <p className="mt-3 rounded-md border border-[#efc5bb] bg-[#fff4f1] p-3 text-sm text-[#9b3d2c]">
                  {runMutation.error instanceof Error ? runMutation.error.message : "The workflow could not run."}
                </p>
              ) : null}
            </div>

            {jobQuery.isError ? (
              <p role="alert" className="p-5 text-sm text-[#9b3d2c]">Could not load this run.</p>
            ) : null}
            {job ? (
              <div className="border-b border-[#e1e7e4] p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="break-words text-base font-black text-ink">{job.title}</h2>
                    <p className="mt-1 text-xs text-[#52616b]" role="status">{jobLabels[job.status]}</p>
                  </div>
                  {job.status === "paused" ? (
                    <Button disabled={actionMutation.isPending} onClick={() => actionMutation.mutate({ id: job.id, action: "continue" })}>
                      <Play size={16} /> Continue
                    </Button>
                  ) : null}
                  {job.status === "awaiting_review" ? (
                    <div className="flex flex-wrap gap-2">
                      <Button disabled={actionMutation.isPending} onClick={() => actionMutation.mutate({ id: job.id, action: "approve" })}>
                        <CheckCircle2 size={16} /> Approve &amp; publish
                      </Button>
                      <button
                        type="button"
                        disabled={actionMutation.isPending}
                        onClick={() => actionMutation.mutate({ id: job.id, action: "reject" })}
                        className="focus-ring flex items-center gap-2 rounded-md border border-[#d5ddd8] bg-white px-3 py-2 text-sm font-bold text-[#52616b] hover:bg-[#f5f7f6] disabled:opacity-60"
                      >
                        <X size={16} /> Reject
                      </button>
                    </div>
                  ) : null}
                </div>
                {job.error || actionMutation.isError ? (
                  <p role="alert" className="mt-2 text-sm text-[#9b3d2c]">
                    {job.error || "Could not update this run. Check its current status and retry."}
                  </p>
                ) : null}
              </div>
            ) : null}
            {result ? <RunResult result={result} /> : !job ? <WorkflowPreview task={selectedTask} /> : null}
          </div>
        </section>

        <aside className="min-w-0 space-y-6">
          <div>
            <SectionLabel icon={Sparkles} label="Progressive skill activation" />
            <div className="mt-3 divide-y divide-[#e3e9e6] rounded-md border border-[#d5ddd8] bg-white">
              {selectedSkills.map((skill, index) => (
                <div key={skill.id} className="p-4">
                  <div className="flex items-start gap-3">
                    <span className="grid h-7 w-7 shrink-0 place-items-center rounded-md bg-[#e6f2ed] text-xs font-black text-[#176b5c]">
                      {index + 1}
                    </span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-sm font-black text-ink">{skill.name}</h3>
                        <span className="text-[10px] font-black uppercase text-[#7b898f]">{skill.category}</span>
                      </div>
                      <p className="mt-1 text-xs leading-5 text-[#617079]">{skill.description}</p>
                    </div>
                  </div>
                </div>
              ))}
              {skillsQuery.isLoading ? <LoadingLine text="Discovering skills" /> : null}
            </div>
          </div>

          {result ? (
            <>
              <Guardrails result={result} />
              <div>
                <SectionLabel icon={BookOpenCheck} label={`Evidence (${result.response.evidence.length})`} />
                <div className="mt-3 grid gap-3">
                  {result.response.evidence.map((item, index) => (
                    <EvidenceCard key={item.id} item={item} index={index + 1} />
                  ))}
                </div>
              </div>
            </>
          ) : null}
        </aside>
      </main>
    </div>
  );
}

function TaskButton({ task, active, onClick }: { task: TaskTemplate; active: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className={cn(
        "focus-ring w-full rounded-md border bg-white p-4 text-left transition",
        active
          ? "border-[#86bca8] shadow-[0_0_0_1px_#86bca8]"
          : "border-[#d7dfdb] hover:border-[#aabbb3]"
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <span className="text-sm font-black text-ink">{task.title}</span>
        <span className="rounded bg-[#edf3f0] px-2 py-1 text-[9px] font-black uppercase text-[#557068]">
          {task.default_mode.replace("_", " ")}
        </span>
      </div>
      <p className="mt-2 line-clamp-3 text-xs leading-5 text-[#617079]">{task.description}</p>
      <div className="mt-3 text-[10px] font-bold uppercase text-[#7b898f]">{task.skill_ids.length} skills</div>
    </button>
  );
}

function WorkflowPreview({ task }: { task?: TaskTemplate }) {
  return (
    <div className="p-5">
      <SectionLabel icon={Workflow} label="Execution plan" />
      <div className="mt-4 grid gap-3">
        {task?.pipeline.map((step, index) => (
          <div key={step} className="flex items-center gap-3 text-sm">
            <span className="grid h-7 w-7 shrink-0 place-items-center rounded-md border border-[#d8e1dd] bg-[#f6f9f7] text-xs font-black text-[#687782]">
              {index + 1}
            </span>
            <span className="font-semibold text-[#40515b]">{step}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function RunResult({ result }: { result: HarnessRun }) {
  return (
    <div>
      <div className="grid border-b border-[#e1e7e4] sm:grid-cols-4">
        <ResultMetric label="Status" value={result.status.replace("_", " ")} />
        <ResultMetric label="Confidence" value={`${Math.round(result.response.confidence_score * 100)}%`} />
        <ResultMetric label="Sources" value={String(result.budget.sources)} />
        <ResultMetric label="Runtime" value={`${(result.budget.elapsed_ms / 1000).toFixed(1)}s`} />
      </div>
      <div className="p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <SectionLabel icon={CheckCircle2} label="Final synthesis" />
          {result.wiki_page ? (
            <span className="rounded-md border border-[#c7d9d1] bg-[#eff7f3] px-3 py-1 text-xs font-black text-[#176b5c]">
              Wiki v{result.wiki_page.version} · {result.wiki_page.status}
            </span>
          ) : null}
        </div>
        <p className="mt-2 break-all text-xs text-[#687782]">{result.response.model_version}</p>
        <div className="mt-4 whitespace-pre-wrap text-[15px] leading-7 text-[#263844]">{result.response.answer}</div>
      </div>
      <div className="border-t border-[#e1e7e4] p-5">
        <SectionLabel icon={Workflow} label="Execution trace" />
        {result.budget.requests_by_tool ? (
          <div className="mt-3 flex flex-wrap gap-2">
            <Badge>{result.budget.tool_calls} HTTP calls</Badge>
            <Badge>{result.budget.denied_calls ?? 0} blocked</Badge>
            <Badge>{result.budget.retries} model fallbacks</Badge>
            {result.budget.model_input_tokens != null ? <Badge>{result.budget.model_input_tokens} input tokens</Badge> : null}
            {result.budget.model_output_tokens != null ? <Badge>{result.budget.model_output_tokens} output tokens</Badge> : null}
          </div>
        ) : null}
        <div className="mt-4 grid gap-2 md:grid-cols-2">
          {result.response.trace.map((step, index) => (
            <div key={`${step.name}-${index}`} className="flex gap-3 rounded-md border border-[#e1e7e4] bg-[#f8faf9] p-3">
              <span className="grid h-7 w-7 shrink-0 place-items-center rounded-md bg-[#dff0e8] text-xs font-black text-[#176b5c]">
                {index + 1}
              </span>
              <div className="min-w-0">
                <div className="text-xs font-black text-ink">{step.name.replaceAll("_", " ")}</div>
                <div className="mt-1 text-[10px] font-semibold text-[#718087]">
                  {step.status}{step.elapsed_ms != null ? ` · ${step.elapsed_ms} ms` : ""}
                </div>
                {typeof step.metadata.provider === "string" ? (
                  <div className="mt-1 break-words text-xs font-bold text-[#52616b]">
                    {step.metadata.provider}{typeof step.metadata.model === "string" ? ` · ${step.metadata.model}` : ""}
                  </div>
                ) : null}
                <p className="mt-1 break-words text-xs text-[#52616b]">{step.detail}</p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function Guardrails({ result }: { result: HarnessRun }) {
  return (
    <div>
      <SectionLabel icon={ShieldCheck} label="Harness guardrails" />
      <div className="mt-3 divide-y divide-[#e3e9e6] rounded-md border border-[#d5ddd8] bg-white">
        {result.guardrails.map((item) => (
          <div key={item.name} className="p-3">
            <div className="flex items-center justify-between gap-3">
              <span className="text-xs font-black capitalize text-ink">{item.name}</span>
              <span className={cn("text-[10px] font-black uppercase", guardrailColor(item.status))}>{item.status}</span>
            </div>
            <p className="mt-1 text-xs leading-5 text-[#687782]">{item.detail}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

function SectionLabel({ icon: Icon, label }: { icon: typeof Workflow; label: string }) {
  return (
    <div className="flex items-center gap-2 text-xs font-black uppercase text-[#5d6e76]">
      <Icon size={15} className="text-[#176b5c]" /> {label}
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-20 rounded-md border border-[#d6dfda] bg-white px-3 py-2">
      <div className="text-[9px] font-black uppercase text-[#7a8991]">{label}</div>
      <div className="mt-1 text-sm font-black text-ink">{value}</div>
    </div>
  );
}

function ResultMetric({ label, value }: { label: string; value: string }) {
  return (
    <div className="border-b border-[#e1e7e4] p-4 last:border-b-0 sm:border-b-0 sm:border-r sm:last:border-r-0">
      <div className="text-[10px] font-black uppercase text-[#7a8991]">{label}</div>
      <div className="mt-1 text-sm font-black capitalize text-ink">{value}</div>
    </div>
  );
}

function LoadingLine({ text }: { text: string }) {
  return (
    <div className="flex items-center gap-2 p-4 text-xs font-semibold text-[#687782]">
      <CircleDashed className="animate-spin" size={15} /> {text}
    </div>
  );
}

function guardrailColor(status: "passed" | "warning" | "blocked") {
  if (status === "passed") return "text-[#176b5c]";
  if (status === "warning") return "text-[#a76a13]";
  return "text-[#b94c36]";
}
