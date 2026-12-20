"use client";

import { CheckCircle2, CircleAlert, Gauge } from "lucide-react";
import { Badge, Card, ErrorNote, PageLoading } from "@/components/ui";
import { useWorkspace } from "@/components/workspace-shell";
import { dateTime, humanize, num } from "@/lib/format";
import { useResource } from "@/lib/hooks";
import type { UsageResponse } from "@/lib/types";

function formatProps(p: Record<string, unknown>): string {
  return Object.entries(p)
    .filter(([, v]) => v !== null && v !== undefined && v !== "")
    .map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join("  ");
}

export function UsageView() {
  const ws = useWorkspace();
  const { data, error } = useResource<UsageResponse>(`/api/workspaces/${ws.id}/usage`, { pollMs: 10000 });

  if (error && !data) return <ErrorNote className="m-6">{error}</ErrorNote>;
  if (!data) return <PageLoading label="Loading usage…" />;

  return (
    <div className="mx-auto w-full max-w-5xl space-y-5 px-4 py-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-zinc-900">Usage</h1>
          <p className="text-sm text-zinc-500">Metered events for {ws.name}, reported to Meterline for billing.</p>
        </div>
        {data.meterline_configured ? (
          <Badge tone="green" className="text-xs">
            <CheckCircle2 className="size-3.5" /> Meterline connected · {data.pending_events} pending
          </Badge>
        ) : (
          <Badge tone="amber" className="text-xs" title="Set METERLINE_API_KEY on the backend to forward events">
            <CircleAlert className="size-3.5" /> Meterline not configured · {data.pending_events} queued locally
          </Badge>
        )}
      </div>

      {data.totals.length ? (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {data.totals.map((t) => (
            <Card key={t.metric} className="p-4">
              <div className="text-2xl font-semibold text-zinc-900 tabular-nums">{num(t.quantity)}</div>
              <div className="mt-0.5 text-xs text-zinc-500">{t.label || humanize(t.metric)}</div>
              <div className="mt-1 font-mono text-[10px] text-zinc-400">{t.metric}</div>
            </Card>
          ))}
        </div>
      ) : (
        <Card className="flex items-center gap-3 p-6 text-sm text-zinc-500">
          <Gauge className="size-5" /> No usage recorded yet. Run a comparison to generate metered events.
        </Card>
      )}

      {data.events.length > 0 && (
        <Card className="overflow-hidden">
          <div className="border-b border-zinc-100 px-4 py-2.5 text-sm font-medium text-zinc-800">Recent events</div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-zinc-50 text-left text-xs text-zinc-500">
                <tr>
                  <th className="px-4 py-2 font-medium">When</th>
                  <th className="px-4 py-2 font-medium">Metric</th>
                  <th className="px-4 py-2 text-right font-medium">Quantity</th>
                  <th className="px-4 py-2 font-medium">Properties</th>
                  <th className="px-4 py-2 font-medium">Sent</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100">
                {data.events.map((e) => (
                  <tr key={e.id}>
                    <td className="px-4 py-2 text-xs whitespace-nowrap text-zinc-600">{dateTime(e.occurred_at)}</td>
                    <td className="px-4 py-2 font-mono text-xs text-zinc-800">{e.metric}</td>
                    <td className="px-4 py-2 text-right tabular-nums">{num(e.quantity)}</td>
                    <td className="max-w-md truncate px-4 py-2 font-mono text-[11px] text-zinc-500" title={formatProps(e.properties)}>
                      {formatProps(e.properties)}
                    </td>
                    <td className="px-4 py-2 text-xs whitespace-nowrap">
                      {e.sent_at ? <span className="text-emerald-700">{dateTime(e.sent_at)}</span> : <span className="text-zinc-400">pending</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
