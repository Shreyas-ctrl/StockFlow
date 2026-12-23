import { describe, expect, it } from "vitest";
import {
  formatDateTime,
  formatMoney,
  signedQuantity,
  titleCase,
} from "./format";

describe("formatMoney", () => {
  it("rounds to two decimals", () => {
    expect(formatMoney("19.5")).toBe("19.50");
    expect(formatMoney(3)).toBe("3.00");
  });

  it("falls back to the raw value for NaN", () => {
    expect(formatMoney("not-a-number")).toBe("not-a-number");
  });
});

describe("titleCase", () => {
  it("converts snake case to title case", () => {
    expect(titleCase("ORDER_OPERATOR")).toBe("Order Operator");
    expect(titleCase("RESERVATION_FAILED")).toBe("Reservation Failed");
  });
});

describe("signedQuantity", () => {
  it("prefixes positive deltas with a plus and keeps negatives as-is", () => {
    expect(signedQuantity(5)).toBe("+5");
    expect(signedQuantity(-3)).toBe("-3");
    expect(signedQuantity(0)).toBe("0");
  });
});

describe("formatDateTime", () => {
  it("renders a dash for null", () => {
    expect(formatDateTime(null)).toBe("—");
  });

  it("renders a date for a timestamp", () => {
    expect(formatDateTime("2026-01-15T10:30:00Z")).toContain("2026");
  });
});
