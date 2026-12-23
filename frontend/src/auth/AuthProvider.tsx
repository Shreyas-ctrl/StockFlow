import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { getToken, setToken, setUnauthorizedHandler } from "../api/client";
import { authApi } from "../api/resources";
import type { CurrentUser } from "../types/api";
import {
  ADMIN_ROLE,
  AuthContext,
  INVENTORY_MANAGER_ROLE,
  ORDER_OPERATOR_ROLE,
  userHasRole,
  type AuthContextValue,
  type AuthStatus,
} from "./context";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [status, setStatus] = useState<AuthStatus>(
    getToken() ? "loading" : "anonymous",
  );

  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
    setStatus("anonymous");
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const result = await authApi.login(email, password);
    setToken(result.access_token);
    setUser(result.user);
    setStatus("authenticated");
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => logout());
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  useEffect(() => {
    if (!getToken()) {
      return;
    }
    let cancelled = false;
    authApi
      .me()
      .then((current) => {
        if (!cancelled) {
          setUser(current);
          setStatus("authenticated");
        }
      })
      .catch(() => {
        if (!cancelled) {
          logout();
        }
      });
    return () => {
      cancelled = true;
    };
  }, [logout]);

  const hasRole = useCallback(
    (...roles: string[]) => userHasRole(user, ...roles),
    [user],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      status,
      login,
      logout,
      hasRole,
      isAdmin: user?.roles.includes(ADMIN_ROLE) ?? false,
      canManageInventory: userHasRole(user, INVENTORY_MANAGER_ROLE),
      canManageOrders: userHasRole(user, ORDER_OPERATOR_ROLE),
    }),
    [user, status, login, logout, hasRole],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
