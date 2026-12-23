import type { ApiError } from "../api/client";

export function describeError(error: unknown): string {
  if (!error) {
    return "";
  }
  if (typeof error === "object" && error !== null && "message" in error) {
    const { message, details } = error as ApiError;
    const base = typeof message === "string" ? message : "Request failed";
    if (Array.isArray(details) && details.length > 0) {
      const first = details[0];
      const detail = first?.message ?? first?.field;
      if (detail) {
        return `${base} (${detail})`;
      }
    }
    return base;
  }
  return "Unexpected error";
}
