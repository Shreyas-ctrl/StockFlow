import { apiRequest, type QueryValue } from "./client";
import type {
  Balance,
  CurrentUser,
  DashboardSummary,
  Movement,
  Order,
  OrderInput,
  Page,
  Product,
  ProductInput,
  ProductUpdateInput,
  Role,
  StockOperationResponse,
  TokenResponse,
  UserDetail,
  UserInput,
  UserUpdateInput,
  Warehouse,
  WarehouseInput,
} from "../types/api";

export type Params = Record<string, QueryValue>;

export const authApi = {
  login(email: string, password: string): Promise<TokenResponse> {
    return apiRequest<TokenResponse>("/auth/login", {
      method: "POST",
      body: { email, password },
    });
  },
  me(): Promise<CurrentUser> {
    return apiRequest<CurrentUser>("/auth/me");
  },
};

export const productsApi = {
  list(query: Params = {}): Promise<Page<Product>> {
    return apiRequest<Page<Product>>("/products", { query });
  },
  get(id: number): Promise<Product> {
    return apiRequest<Product>(`/products/${id}`);
  },
  create(body: ProductInput): Promise<Product> {
    return apiRequest<Product>("/products", { method: "POST", body });
  },
  update(id: number, body: ProductUpdateInput): Promise<Product> {
    return apiRequest<Product>(`/products/${id}`, { method: "PATCH", body });
  },
};

export const warehousesApi = {
  list(query: Params = {}): Promise<Page<Warehouse>> {
    return apiRequest<Page<Warehouse>>("/warehouses", { query });
  },
  create(body: WarehouseInput): Promise<Warehouse> {
    return apiRequest<Warehouse>("/warehouses", { method: "POST", body });
  },
  update(
    id: number,
    body: Partial<WarehouseInput> & { is_active?: boolean },
  ): Promise<Warehouse> {
    return apiRequest<Warehouse>(`/warehouses/${id}`, { method: "PATCH", body });
  },
};

export const inventoryApi = {
  listBalances(query: Params = {}): Promise<Page<Balance>> {
    return apiRequest<Page<Balance>>("/inventory/balances", { query });
  },
  getBalance(productId: number, warehouseId: number): Promise<Balance> {
    return apiRequest<Balance>(`/inventory/balances/${productId}/${warehouseId}`);
  },
  listMovements(query: Params = {}): Promise<Page<Movement>> {
    return apiRequest<Page<Movement>>("/inventory/movements", { query });
  },
  receive(body: {
    product_id: number;
    warehouse_id: number;
    quantity: number;
    reason?: string;
  }): Promise<StockOperationResponse> {
    return apiRequest<StockOperationResponse>("/inventory/receipts", {
      method: "POST",
      body,
    });
  },
  adjust(body: {
    product_id: number;
    warehouse_id: number;
    quantity_delta: number;
    reason: string;
  }): Promise<StockOperationResponse> {
    return apiRequest<StockOperationResponse>("/inventory/adjustments", {
      method: "POST",
      body,
    });
  },
};

export const ordersApi = {
  list(query: Params = {}): Promise<Page<Order>> {
    return apiRequest<Page<Order>>("/orders", { query });
  },
  get(id: number): Promise<Order> {
    return apiRequest<Order>(`/orders/${id}`);
  },
  create(body: OrderInput, idempotencyKey?: string): Promise<Order> {
    return apiRequest<Order>("/orders", {
      method: "POST",
      body,
      headers: idempotencyKey ? { "Idempotency-Key": idempotencyKey } : undefined,
    });
  },
  place(id: number): Promise<Order> {
    return apiRequest<Order>(`/orders/${id}/place`, { method: "POST" });
  },
  reserve(id: number): Promise<Order> {
    return apiRequest<Order>(`/orders/${id}/reserve`, { method: "POST" });
  },
  cancel(id: number, reason?: string): Promise<Order> {
    return apiRequest<Order>(`/orders/${id}/cancel`, {
      method: "POST",
      body: { reason: reason ?? null },
    });
  },
  fulfill(id: number): Promise<Order> {
    return apiRequest<Order>(`/orders/${id}/fulfill`, { method: "POST" });
  },
};

export const dashboardApi = {
  summary(): Promise<DashboardSummary> {
    return apiRequest<DashboardSummary>("/dashboard/summary");
  },
};

export const usersApi = {
  list(query: Params = {}): Promise<Page<UserDetail>> {
    return apiRequest<Page<UserDetail>>("/users", { query });
  },
  create(body: UserInput): Promise<UserDetail> {
    return apiRequest<UserDetail>("/users", { method: "POST", body });
  },
  update(id: number, body: UserUpdateInput): Promise<UserDetail> {
    return apiRequest<UserDetail>(`/users/${id}`, { method: "PATCH", body });
  },
  roles(): Promise<Role[]> {
    return apiRequest<Role[]>("/roles");
  },
};
