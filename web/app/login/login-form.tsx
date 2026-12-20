"use client";

import { useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Logo } from "@/components/logo";
import { Button, Card, ErrorNote, Field, cx, inputClass } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import type { UserOut } from "@/lib/types";

const DEMO = [
  { email: "demo@redline.dev", role: "owner" },
  { email: "reviewer@redline.dev", role: "reviewer" },
  { email: "viewer@redline.dev", role: "viewer" },
];
const DEMO_PASSWORD = "redline-demo";

export function LoginForm() {
  const params = useSearchParams();
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const me = await api<UserOut>(mode === "login" ? "/api/auth/login" : "/api/auth/signup", {
        method: "POST",
        json: mode === "login" ? { email, password } : { email, name, password },
        allowAnonymous: true,
      });
      const next = params.get("next");
      const target = next?.startsWith("/") && !next.startsWith("//") ? next : me.workspaces[0] ? `/w/${me.workspaces[0].id}` : "/";
      window.location.href = target;
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-1 items-center justify-center px-4 py-12">
      <div className="w-full max-w-sm space-y-6">
        <div className="space-y-2 text-center">
          <div className="flex justify-center">
            <Logo />
          </div>
          <p className="text-sm text-zinc-500">
            Compare document versions. Every finding cited to the exact passage.
          </p>
        </div>
        <Card className="p-6">
          <div className="mb-5 grid grid-cols-2 rounded-md bg-zinc-100 p-0.5 text-sm">
            {(["login", "signup"] as const).map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => {
                  setMode(m);
                  setError(null);
                }}
                className={cx("rounded px-3 py-1.5 font-medium", mode === m ? "bg-white text-zinc-900 shadow-xs" : "text-zinc-500")}
              >
                {m === "login" ? "Sign in" : "Create account"}
              </button>
            ))}
          </div>
          <form onSubmit={(e) => void submit(e)} className="space-y-3">
            {mode === "signup" && (
              <Field label="Name">
                <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} required autoComplete="name" />
              </Field>
            )}
            <Field label="Email">
              <input
                className={inputClass}
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                autoComplete="email"
              />
            </Field>
            <Field label="Password" hint={mode === "signup" ? "At least 8 characters." : undefined}>
              <input
                className={inputClass}
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={mode === "signup" ? 8 : undefined}
                autoComplete={mode === "login" ? "current-password" : "new-password"}
              />
            </Field>
            {error && <ErrorNote>{error}</ErrorNote>}
            <Button type="submit" variant="primary" className="w-full" loading={busy}>
              {mode === "login" ? "Sign in" : "Create account"}
            </Button>
          </form>
        </Card>
        <div className="rounded-lg border border-dashed border-zinc-300 bg-white/60 p-4 text-xs text-zinc-600">
          <p className="mb-2 font-medium text-zinc-800">Demo accounts (password: {DEMO_PASSWORD})</p>
          <ul className="space-y-1">
            {DEMO.map((d) => (
              <li key={d.email} className="flex items-center justify-between gap-2">
                <button
                  type="button"
                  className="font-mono text-brand-700 hover:underline"
                  onClick={() => {
                    setMode("login");
                    setEmail(d.email);
                    setPassword(DEMO_PASSWORD);
                  }}
                >
                  {d.email}
                </button>
                <span className="text-zinc-400">{d.role}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
