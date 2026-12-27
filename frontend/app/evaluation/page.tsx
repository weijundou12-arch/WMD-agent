"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, BarChart3, Clock, ShieldCheck } from "lucide-react";
import { getRetrievalReport, listEvalRuns, runEvaluation } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

const profileLabels = {
  lexical: "BM25 baseline",
  hybrid: "BM25 + dense",
  cross_encoder: "Model reranking"
};
const number = new Intl.NumberFormat("en", { maximumFractionDigits: 3 });
const percent = new Intl.NumberFormat("en", { style: "percent", maximumFractionDigits: 1 });

export default function EvaluationPage() {
  const queryClient = useQueryClient();
  const { data } = useQuery({ queryKey: ["eval-runs"], queryFn: listEvalRuns });
  const { data: report, isPending: reportPending, isError: reportError } = useQuery({
    queryKey: ["retrieval-benchmark"],
    queryFn: getRetrievalReport
  });
  const mutation = useMutation({
    mutationFn: runEvaluation,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["eval-runs"] })
  });
  const latest = data?.results?.[0];

  return (
    <div className="min-h-screen p-5">
      <div className="mx-auto max-w-7xl">
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-black text-ink">Evaluation Dashboard</h1>
          </div>
          <Button onClick={() => mutation.mutate()} disabled={mutation.isPending}>
            <BarChart3 size={17} />
            Capture runtime snapshot
          </Button>
        </div>

        <section className="border-y border-[#d9e0dd] bg-white py-5">
          <div className="px-5">
            <h2 className="text-base font-black text-ink">Retrieval benchmark</h2>
            {report ? (
              <p className="mt-1 text-sm text-[#52616b]">
                {report.dataset} · {report.cases} test queries · up to {report.candidate_limit} candidates per query ·
                {" "}{percent.format(report.pool_recall)} candidate pool recall
              </p>
            ) : null}
          </div>
          {report ? (
            <>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full min-w-[640px] text-left text-sm">
                  <thead className="border-y border-[#d9e0dd] bg-[#f5f8f6] text-xs text-[#52616b]">
                    <tr>
                      {["Strategy", `Recall@${report.depth}`, `MRR@${report.depth}`,
                        `nDCG@${report.depth}`, "P50 latency", "P95 latency",
                        "Embedding runs", "Reranked runs"].map((heading) => (
                        <th key={heading} scope="col" className="px-5 py-3">{heading}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#e3e9e6]">
                    {report.profiles.map((row) => (
                      <tr key={row.profile}>
                        <th scope="row" className="px-5 py-3 font-semibold text-ink">
                          {profileLabels[row.profile]}
                          {row.embedding_model ? <span className="block text-xs font-normal text-[#60717c]">{row.embedding_model}</span> : null}
                          {row.reranker_model ? <span className="block text-xs font-normal text-[#60717c]">{row.reranker_model}</span> : null}
                        </th>
                        <td className="px-5 py-3 tabular-nums">{percent.format(row.recall)}</td>
                        <td className="px-5 py-3 tabular-nums">{number.format(row.mrr)}</td>
                        <td className="px-5 py-3 tabular-nums">{number.format(row.ndcg)}</td>
                        <td className="px-5 py-3 tabular-nums">{number.format(row.p50_ms)} ms</td>
                        <td className="px-5 py-3 tabular-nums">{number.format(row.p95_ms)} ms</td>
                        <td className="px-5 py-3 tabular-nums">{row.dense_cases}/{report.cases}</td>
                        <td className="px-5 py-3 tabular-nums">{row.reranked_cases}/{report.cases}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {report.skipped.length ? (
                <p className="mt-3 px-5 text-xs text-[#687782]">
                  Skipped because providers were unconfigured: {report.skipped.map((item) => profileLabels[item]).join(", ")}.
                </p>
              ) : null}
            </>
          ) : (
            <p className="mt-3 px-5 text-sm text-[#687782]">
              {reportPending ? "Loading benchmark" : reportError ? "Could not load benchmark" : "No benchmark report yet"}
            </p>
          )}
        </section>

        <h2 className="mb-3 mt-6 text-base font-black text-ink">Runtime snapshot</h2>
        <div className="grid gap-4 md:grid-cols-4">
          <Metric icon={<ShieldCheck size={18} />} label="Mean evidence score" value={latest?.faithfulness} />
          <Metric icon={<Activity size={18} />} label="Runs with sources" value={latest?.citation_precision} />
          <Metric icon={<BarChart3 size={18} />} label="Runs above insufficient" value={latest?.answer_relevancy} />
          <Metric icon={<Clock size={18} />} label="Mean response latency" value={latest ? `${latest.mean_latency_ms} ms` : undefined} />
        </div>

        <section className="mt-5 rounded-md border border-[#d9e0dd] bg-white p-5 shadow-panel">
          <h2 className="mb-3 text-base font-black text-ink">Recent snapshots</h2>
          <div className="space-y-3">
            {(data?.results || []).map((run) => (
              <div key={run.id} className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#d9e0dd] p-3">
                <div>
                  <div className="font-bold text-ink">{run.id}</div>
                  <div className="text-xs text-[#60717c]">{new Date(run.created_at).toLocaleString()}</div>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Badge>{run.total_runs} runs</Badge>
                  <Badge>evidence score {run.faithfulness}</Badge>
                  <Badge>latency {run.mean_latency_ms} ms</Badge>
                </div>
              </div>
            ))}
            {!data?.results?.length ? <p className="text-sm text-[#60717c]">No evaluation runs yet.</p> : null}
          </div>
        </section>
      </div>
    </div>
  );
}

function Metric({
  icon,
  label,
  value
}: {
  icon: React.ReactNode;
  label: string;
  value?: number | string;
}) {
  const display = value === undefined ? "N/A" : typeof value === "string" ? value : percent.format(value);
  return (
    <div className="rounded-md border border-[#d9e0dd] bg-white p-5 shadow-panel">
      <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-md bg-[#e2f1eb] text-pine">{icon}</div>
      <div className="text-xs font-black uppercase text-[#60717c]">{label}</div>
      <div className="mt-2 text-2xl font-black text-ink">{display}</div>
    </div>
  );
}
