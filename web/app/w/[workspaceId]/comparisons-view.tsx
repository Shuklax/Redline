"use client";

import { ComparisonList } from "@/components/comparison-list";
import { NewComparison } from "@/components/new-comparison";
import { ErrorNote, PageLoading } from "@/components/ui";
import { useWorkspace } from "@/components/workspace-shell";
import { useResource } from "@/lib/hooks";
import type { ComparisonSummary } from "@/lib/types";

const running = (cs: ComparisonSummary[]) => cs.some((c) => c.status !== "done" && c.status !== "failed");

export function ComparisonsView() {
  const ws = useWorkspace();
  const { data, error } = useResource<ComparisonSummary[]>(`/api/workspaces/${ws.id}/comparisons`, {
    pollMs: 2000,
    shouldPoll: running,
  });
  const canCreate = ws.role !== "viewer";

  return (
    <div className="mx-auto w-full max-w-6xl px-4 py-6">
      <div className="mb-4 flex items-end justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-zinc-900">Comparisons</h1>
          <p className="text-sm text-zinc-500">
            {ws.name} · {data ? `${data.length} comparison${data.length === 1 ? "" : "s"}` : "loading"}
          </p>
        </div>
      </div>
      <div className={canCreate ? "grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]" : ""}>
        <div className="min-w-0">
          {error && <ErrorNote className="mb-3">{error}</ErrorNote>}
          {data ? <ComparisonList items={data} workspaceId={ws.id} /> : !error && <PageLoading />}
        </div>
        {canCreate && (
          <aside className="lg:sticky lg:top-16 lg:self-start">
            <NewComparison workspaceId={ws.id} />
          </aside>
        )}
      </div>
      {!canCreate && (
        <p className="mt-4 text-xs text-zinc-500">You have view-only access to this workspace. Ask an owner for the reviewer role to upload documents.</p>
      )}
    </div>
  );
}
