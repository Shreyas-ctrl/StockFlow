import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiRequest, setUnauthorizedHandler, setToken } from "../api/client";

function jsonResponse(status: number, body: unknown): Response {
  return {
    status,
    ok: status >= 200 && status < 300,
    text: () => Promise.resolve(JSON.stringify(body)),
  } as unknown as Response;
}

function onlyCall<TArgs extends unknown[]>(
  mock: ReturnType<typeof vi.fn>,
  expectedCount: number,
): TArgs {
  const calls = mock.mock.calls.filter((call) => (call[1] as RequestInit | undefined) !== undefined);
  expect(mock.mock.calls.length).toBe(expectedCount);
  const call = calls[0];
  if (!call) {
    throw new Error("Expected fetch to have been called");
  }
  return call as unknown as TArgs;
}

const fetchMock = vi.fn();

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockClear();
  setToken(null);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("apiRequest", () => {
  it("sends a GET with query params and no content type", async () => {
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true }));

    await apiRequest("/products", { query: { q: "gray widget", page: 2, empty: "" } });

    const [url, init] = onlyCall<[string, RequestInit]>(fetchMock, 1);
    expect(url).toBe(
      "http://localhost:8000/api/v1/products?q=gray+widget&page=2",
    );
    expect(init.method).toBe("GET");
    const headers = init.headers as Record<string, string>;
    expect(headers.Accept).toBe("application/json");
    expect(headers.Authorization).toBeUndefined();
    expect(headers["Content-Type"]).toBeUndefined();
  });

  it("sends a JSON body, content type and bearer token when set", async () => {
    setToken("token-123");
    fetchMock.mockResolvedValue(jsonResponse(200, { ok: true }));

    await apiRequest("/orders", { method: "POST", body: { items: [1, 2] } });

    const [, init] = onlyCall<[string, RequestInit]>(fetchMock, 1);
    const headers = init.headers as Record<string, string>;
    expect(headers.Authorization).toBe("Bearer token-123");
    expect(headers["Content-Type"]).toBe("application/json");
    expect(init.body).toBe(JSON.stringify({ items: [1, 2] }));
  });

  it("throws an ApiError shaped from the server error envelope", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(409, {
        error: { code: "insufficient_stock", message: "Not enough stock" },
      }),
    );

    const error = await apiRequest("/inventory/receipts", {
      method: "POST",
      body: {},
    }).catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    const apiError = error as ApiError;
    expect(apiError.status).toBe(409);
    expect(apiError.code).toBe("insufficient_stock");
    expect(apiError.message).toBe("Not enough stock");
  });

  it("falls back to unknown_error when the body has no envelope", async () => {
    fetchMock.mockResolvedValue(jsonResponse(500, { unexpected: true }));

    const error = await apiRequest("/dashboard/summary").catch(
      (caught: unknown) => caught,
    );

    expect((error as ApiError).status).toBe(500);
    expect((error as ApiError).code).toBe("unknown_error");
  });

  it("notifies the registered handler on 401", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse(401, { error: { code: "unauthorized", message: "Token expired" } }),
    );
    const onUnauthorized = vi.fn();
    setUnauthorizedHandler(onUnauthorized);

    await expect(apiRequest("/auth/me")).rejects.toBeInstanceOf(ApiError);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);

    setUnauthorizedHandler(null);
  });
});
