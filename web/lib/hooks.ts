"use client";

import { useCallback, useEffect, useEffectEvent, useState } from "react";
import { api, errorMessage } from "./api";

/**
 * Fetch a JSON resource, optionally polling while `shouldPoll(data)` is true.
 * Polling stops automatically when the component unmounts or the route is hidden.
 */
export function useResource<T>(
  path: string | null,
  opts: { pollMs?: number; shouldPoll?: (data: T) => boolean; allowAnonymous?: boolean } = {},
) {
  const { pollMs, allowAnonymous } = opts;
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<number | null>(null);
  const [version, setVersion] = useState(0);
  const keepPolling = useEffectEvent((d: T) => (pollMs ? (opts.shouldPoll ? opts.shouldPoll(d) : true) : false));

  useEffect(() => {
    if (!path) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      try {
        const d = await api<T>(path, { allowAnonymous });
        if (cancelled) return;
        setData(d);
        setError(null);
        setStatus(200);
        if (pollMs && keepPolling(d)) timer = setTimeout(tick, pollMs);
      } catch (e) {
        if (cancelled) return;
        setError(errorMessage(e));
        setStatus((e as { status?: number }).status ?? null);
        if (pollMs) timer = setTimeout(tick, pollMs * 3);
      }
    };
    void tick();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [path, version, pollMs, allowAnonymous]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { data, setData, error, status, reload, loading: data === null && error === null };
}
