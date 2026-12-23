import type { ApiErrorBody } from "../types/api";

const BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ??
  "http://localhost:8000/api/v1";

const TOKEN_KEY = "stockflow.token";
const STORAGE_PROBE_KEY = "stockflow.storage-probe";

let usableStorage: Storage | undefined | null;

function storage(): Storage | null {
  if (usableStorage !== undefined) {
    return usableStorage;
  }
  try {
    const candidate = window.localStorage;
    candidate.setItem(STORAGE_PROBE_KEY, "1");
    candidate.removeItem(STORAGE_PROBE_KEY);
    usableStorage = candidate;
  } catch {
    usableStorage = null;
  }
  return usableStorage;
}

let memoryToken: string | null = null;

export function getToken(): string | null {
  const store = storage();
  if (store) {
    return store.getItem(TOKEN_KEY);
  }
  return memoryToken;
}

export function setToken(token: string | null): void {
  memoryToken = token;
  const store = storage();
  if (!store) {
    return;
  }
  if (token) {
    store.setItem(TOKEN_KEY, token);
  } else {
    store.removeItem(TOKEN_KEY);
  }
}

export type QueryValue = string | number | boolean | null | undefined;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: { field?: string; message?: string }[];
  readonly requestId: string | null;

  constructor(status: number, body: ApiErrorBody | null) {
    super(body?.message ?? `Request failed with status ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.code = body?.code ?? "unknown_error";
    this.details = body?.details ?? [];
    this.requestId = body?.request_id ?? null;
  }
}

function buildQuery(query?: Record<string, QueryValue>): string {
  if (!query) {
    return "";
  }
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === "") {
      continue;
    }
    params.set(key, String(value));
  }
  const serialised = params.toString();
  return serialised ? `?${serialised}` : "";
}

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export interface RequestOptions {
  method?: string;
  body?: unknown;
  query?: Record<string, QueryValue>;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...options.headers,
  };
  const token = getToken();
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  const hasBody = options.body !== undefined;
  if (hasBody) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(`${BASE_URL}${path}${buildQuery(options.query)}`, {
    method: options.method ?? "GET",
    headers,
    body: hasBody ? JSON.stringify(options.body) : undefined,
    signal: options.signal,
  });

  if (response.status === 401) {
    unauthorizedHandler?.();
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  const payload: unknown = text ? JSON.parse(text) : null;

  if (!response.ok) {
    const errorBody =
      payload && typeof payload === "object" && "error" in payload
        ? (payload as { error: ApiErrorBody }).error
        : null;
    throw new ApiError(response.status, errorBody);
  }

  return payload as T;
}
