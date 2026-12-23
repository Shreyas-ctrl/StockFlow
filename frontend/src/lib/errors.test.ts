import { describe, expect, it } from "vitest";
import { describeError } from "./errors";
import { ApiError } from "../api/client";

describe("describeError", describesSuite());

function describesSuite() {
  return () => {
    it("returns empty string for falsy errors", () => {
      expect(describeError(null)).toBe("");
      expect(describeError(undefined)).toBe("");
    });

    it("uses the message and appends the first detail", () => {
      const error = new ApiError(422, {
        code: "validation_error",
        message: "Validation failed",
        details: [{ field: "sku", message: "SKU is required" }],
      });
      expect(describeError(error)).toBe("Validation failed (SKU is required)");
    });

    it("uses just the message when there are no details", () => {
      const error = new ApiError(409, {
        code: "conflict",
        message: "SKU already exists",
        details: [],
      });
      expect(describeError(error)).toBe("SKU already exists");
    });

    it("describes unknown errors generically", () => {
      expect(describeError("boom")).toBe("Unexpected error");
    });
  };
}
