"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { createContext, useContext, type ReactNode } from "react";
import { useSession } from "@/lib/session";
import type { WorkspaceOut } from "@/lib/types";
import { AppNav } from "./app-nav";
import { ErrorNote, PageLoading } from "./ui";

const WorkspaceContext = createContext<WorkspaceOut | null>(null);

export function useWorkspace(): WorkspaceOut {
  const ws = useContext(WorkspaceContext);
  if (!ws) throw new Error("useWorkspace must be used inside WorkspaceShell");
  return ws;
}

export function WorkspaceShell({ children }: { children: ReactNode }) {
  const { workspaceId } = useParams<{ workspaceId: string }>();
  const { user, loading, error, workspace } = useSession();

  if (loading) return <PageLoading />;
  if (error || !user)
    return (
      <div className="mx-auto mt-24 max-w-md px-4">
        <ErrorNote>{error ?? "Not signed in."}</ErrorNote>
      </div>
    );
  const ws = workspace(workspaceId);
  if (!ws)
    return (
      <div className="mx-auto mt-24 max-w-md space-y-3 px-4 text-sm text-zinc-600">
        <ErrorNote>Workspace not found, or you don&apos;t have access to it.</ErrorNote>
        {user.workspaces[0] && (
          <Link className="text-brand-700 underline" href={`/w/${user.workspaces[0].id}`}>
            Go to {user.workspaces[0].name}
          </Link>
        )}
      </div>
    );

  return (
    <WorkspaceContext.Provider value={ws}>
      <AppNav workspace={ws} />
      <main className="flex min-h-0 flex-1 flex-col">{children}</main>
    </WorkspaceContext.Provider>
  );
}
