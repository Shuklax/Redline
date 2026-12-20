// Tiny fetch wrapper: same-origin /api (proxied to FastAPI), JSON in/out, readable errors.

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type Detail = string | { msg?: string; loc?: (string | number)[] }[] | undefined;

function describe(detail: Detail, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        const field = d.loc?.filter((p) => p !== "body").join(".");
        return field ? `${field}: ${d.msg}` : d.msg;
      })
      .filter(Boolean)
      .join("; ");
  }
  return fallback;
}

function redirectToLogin() {
  if (typeof window === "undefined" || window.location.pathname === "/login") return;
  const next = encodeURIComponent(window.location.pathname + window.location.search);
  // Outside React (no router here); a full navigation also drops any stale client state.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  window.location.href = `/login?next=${next}`;
}

export interface ApiOptions extends Omit<RequestInit, "body"> {
  json?: unknown;
  form?: FormData;
  /** Don't bounce to /login on 401 (used by the login page and the root redirect). */
  allowAnonymous?: boolean;
}

export async function api<T>(path: string, opts: ApiOptions = {}): Promise<T> {
  const { json, form, allowAnonymous, headers, ...rest } = opts;
  const init: RequestInit = { credentials: "same-origin", ...rest, headers: { ...headers } };
  if (json !== undefined) {
    init.body = JSON.stringify(json);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  } else if (form) {
    init.body = form;
  }
  let res: Response;
  try {
    res = await fetch(path, init);
  } catch {
    throw new ApiError("Can't reach the Redline API. Is the backend running?", 0);
  }
  if (res.status === 401 && !allowAnonymous) {
    redirectToLogin();
  }
  if (!res.ok) {
    let detail: Detail;
    try {
      detail = ((await res.json()) as { detail?: Detail }).detail;
    } catch {
      detail = undefined;
    }
    throw new ApiError(describe(detail, `${res.status} ${res.statusText}`), res.status);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const errorMessage = (e: unknown): string =>
  e instanceof Error ? e.message : "Something went wrong";
