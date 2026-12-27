"use client";

import { useQuery } from "@tanstack/react-query";
import { apiBaseUrl, getModelRoutes } from "@/lib/api";
import { Badge } from "@/components/ui/badge";

const providers = { primary: "Primary", anthropic: "Claude", gemini: "Gemini" };
const stageLabels = {
  planning: "Query planning",
  basic: "Basic answer",
  advanced: "Advanced answer",
  verification: "Claim verification"
};

export default function SettingsPage() {
  const { data: runtime, isLoading, isError } = useQuery({
    queryKey: ["model-routes"],
    queryFn: getModelRoutes
  });

  return (
    <div className="min-h-screen p-5">
      <div className="mx-auto max-w-5xl">
        <div className="mb-5 flex flex-wrap items-end justify-between gap-2">
          <h1 className="text-2xl font-black text-ink">Runtime settings</h1>
          <span className="break-all font-mono text-xs text-[#60717c]">{apiBaseUrl}</span>
        </div>
        {isLoading ? <p role="status" className="text-sm text-[#60717c]">Loading model routes</p> : null}
        {isError ? <p role="alert" className="text-sm text-[#9b3d2c]">Could not load runtime settings.</p> : null}
        {runtime ? (
          <>
            <section className="border-y border-[#d9e0dd] bg-white">
              <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-4">
                <h2 className="text-sm font-black text-ink">Text model routes</h2>
                <span className="text-xs text-[#60717c]">
                  Primary protocol · {runtime.primary_protocol === "responses" ? "Responses" : "Chat Completions"}
                </span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[560px] text-left text-sm">
                  <thead className="border-y border-[#d9e0dd] bg-[#f5f8f6] text-xs text-[#52616b]">
                    <tr>
                      {["Stage", "Provider", "Model", "Credentials", "Medical scope"].map((label) => (
                        <th key={label} scope="col" className="px-4 py-3">{label}</th>
                      ))}
                    </tr>
                  </thead>
                  {runtime.stages.map(({ stage, targets }) => (
                    <tbody key={stage} className="border-b border-[#e3e9e6] last:border-b-0">
                      {targets.map((target, index) => (
                        <tr key={`${target.provider}-${target.model}`}>
                          {index === 0 ? (
                            <th scope="rowgroup" rowSpan={targets.length} className="px-4 py-3 align-top font-bold text-ink">
                              {stageLabels[stage]}
                            </th>
                          ) : null}
                          <td className="px-4 py-3">{providers[target.provider]}{index > 0 ? ` · Fallback ${index}` : ""}</td>
                          <td className="px-4 py-3 font-mono text-xs">{target.model}</td>
                          <td className="px-4 py-3">
                            <Badge tone={target.configured ? "strong" : "neutral"}>
                              {target.configured ? "Configured" : "Unconfigured"}
                            </Badge>
                          </td>
                          <td className="px-4 py-3 text-xs">{target.medical_allowed ? "Allowed" : "Blocked"}</td>
                        </tr>
                      ))}
                    </tbody>
                  ))}
                </table>
              </div>
            </section>
            <section className="mt-5 border-y border-[#d9e0dd] bg-white px-4 py-4">
              <h2 className="text-sm font-black text-ink">Retrieval models</h2>
              <dl className="mt-2 divide-y divide-[#e3e9e6]">
                {Object.entries(runtime.retrieval).map(([name, target]) => (
                  <div key={name} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3 text-sm">
                    <dt className="min-w-24 font-semibold capitalize">{name}</dt>
                    <dd className="min-w-0 break-all font-mono text-xs">{target.model}</dd>
                    <dd><Badge tone={target.configured ? "strong" : "neutral"}>{target.configured ? "Configured" : "Unconfigured"}</Badge></dd>
                  </div>
                ))}
              </dl>
            </section>
          </>
        ) : null}
      </div>
    </div>
  );
}
