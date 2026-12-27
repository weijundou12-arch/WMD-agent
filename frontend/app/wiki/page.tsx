"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpenCheck,
  CheckCircle2,
  CircleDashed,
  ExternalLink,
  FilePlus2,
  LibraryBig,
  RefreshCw,
  ShieldCheck
} from "lucide-react";
import { EvidenceCard } from "@/components/evidence/evidence-card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { generateWikiPage, getWikiVersion, listWikiPages, listWikiVersions, publishWikiPage } from "@/lib/api";
import type { HarnessPolicy, WikiPage } from "@/lib/types";
import { cn } from "@/lib/utils";

const wikiPolicy: HarnessPolicy = {
  max_tool_calls: 36,
  max_sources: 12,
  max_retries: 3,
  max_runtime_seconds: 180,
  minimum_confidence: 0.7,
  require_citations: true,
  allow_web_fallback: true,
  human_review_for_write: true
};

export default function WikiPageView() {
  const queryClient = useQueryClient();
  const pagesQuery = useQuery({ queryKey: ["wiki-pages"], queryFn: listWikiPages });
  const [selectedSlug, setSelectedSlug] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const [generatedPage, setGeneratedPage] = useState<WikiPage | null>(null);
  const [taskId, setTaskId] = useState("agent-research-wiki");
  const [version, setVersion] = useState<number | null>(null);
  const pages = pagesQuery.data?.results || [];

  useEffect(() => {
    if (!selectedSlug && pages.length) setSelectedSlug(pages[0].slug);
  }, [pages, selectedSlug]);

  const latestPage = useMemo(
    () => generatedPage && generatedPage.slug === selectedSlug
      ? generatedPage
      : pages.find((page) => page.slug === selectedSlug) || generatedPage || pages[0],
    [generatedPage, pages, selectedSlug]
  );
  const versionsQuery = useQuery({
    queryKey: ["wiki-versions", latestPage?.slug],
    queryFn: () => listWikiVersions(latestPage!.slug),
    enabled: !!latestPage,
  });
  const historyQuery = useQuery({
    queryKey: ["wiki-version", latestPage?.slug, version],
    queryFn: () => getWikiVersion(latestPage!.slug, version!),
    enabled: !!latestPage && version != null && version !== latestPage.version,
  });
  const viewingHistory = version != null && version !== latestPage?.version;
  const selectedPage = viewingHistory ? historyQuery.data : latestPage;

  const generateMutation = useMutation({
    mutationFn: generateWikiPage,
    onSuccess: (page) => {
      setGeneratedPage(page);
      setSelectedSlug(page.slug);
      setVersion(null);
      queryClient.invalidateQueries({ queryKey: ["wiki-pages"] });
      queryClient.invalidateQueries({ queryKey: ["wiki-versions", page.slug] });
    }
  });

  const publishMutation = useMutation({
    mutationFn: publishWikiPage,
    onSuccess: (page) => {
      setGeneratedPage(page);
      queryClient.invalidateQueries({ queryKey: ["wiki-pages"] });
      queryClient.invalidateQueries({ queryKey: ["wiki-versions", page.slug] });
    }
  });

  function generate(topic = question, task = taskId) {
    if (topic.trim().length < 2 || generateMutation.isPending) return;
    generateMutation.mutate({
      question: topic.trim(),
      task_id: task,
      selected_skill_ids: [],
      language: "zh",
      filters: { study_type: [], open_access_only: false },
      conversation_history: [],
      policy: wikiPolicy,
      publish_to_wiki: true
    });
  }

  return (
    <div className="min-h-screen bg-[#eef2ef]">
      <header className="border-b border-[#d4ddd8] bg-[#fbfcfb]">
        <div className="mx-auto max-w-[1680px] px-5 py-6 lg:px-7">
          <div className="flex items-center gap-2 text-xs font-black uppercase text-[#176b5c]">
            <LibraryBig size={15} /> Evidence knowledge space
          </div>
          <div className="mt-2 flex flex-wrap items-end justify-between gap-5">
            <div>
              <h1 className="text-3xl font-black text-ink">LLM Wiki</h1>
              <p className="mt-2 max-w-3xl text-sm leading-6 text-[#586872]">
                Turn a completed research run into a reviewable page with stable versions, source trace,
                activated skills, and claim-level evidence beside the document.
              </p>
            </div>
            <div className="flex items-center gap-2 rounded-md border border-[#d4ddd8] bg-white px-3 py-2 text-xs font-bold text-[#5b6971]">
              <ShieldCheck size={15} className="text-[#176b5c]" /> Draft first · human review before publish
            </div>
          </div>
        </div>
      </header>

      <main className="mx-auto grid max-w-[1680px] gap-5 p-5 lg:grid-cols-[280px_minmax(0,1fr)_360px] lg:p-7">
        <aside className="min-w-0">
          <SectionLabel icon={BookOpenCheck} label={`Pages (${pages.length})`} />
          <div className="mt-3 grid gap-2">
            {pages.map((page) => (
              <button
                key={page.slug}
                onClick={() => {
                  setSelectedSlug(page.slug);
                  setGeneratedPage(null);
                  setVersion(null);
                }}
                className={cn(
                  "focus-ring w-full rounded-md border bg-white p-4 text-left",
                  selectedPage?.slug === page.slug
                    ? "border-[#86bca8] shadow-[0_0_0_1px_#86bca8]"
                    : "border-[#d7dfdb] hover:border-[#aabbb3]"
                )}
              >
                <div className="flex items-start justify-between gap-3">
                  <span className="line-clamp-2 text-sm font-black leading-5 text-ink">{page.title}</span>
                  <span className="rounded bg-[#edf3f0] px-2 py-1 text-[9px] font-black uppercase text-[#557068]">
                    v{page.version}
                  </span>
                </div>
                <p className="mt-2 line-clamp-3 text-xs leading-5 text-[#617079]">{page.summary}</p>
                <div className="mt-3 flex items-center justify-between text-[10px] font-black uppercase">
                  <span className={page.status === "published" ? "text-[#176b5c]" : "text-[#a76a13]"}>{page.status}</span>
                  <span className="text-[#7b898f]">{Math.round(page.confidence_score * 100)}%</span>
                </div>
              </button>
            ))}
            {pagesQuery.isLoading ? <LoadingLine text="Loading wiki pages" /> : null}
            {pagesQuery.isError ? <p className="text-sm text-[#a64131]">Wiki could not be loaded.</p> : null}
            {!pagesQuery.isLoading && !pages.length ? (
              <div className="rounded-md border border-dashed border-[#cbd6d1] bg-[#f7faf8] p-5 text-sm leading-6 text-[#687782]">
                No pages yet. Build the first evidence topic from the composer.
              </div>
            ) : null}
          </div>
        </aside>

        <section className="min-w-0 space-y-5">
          <div className="rounded-md border border-[#d5ddd8] bg-white p-4 shadow-panel">
            <div className="flex items-center gap-2 text-xs font-black uppercase text-[#5d6e76]">
              <FilePlus2 size={15} className="text-[#176b5c]" /> Build or refresh a topic
            </div>
            <div className="mt-3 flex flex-col gap-3 sm:flex-row">
              <select
                aria-label="Research task"
                value={taskId}
                onChange={(event) => setTaskId(event.target.value)}
                className="focus-ring h-11 min-w-0 rounded-md border border-[#ccd7d3] bg-[#fbfcfb] px-3 text-sm text-ink"
              >
                <option value="agent-research-wiki">Agent Engineering</option>
                <option value="wiki-topic-builder">General Evidence</option>
              </select>
              <input
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") generate();
                }}
                placeholder="Topic or evidence question..."
                className="focus-ring h-11 min-w-0 flex-1 rounded-md border border-[#ccd7d3] bg-[#fbfcfb] px-4 text-sm text-ink placeholder:text-[#8a979d]"
              />
              <Button onClick={() => generate()} disabled={question.trim().length < 2 || generateMutation.isPending}>
                {generateMutation.isPending ? <CircleDashed className="animate-spin" size={17} /> : <RefreshCw size={17} />}
                {generateMutation.isPending ? "Researching" : "Generate page"}
              </Button>
            </div>
            {generateMutation.isError ? (
              <p className="mt-3 text-sm text-[#a64131]">
                {generateMutation.error instanceof Error ? generateMutation.error.message : "Page generation failed."}
              </p>
            ) : null}
          </div>

          {latestPage ? (
            <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
              <label className="flex items-center gap-2 font-semibold text-[#52616b]">
                Revision
                <select
                  value={viewingHistory ? version! : ""}
                  onChange={(event) => setVersion(event.target.value ? Number(event.target.value) : null)}
                  className="focus-ring rounded-md border border-[#ccd7d3] bg-white px-2 py-2 text-ink"
                >
                  <option value="">Latest (v{latestPage.version})</option>
                  {versionsQuery.data?.filter((item) => item.version !== latestPage.version).map((item) => (
                    <option key={item.version} value={item.version}>v{item.version} · {isoDate(item.updated_at)}</option>
                  ))}
                </select>
              </label>
              <Button
                variant="secondary"
                onClick={() => generate(latestPage.question, latestPage.task_id)}
                disabled={generateMutation.isPending || publishMutation.isPending}
              >
                <RefreshCw size={16} /> Research again
              </Button>
            </div>
          ) : null}
          {selectedPage ? (
            <article className="rounded-md border border-[#d5ddd8] bg-white shadow-panel">
              <div className="border-b border-[#e1e7e4] p-6">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={selectedPage.confidence === "strong" ? "strong" : "neutral"}>
                    {selectedPage.confidence} {selectedPage.task_id === "agent-research-wiki" ? "coverage" : "evidence"}
                  </Badge>
                  <span className="text-xs font-bold text-[#687782]">Version {selectedPage.version}</span>
                  <span className="text-xs font-bold text-[#687782]">{isoDate(selectedPage.updated_at)}</span>
                </div>
                <h2 className="mt-4 text-2xl font-black leading-tight text-ink">{selectedPage.title}</h2>
                <p className="mt-3 text-[15px] leading-7 text-[#52616b]">{selectedPage.summary}</p>
                <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap gap-2">
                    {selectedPage.tags.slice(0, 6).map((tag) => (
                      <span key={tag} className="rounded bg-[#f0f4f2] px-2 py-1 text-[10px] font-bold text-[#617079]">
                        {tag}
                      </span>
                    ))}
                  </div>
                  {selectedPage.status === "draft" && !viewingHistory && selectedPage.confidence !== "insufficient" ? (
                    <Button
                      variant="secondary"
                      onClick={() => publishMutation.mutate({ slug: selectedPage.slug, version: selectedPage.version })}
                      disabled={publishMutation.isPending || generateMutation.isPending}
                    >
                      <CheckCircle2 size={16} /> Publish reviewed page
                    </Button>
                  ) : selectedPage.status === "published" ? (
                    <span className="inline-flex items-center gap-2 text-xs font-black text-[#176b5c]">
                      <CheckCircle2 size={16} /> Published
                    </span>
                  ) : <span className="text-xs font-bold text-[#a76a13]">Draft</span>}
                </div>
                {publishMutation.isError ? <p className="mt-3 text-sm text-[#a64131]">{publishMutation.error.message}</p> : null}
              </div>

              <div className="divide-y divide-[#e1e7e4]">
                {selectedPage.sections.map((section) => (
                  <section key={section.id} className="p-6">
                    <h3 className="text-lg font-black text-ink">{section.heading}</h3>
                    <div className="mt-3 whitespace-pre-wrap text-[15px] leading-7 text-[#30424c]">{section.content}</div>
                    {section.citation_ids.length ? (
                      <div className="mt-4 flex flex-wrap gap-3 text-xs font-bold text-[#176b5c]">
                        {section.citation_ids.map((id) => (
                          <a className="focus-ring underline" key={id} href={`#source-${id}`}>
                            [{selectedPage.evidence.findIndex((item) => item.id === id) + 1}]
                          </a>
                        ))}
                      </div>
                    ) : null}
                  </section>
                ))}
              </div>

              <footer className="border-t border-[#e1e7e4] bg-[#f7faf8] p-4 text-xs text-[#687782]">
                Source trace: <span className="font-mono font-bold text-ink">{selectedPage.source_trace_id}</span> · Task: {selectedPage.task_id}
                {selectedPage.model_version ? <p className="mt-2 break-words">Synthesis: {selectedPage.model_version}</p> : null}
                {selectedPage.research_trace?.length ? (
                  <details className="mt-3">
                    <summary className="focus-ring cursor-pointer font-bold text-[#176b5c]">Research trace</summary>
                    <ol className="mt-2 grid gap-2">
                      {selectedPage.research_trace.map((step, index) => (
                        <li key={index}><strong>{step.name}</strong> · {step.status} · {step.detail}</li>
                      ))}
                    </ol>
                  </details>
                ) : null}
                {selectedPage.source_workflow_id ? (
                  <Link
                    className="focus-ring mt-2 block w-fit font-bold text-[#176b5c] underline"
                    href={`/workflows?job=${encodeURIComponent(selectedPage.source_workflow_id)}`}
                  >
                    Open research run
                  </Link>
                ) : null}
              </footer>
            </article>
          ) : (
            <div className="grid min-h-96 place-items-center rounded-md border border-dashed border-[#cbd6d1] bg-white text-sm text-[#687782]">
              {historyQuery.isError ? "This revision could not be loaded."
                : viewingHistory ? "Loading revision..." : "Select a page or generate a new evidence topic."}
            </div>
          )}
        </section>

        <aside className="min-w-0">
          <SectionLabel icon={ExternalLink} label={`Source review (${selectedPage?.evidence.length || 0})`} />
          <div className="mt-3 grid gap-3">
            {selectedPage?.evidence.map((item, index) => (
              <div key={item.id} id={`source-${item.id}`} className="scroll-mt-20">
                <EvidenceCard item={item} index={index + 1} />
              </div>
            ))}
            {selectedPage && !selectedPage.evidence.length ? (
              <div className="rounded-md border border-[#edc6bd] bg-[#fff5f2] p-4 text-sm leading-6 text-[#934331]">
                This draft has no verifiable evidence and should not be published.
              </div>
            ) : null}
          </div>
        </aside>
      </main>
    </div>
  );
}

function SectionLabel({ icon: Icon, label }: { icon: typeof BookOpenCheck; label: string }) {
  return (
    <div className="flex items-center gap-2 text-xs font-black uppercase text-[#5d6e76]">
      <Icon size={15} className="text-[#176b5c]" /> {label}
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

function isoDate(value: string) {
  return value.slice(0, 10);
}
