"use client";

// Thin API client: in-memory access token, refresh-on-401 retry once.
// Problem-details errors surface as ApiError with status + title.

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const BASE = `${API_URL}/api/v1`;

let accessToken: string | null = null;
let refreshToken: string | null = null;
let refreshing: Promise<boolean> | null = null;

export const tokens = {
  set(access: string | null, refresh: string | null = null) {
    accessToken = access;
    if (refresh !== null) refreshToken = refresh;
  },
  get access() {
    return accessToken;
  },
  get refresh() {
    return refreshToken;
  },
  clear() {
    accessToken = null;
    refreshToken = null;
  },
};

export class ApiError extends Error {
  constructor(
    public status: number,
    public title: string,
    public detail?: string,
    public retryAfter?: number,
  ) {
    super(detail || title);
  }
}

async function parseProblem(res: Response): Promise<ApiError> {
  let body: Record<string, string> = {};
  try {
    body = await res.json();
  } catch {
    /* non-JSON error body */
  }
  return new ApiError(
    res.status,
    body.title ?? res.statusText,
    body.detail,
    res.headers.get("retry-after") ? Number(res.headers.get("retry-after")) : undefined,
  );
}

async function doRefresh(): Promise<boolean> {
  if (!refreshToken) return false;
  refreshing ??= (async () => {
    try {
      const res = await fetch(`${BASE}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refreshToken }),
      });
      if (!res.ok) return false;
      const data = await res.json();
      tokens.set(data.access_token, data.refresh_token ?? null);
      return true;
    } catch {
      return false;
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

export async function api<T = unknown>(
  path: string,
  opts: RequestInit & { skipAuthRetry?: boolean } = {},
): Promise<T> {
  const { skipAuthRetry, ...init } = opts;
  const headers = new Headers(init.headers);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  if (init.body && typeof init.body === "string" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${BASE}${path}`, { ...init, headers });

  if (res.status === 401 && !skipAuthRetry && (await doRefresh())) {
    return api<T>(path, { ...opts, skipAuthRetry: true });
  }
  if (!res.ok) throw await parseProblem(res);
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export function idemKey(prefix: string): string {
  return `ui-${prefix}-${crypto.randomUUID()}`;
}

export const get = <T>(path: string) => api<T>(path);
export const post = <T>(path: string, body?: unknown, headers?: HeadersInit) =>
  api<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined, headers });
export const patch = <T>(path: string, body?: unknown) =>
  api<T>(path, { method: "PATCH", body: JSON.stringify(body) });
export const put = <T>(path: string, body?: unknown) =>
  api<T>(path, { method: "PUT", body: JSON.stringify(body) });
