import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthProvider";
import { useAuth } from "../auth/context";
import * as client from "../api/client";
import { authApi } from "../api/resources";

const clientMocks = vi.mocked({
  getToken: client.getToken,
  setToken: client.setToken,
  setUnauthorizedHandler: client.setUnauthorizedHandler,
});

const loginMock = vi.mocked(authApi.login);

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    getToken: vi.fn(() => null),
    setToken: vi.fn(),
    setUnauthorizedHandler: vi.fn(),
  };
});

vi.mock("../api/resources", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/resources")>();
  return {
    ...actual,
    authApi: {
      ...actual.authApi,
      login: vi.fn(),
      me: vi.fn(),
    },
  };
});

function Probe() {
  const auth = useAuth();
  return (
    <div>
      <span data-testid="status">{auth.status}</span>
      <span data-testid="is-admin">{String(auth.isAdmin)}</span>
      <span data-testid="can-order">{String(auth.canManageOrders)}</span>
      <button type="button" onClick={() => void auth.login("e@x.dev", "pw")}>
        login
      </button>
    </div>
  );
}

beforeEach(() => {
  clientMocks.setToken.mockClear();
  loginMock.mockReset();
});

describe("AuthProvider", () => {
  it("starts anonymous when no token is stored and logs in via the API", async () => {
    loginMock.mockResolvedValue({
      access_token: "jwt-abc",
      token_type: "bearer",
      expires_in: 3600,
      user: {
        id: 1,
        email: "e@x.dev",
        full_name: "Test User",
        is_active: true,
        roles: ["ORDER_OPERATOR"],
      },
    });

    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );

    expect(screen.getByTestId("status")).toHaveTextContent("anonymous");

    await userEvent.click(screen.getByRole("button", { name: "login" }));

    await waitFor(() =>
      expect(screen.getByTestId("status")).toHaveTextContent("authenticated"),
    );
    expect(clientMocks.setToken).toHaveBeenCalledWith("jwt-abc");
    expect(screen.getByTestId("is-admin")).toHaveTextContent("false");
    expect(screen.getByTestId("can-order")).toHaveTextContent("true");
  });

  it("treats an administrator as holding every role", () => {
    clientMocks.getToken.mockReturnValue("stored-token");
    (authApi.me as ReturnType<typeof vi.fn>).mockResolvedValue({
      id: 2,
      email: "admin@x.dev",
      full_name: "Ada Admin",
      is_active: true,
      roles: ["ADMINISTRATOR"],
    });

    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );

    return waitFor(() =>
      expect(screen.getByTestId("status")).toHaveTextContent("authenticated"),
    ).then(() => {
      expect(screen.getByTestId("is-admin")).toHaveTextContent("true");
      expect(screen.getByTestId("can-order")).toHaveTextContent("true");
    });
  });

  it("logs out when restoring the session fails", async () => {
    clientMocks.getToken.mockReturnValue("bad-token");
    (authApi.me as ReturnType<typeof vi.fn>).mockRejectedValue(
      new Error("expired"),
    );

    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );

    await waitFor(() =>
      expect(screen.getByTestId("status")).toHaveTextContent("anonymous"),
    );
    expect(clientMocks.setToken).toHaveBeenCalledWith(null);
  });
});
