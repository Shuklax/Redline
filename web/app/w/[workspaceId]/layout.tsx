import { Suspense } from "react";
import { PageLoading } from "@/components/ui";
import { WorkspaceShell } from "@/components/workspace-shell";
import { SessionProvider } from "@/lib/session";

export default function WorkspaceLayout({ children }: LayoutProps<"/w/[workspaceId]">) {
  return (
    <SessionProvider>
      <Suspense fallback={<PageLoading />}>
        <WorkspaceShell>{children}</WorkspaceShell>
      </Suspense>
    </SessionProvider>
  );
}
