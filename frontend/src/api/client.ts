const BASE = "/api/v1";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public body: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

let accessToken: string | null = null;
let onSessionLost: () => void = () => {};

export function setSession(token: string | null) {
  accessToken = token;
}
export function onExpired(callback: () => void) {
  onSessionLost = callback;
}

let refreshing: Promise<boolean> | null = null;

/** The refresh token lives in an httpOnly cookie; the access token only in memory. */
export function refreshSession(): Promise<boolean> {
  refreshing ??= fetch(`${BASE}/auth/refresh`, { method: "POST", credentials: "include" })
    .then(async (r) => {
      if (!r.ok) return false;
      accessToken = (await r.json()).access_token;
      return true;
    })
    .catch(() => false)
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

export async function raw(path: string, init: RequestInit = {}, retried = false): Promise<Response> {
  const headers = new Headers(init.headers);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await fetch(BASE + path, { ...init, headers, credentials: "include" });
  if (response.status === 401 && !retried && !path.startsWith("/auth/")) {
    if (await refreshSession()) return raw(path, init, true);
    onSessionLost();
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(body.detail ?? `Erreur ${response.status}`, response.status, body);
  }
  return response;
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await raw(path, init);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

const body = (value: unknown) => (value instanceof FormData ? value : JSON.stringify(value));

export const api = {
  get: <T>(path: string) => json<T>(path),
  post: <T>(path: string, value?: unknown) => json<T>(path, { method: "POST", body: value === undefined ? undefined : body(value) }),
  put: <T>(path: string, value: unknown) => json<T>(path, { method: "PUT", body: body(value) }),
  patch: <T>(path: string, value: unknown) => json<T>(path, { method: "PATCH", body: body(value) }),
  delete: <T>(path: string) => json<T>(path, { method: "DELETE" }),
};

export async function download(path: string, fallback: string) {
  const response = await raw(path);
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename\*?=(?:utf-8'')?"?([^";]+)"?/i.exec(disposition);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = match ? decodeURIComponent(match[1]) : fallback;
  link.click();
  URL.revokeObjectURL(url);
}

/** Server-sent events read through fetch, so that the token stays in a header. */
export async function streamEvents(path: string, onEvent: (name: string, data: Record<string, unknown>) => void, signal: AbortSignal) {
  const response = await raw(path, { signal });
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    buffer += value;
    const parsed = parseEvents(buffer);
    buffer = parsed.rest;
    parsed.events.forEach((e) => onEvent(e.name, e.data));
  }
}

export function parseEvents(buffer: string) {
  const chunks = buffer.split("\n\n");
  const rest = chunks.pop() ?? "";
  const events: { name: string; data: Record<string, unknown> }[] = [];
  for (const chunk of chunks) {
    const name = /^event: (.*)$/m.exec(chunk)?.[1];
    const data = /^data: (.*)$/m.exec(chunk)?.[1];
    if (name && data) events.push({ name, data: JSON.parse(data) });
  }
  return { events, rest };
}
