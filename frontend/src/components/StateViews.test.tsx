import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Pagination } from "./Pagination";
import { StatusBadge, EmptyBlock, ErrorBlock } from "./StateViews";
import { ApiError } from "../api/client";

describe("StatusBadge", () => {
  it("renders the status text", () => {
    render(<StatusBadge status="RESERVED" />);
    expect(screen.getByText("RESERVED")).toBeInTheDocument();
  });
});

describe("EmptyBlock", () => {
  it("shows a custom message", () => {
    render(<EmptyBlock label="No rows." />);
    expect(screen.getByText("No rows.")).toBeInTheDocument();
  });
});

describe("ErrorBlock", () => {
  it("renders the error message and a retry button", async () => {
    const onRetry = vi.fn();
    const error = new ApiError(409, {
      code: "conflict",
      message: "SKU already exists",
    });
    render(<ErrorBlock error={error} onRetry={onRetry} />);

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByText(/SKU already exists/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});

describe("Pagination", () => {
  it("renders range info and enables paging", () => {
    const onPageChange = vi.fn();
    render(
      <Pagination
        page={2}
        pages={3}
        total={25}
        pageSize={10}
        onPageChange={onPageChange}
      />,
    );

    expect(screen.getByText("11–20 of 25")).toBeInTheDocument();
    expect(screen.getByText("Page 2 of 3")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Previous" }));
    expect(onPageChange).toHaveBeenCalledWith(1);

    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(onPageChange).toHaveBeenCalledWith(3);
  });

  it("disables Previous on the first page and Next on the last page", () => {
    render(
      <Pagination
        page={1}
        pages={1}
        total={5}
        pageSize={10}
        onPageChange={() => undefined}
      />,
    );

    expect(
      (screen.getByRole("button", { name: "Previous" }) as HTMLButtonElement).disabled,
    ).toBe(true);
    expect(
      (screen.getByRole("button", { name: "Next" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });

  it("renders nothing when there is no data", () => {
    const { container } = render(
      <Pagination
        page={1}
        pages={0}
        total={0}
        pageSize={10}
        onPageChange={() => undefined}
      />,
    );
    expect(container).toBeEmptyDOMElement();
  });
});
