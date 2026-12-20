"use client";

import { BarChart3, FileStack, FlaskConical, LogOut, Users } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { WorkspaceOut } from "@/lib/types";
import { RoleBadge } from "./badges";
import { Logo } from "./logo";
import { cx } from "./ui";

export function AppNav({ workspace }: { workspace: WorkspaceOut }) {
  const { user, refresh } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const [busy, setBusy] = useState(false);
  const base = `/w/${workspace.id}`;
  const links = [
    { href: base, label: "Comparisons", icon: FileStack, active: pathname === base || pathname.startsWith(`${base}/c/`) },
    { href: `${base}/members`, label: "Members", icon: Users, active: pathname.startsWith(`${base}/members`) },
    { href: `${base}/usage`, label: "Usage", icon: BarChart3, active: pathname.startsWith(`${base}/usage`) },
    { href: "/evals", label: "Evals", icon: FlaskConical, active: false },
  ];

  async function switchTo(value: string) {
    if (value === "__new") {
      const name = window.prompt("Name for the new workspace");
      if (!name?.trim()) return;
      setBusy(true);
      try {
        const ws = await api<WorkspaceOut>("/api/workspaces", { method: "POST", json: { name } });
        await refresh();
        router.push(`/w/${ws.id}`);
      } catch (e) {
        window.alert(errorMessage(e));
      } finally {
        setBusy(false);
      }
      return;
    }
    router.push(`/w/${value}`);
  }

  async function signOut() {
    await api("/api/auth/logout", { method: "POST", allowAnonymous: true }).catch(() => undefined);
    // Full navigation on sign-out so no cached workspace data survives in memory.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.href = "/login";
  }

  return (
    <header className="sticky top-0 z-30 border-b border-zinc-200 bg-white/95 backdrop-blur">
      <div className="flex h-12 min-w-0 items-center gap-2 px-4 sm:gap-3">
        <Logo href={base} />
        <span className="hidden text-zinc-300 sm:inline">/</span>
        <select
          aria-label="Workspace"
          className="min-w-0 max-w-28 truncate rounded-md sm:max-w-48 border-0 bg-transparent py-1 pr-7 pl-1 text-sm font-medium text-zinc-800 hover:bg-zinc-100 focus:ring-2 focus:ring-brand-500/20"
          value={workspace.id}
          disabled={busy}
          onChange={(e) => void switchTo(e.target.value)}
        >
          {user?.workspaces.map((w) => (
            <option key={w.id} value={w.id}>
              {w.name}
            </option>
          ))}
          <option value="__new">+ New workspace…</option>
        </select>
        <span className="hidden shrink-0 sm:inline-flex">
          <RoleBadge role={workspace.role} />
        </span>
        <nav className="flex min-w-0 items-center gap-0.5 overflow-x-auto sm:ml-2">
          {links.map(({ href, label, icon: Icon, active }) => (
            <Link
              key={href}
              href={href}
              className={cx(
                "flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-sm whitespace-nowrap",
                active ? "bg-zinc-100 font-medium text-zinc-900" : "text-zinc-600 hover:bg-zinc-50 hover:text-zinc-900",
              )}
            >
              <Icon className="size-4" />
              <span className="hidden sm:inline">{label}</span>
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex shrink-0 items-center gap-2">
          <span className="hidden text-sm text-zinc-500 md:inline">{user?.email}</span>
          <button
            onClick={() => void signOut()}
            className="flex items-center gap-1 rounded-md px-2 py-1.5 text-sm text-zinc-600 hover:bg-zinc-100"
            title="Sign out"
          >
            <LogOut className="size-4" />
            <span className="hidden sm:inline">Sign out</span>
          </button>
        </div>
      </div>
    </header>
  );
}

