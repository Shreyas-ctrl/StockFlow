export type RoleName = "ADMINISTRATOR" | "INVENTORY_MANAGER" | "ORDER_OPERATOR";

export type OrderStatus = "DRAFT" | "PLACED" | "RESERVED" | "FULFILLED" | "CANCELLED";

export type MovementType =
  | "RECEIPT"
  | "ADJUSTMENT"
  | "RESERVATION"
  | "RELEASE"
  | "FULFILL";

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface ApiErrorDetail {
  field?: string;
  message?: string;
}

export interface ApiErrorBody {
  code: string;
  message: string;
  details?: ApiErrorDetail[];
  request_id?: string | null;
}

export interface CurrentUser {
  id: number;
  email: string;
  full_name: string;
  is_active: boolean;
  roles: string[];
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: CurrentUser;
}

export interface Product {
  id: number;
  sku: string;
  name: string;
  description: string | null;
  unit_price: string;
  unit_of_measure: string;
  low_stock_threshold: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProductInput {
  sku: string;
  name: string;
  description?: string | null;
  unit_price: string;
  unit_of_measure?: string;
  low_stock_threshold?: number;
}

export interface ProductUpdateInput {
  name?: string;
  description?: string | null;
  unit_price?: string;
  unit_of_measure?: string;
  low_stock_threshold?: number;
  is_active?: boolean;
}

export interface Warehouse {
  id: number;
  code: string;
  name: string;
  address_line: string | null;
  city: string | null;
  country: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface WarehouseInput {
  code: string;
  name: string;
  address_line?: string | null;
  city?: string | null;
  country?: string | null;
}

export interface Balance {
  product_id: number;
  warehouse_id: number;
  quantity_on_hand: number;
  quantity_reserved: number;
  quantity_available: number;
  updated_at: string;
}

export interface Movement {
  id: number;
  product_id: number;
  warehouse_id: number;
  movement_type: string;
  quantity_delta_on_hand: number;
  quantity_delta_reserved: number;
  on_hand_after: number;
  reserved_after: number;
  reference_type: string | null;
  reference_id: number | null;
  order_item_id: number | null;
  reason: string | null;
  actor_user_id: number | null;
  request_id: string | null;
  created_at: string;
}

export interface StockOperationResponse {
  balance: Balance;
  movement: Movement;
}

export interface OrderItem {
  id: number;
  product_id: number;
  sku: string;
  warehouse_id: number;
  quantity: number;
  unit_price: string;
  line_total: string;
  reservation_status: string | null;
}

export interface OrderHistoryEntry {
  from_status: string | null;
  to_status: string;
  changed_by: number | null;
  reason: string | null;
  created_at: string;
}

export interface Order {
  id: number;
  order_number: string;
  status: OrderStatus;
  customer_name: string;
  customer_email: string | null;
  notes: string | null;
  total_amount: string;
  created_by: number | null;
  created_at: string;
  updated_at: string;
  placed_at: string | null;
  reserved_at: string | null;
  fulfilled_at: string | null;
  cancelled_at: string | null;
  items: OrderItem[];
  history: OrderHistoryEntry[];
}

export interface OrderItemInput {
  product_id: number;
  warehouse_id: number;
  quantity: number;
  unit_price?: string;
}

export interface OrderInput {
  customer_name: string;
  customer_email?: string | null;
  notes?: string | null;
  items: OrderItemInput[];
}

export interface LowStockItem {
  product_id: number;
  sku: string;
  name: string;
  warehouse_id: number;
  available: number;
  threshold: number;
}

export interface WarehouseStock {
  warehouse_id: number;
  warehouse: string;
  on_hand: number;
  reserved: number;
}

export interface DashboardSummary {
  active_products: number;
  active_warehouses: number;
  pending_orders: number;
  low_stock_products: LowStockItem[];
  stock_by_warehouse: WarehouseStock[];
  recent_movements: Movement[];
}

export interface UserDetail {
  id: number;
  email: string;
  full_name: string;
  is_active: boolean;
  roles: string[];
  created_at: string;
  updated_at: string;
}

export interface UserInput {
  email: string;
  full_name: string;
  password: string;
  roles: RoleName[];
}

export interface UserUpdateInput {
  full_name?: string;
  is_active?: boolean;
  roles?: RoleName[];
}

export interface Role {
  id: number;
  name: string;
  description: string | null;
}
