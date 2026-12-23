import { createContext, useContext } from "react";
import type { CurrentUser } from "../types/api";

export type AuthStatus = "loading" | "authenticated" | "anonymous";

export interface AuthContextValue {
  user: CurrentUser | null;
  status: AuthStatus;
  login(email: string, password: string): Promise<void>;
  logout(): void;
  hasRole(...roles: string[]): boolean;
  isAdmin: boolean;
  canManageInventory: boolean;
  canManageOrders: boolean;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

export const ADMIN_ROLE = "ADMINISTRATOR";
export const INVENTORY_MANAGER_ROLE = "INVENTORY_MANAGER";
export const ORDER_OPERATOR_ROLE = "ORDER_OPERATOR";

export function userHasRole(user: CurrentUser | null, ...roles: string[]): boolean {
  if (!user) {
    return false;
  }
  if (user.roles.includes(ADMIN_ROLE)) {
    return true;
  }
  return roles.some((role) => user.roles.includes(role));
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
