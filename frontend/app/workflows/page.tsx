"use client";

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  BookOpenCheck,
  CheckCircle2,
  CircleDashed,
  LibraryBig,
  Play,
  ShieldCheck,
  Sparkles,
  Workflow
} from "lucide-react";
import { EvidenceCard } from "@/components/evidence/evidence-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { listSkills, listTasks, runHarness } from "@/lib/api";
import type { HarnessPolicy, HarnessRun, TaskTemplate } from "@/lib/types";
import { cn } from "@/lib/utils";

const policy: HarnessPolicy = {
  max_tool_calls: 18,
  max_sources: 12,
  max_retries: 3,
  max_runtime_seconds: 180,
  minimum_confidence: 0.7,
  require_citations: true,
  allow_web_fallback: true,
  human_review_for_write: true
};

export default function WorkflowsPage() {
  const tasksQuery = useQuery({ queryKey: ["task-templates"], queryFn: listTasks });
  const skillsQuery = useQuery({ queryKey: ["skills"], queryFn: listSkills });
  const [taskId, setTaskId] = useState("deep-research-brief");
  const [question, setQuestion] = useState("");
  const [publishToWiki, setPublishToWiki] = useState(true);
  const [result, setResult] = useState<HarnessRun | null>(null);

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

  const runMutation = useMutation({
    mutationFn: runHarness,
    onSuccess: setResult
  });

  function runTask() {
    if (!selectedTask || question.trim().length < 2) return;
    runMutation.mutate({
      question: question.trim(),
      task_id: selectedTask.id,
      selected_skill_ids: [],
      language: "zh",
      filters: { study_type: [], open_access_only: false },
      conversation_history: [],
      policy,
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
              Select a durable task, progressively activate only the skills it needs, and keep every
              retrieval, guardrail, budget decision, and knowledge artifact in one run.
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
                  setResult(null);
                }}
              />
            ))}
            {tasksQuery.isLoading ? <LoadingLine text="Loading task templates" /> : null}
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
                  Create wiki draft
                </label>
              </div>

              <textarea
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                placeholder="Define the research question or claim to investigate..."
                rows={5}
                className="focus-ring mt-5 w-full resize-y rounded-md border border-[#ccd7d3] bg-[#fbfcfb] p-4 text-sm leading-6 text-ink placeholder:text-[#8a979d]"
              />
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
                <Button onClick={runTask} disabled={!selectedTask || question.trim().length < 2 || runMutation.isPending}>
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

            {result ? <RunResult result={result} /> : <WorkflowPreview task={selectedTask} />}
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
                  {result.response.evidence.slice(0, 4).map((item, index) => (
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
        <div className="mt-4 whitespace-pre-wrap text-[15px] leading-7 text-[#263844]">{result.response.answer}</div>
      </div>
      <div className="border-t border-[#e1e7e4] p-5">
        <SectionLabel icon={Workflow} label="Completed route" />
        <div className="mt-4 grid gap-2 md:grid-cols-2">
          {result.plan.map((step, index) => (
            <div key={step.id} className="flex gap-3 rounded-md border border-[#e1e7e4] bg-[#f8faf9] p-3">
              <span className="grid h-7 w-7 shrink-0 place-items-center rounded-md bg-[#dff0e8] text-xs font-black text-[#176b5c]">
                {index + 1}
              </span>
              <div className="min-w-0">
                <div className="text-xs font-black text-ink">{step.label}</div>
                <div className="mt-1 truncate text-[10px] font-semibold text-[#718087]">{step.skill_id || step.status}</div>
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
