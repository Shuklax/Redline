"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Logo } from "@/components/logo";
import { ErrorNote, Spinner } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import type { UserOut } from "@/lib/types";

export default function Home() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<UserOut>("/api/auth/me", { allowAnonymous: true })
      .then((me) => {
        if (me.workspaces[0]) router.replace(`/w/${me.workspaces[0].id}`);
        else setError("Your account has no workspaces yet.");
      })
      .catch((e: unknown) => {
        if (e instanceof ApiError && e.status === 401) router.replace("/login");
        else setError(e instanceof Error ? e.message : "Failed to load");
      });
  }, [router]);

  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-4 p-8">
      <Logo />
      {error ? <ErrorNote>{error}</ErrorNote> : <Spinner label="Opening your workspace…" />}
    </div>
  );
}
