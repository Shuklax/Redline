"use client";

import { Trash2, UserPlus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { RoleBadge } from "@/components/badges";
import { Button, Card, ErrorNote, Field, PageLoading, cx, inputClass } from "@/components/ui";
import { useWorkspace } from "@/components/workspace-shell";
import { api, errorMessage } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useResource } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { MemberOut, Role } from "@/lib/types";

const ROLES: { value: Role; label: string; hint: string }[] = [
  { value: "viewer", label: "Viewer", hint: "Read comparisons and findings" },
  { value: "reviewer", label: "Reviewer", hint: "Upload, accept/reject findings, re-run" },
  { value: "owner", label: "Owner", hint: "Everything, plus members and deletion" },
];

export function MembersView() {
  const ws = useWorkspace();
  const { user, refresh } = useSession();
  const router = useRouter();
  const { data, error, setData } = useResource<MemberOut[]>(`/api/workspaces/${ws.id}/members`);
  const isOwner = ws.role === "owner";
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("reviewer");
  const [busy, setBusy] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  async function add(e: FormEvent) {
    e.preventDefault();
    setBusy("add");
    setActionError(null);
    try {
      const m = await api<MemberOut>(`/api/workspaces/${ws.id}/members`, { method: "POST", json: { email: email.trim(), role } });
      setData((d) => [...(d ?? []), m]);
      setEmail("");
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function changeRole(m: MemberOut, next: Role) {
    setBusy(m.user_id);
    setActionError(null);
    try {
      const saved = await api<MemberOut>(`/api/workspaces/${ws.id}/members/${m.user_id}`, { method: "PATCH", json: { role: next } });
      setData((d) => (d ?? []).map((x) => (x.user_id === m.user_id ? saved : x)));
      if (m.user_id === user?.id) await refresh();
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function remove(m: MemberOut) {
    if (!window.confirm(`Remove ${m.email} from ${ws.name}?`)) return;
    setBusy(m.user_id);
    setActionError(null);
    try {
      await api(`/api/workspaces/${ws.id}/members/${m.user_id}`, { method: "DELETE" });
      setData((d) => (d ?? []).filter((x) => x.user_id !== m.user_id));
      if (m.user_id === user?.id) {
        await refresh();
        router.replace("/");
      }
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="mx-auto w-full max-w-4xl space-y-5 px-4 py-6">
      <div>
        <h1 className="text-lg font-semibold text-zinc-900">Members</h1>
        <p className="text-sm text-zinc-500">
          People with access to <span className="font-medium text-zinc-700">{ws.name}</span>.
          {!isOwner && " Only owners can change membership."}
        </p>
      </div>

      {isOwner && (
        <Card className="p-4">
          <form onSubmit={add} className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="flex-1">
              <Field label="Email" hint="They need a Redline account first.">
                <input
                  type="email"
                  required
                  className={inputClass}
                  placeholder="colleague@company.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </Field>
            </div>
            <div className="sm:w-44">
              <Field label="Role" hint={ROLES.find((r) => r.value === role)?.hint}>
                <select className={inputClass} value={role} onChange={(e) => setRole(e.target.value as Role)}>
                  {ROLES.map((r) => (
                    <option key={r.value} value={r.value}>
                      {r.label}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
            <Button type="submit" variant="primary" loading={busy === "add"} className="sm:mb-5">
              <UserPlus className="size-4" /> Add member
            </Button>
          </form>
        </Card>
      )}

      {actionError && <ErrorNote>{actionError}</ErrorNote>}
      {error && !data && <ErrorNote>{error}</ErrorNote>}
      {!data && !error && <PageLoading label="Loading members…" />}

      {data && (
        <Card className="overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-zinc-50 text-left text-xs text-zinc-500">
              <tr>
                <th className="px-4 py-2 font-medium">Member</th>
                <th className="px-4 py-2 font-medium">Role</th>
                <th className="hidden px-4 py-2 font-medium sm:table-cell">Joined</th>
                {isOwner && <th className="w-12 px-4 py-2" />}
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-100">
              {data.map((m) => (
                <tr key={m.user_id} className={cx(busy === m.user_id && "opacity-60")}>
                  <td className="px-4 py-2.5">
                    <div className="font-medium text-zinc-900">
                      {m.name}
                      {m.user_id === user?.id && <span className="ml-1.5 text-xs font-normal text-zinc-400">(you)</span>}
                    </div>
                    <div className="text-xs text-zinc-500">{m.email}</div>
                  </td>
                  <td className="px-4 py-2.5">
                    {isOwner ? (
                      <select
                        className={cx(inputClass, "h-8 w-32 py-0 text-xs")}
                        value={m.role}
                        disabled={busy !== null}
                        onChange={(e) => void changeRole(m, e.target.value as Role)}
                        aria-label={`Role for ${m.email}`}
                      >
                        {ROLES.map((r) => (
                          <option key={r.value} value={r.value}>
                            {r.label}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <RoleBadge role={m.role} />
                    )}
                  </td>
                  <td className="hidden px-4 py-2.5 text-xs text-zinc-500 sm:table-cell">{dateTime(m.joined_at)}</td>
                  {isOwner && (
                    <td className="px-4 py-2.5 text-right">
                      <button
                        className="rounded p-1.5 text-zinc-400 hover:bg-red-50 hover:text-red-700 disabled:opacity-40"
                        onClick={() => void remove(m)}
                        disabled={busy !== null}
                        aria-label={`Remove ${m.email}`}
                        title="Remove member"
                      >
                        <Trash2 className="size-4" />
                      </button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      <div className="grid gap-3 text-xs text-zinc-500 sm:grid-cols-3">
        {ROLES.map((r) => (
          <div key={r.value} className="flex items-start gap-2">
            <RoleBadge role={r.value} />
            <span>{r.hint}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
