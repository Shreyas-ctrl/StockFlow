import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ordersApi, productsApi, warehousesApi } from "../api/resources";
import { useAuth } from "../auth/context";
import { Field } from "../components/Field";
import { Modal } from "../components/Modal";
import { Pagination } from "../components/Pagination";
import {
  EmptyBlock,
  ErrorBanner,
  ErrorBlock,
  LoadingBlock,
  PageShell,
  StatusBadge,
} from "../components/StateViews";
import { formatDateTime, formatMoney } from "../lib/format";
import type { OrderInput, Product, Warehouse } from "../types/api";

const PAGE_SIZE = 10;
const STATUSES = ["DRAFT", "PLACED", "RESERVED", "FULFILLED", "CANCELLED"];

interface LineDraft {
  key: number;
  product_id: string;
  warehouse_id: string;
  quantity: string;
}

function newLine(key: number): LineDraft {
  return { key, product_id: "", warehouse_id: "", quantity: "1" };
}

export function OrdersPage() {
  const { canManageOrders } = useAuth();
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [modalOpen, setModalOpen] = useState(false);

  const orders = useQuery({
    queryKey: ["orders", { page, status, search }],
    queryFn: () =>
      ordersApi.list({
        page,
        page_size: PAGE_SIZE,
        status: status || undefined,
        q: search || undefined,
        sort: "created_at",
        order: "desc",
      }),
  });

  return (
    <PageShell
      title="Orders"
      subtitle="Sales orders and their lifecycle."
      actions={
        canManageOrders ? (
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => setModalOpen(true)}
          >
            New order
          </button>
        ) : null
      }
    >
      <div className="toolbar">
        <input
          type="search"
          placeholder="Search by order number or customer…"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
            setPage(1);
          }}
        />
        <select
          aria-label="Filter by status"
          value={status}
          onChange={(event) => {
            setStatus(event.target.value);
            setPage(1);
          }}
        >
          <option value="">All statuses</option>
          {STATUSES.map((value) => (
            <option key={value} value={value}>
              {value}
            </option>
          ))}
        </select>
      </div>

      {orders.isPending ? <LoadingBlock /> : null}
      {orders.isError ? (
        <ErrorBlock error={orders.error} onRetry={() => orders.refetch()} />
      ) : null}

      {orders.data ? (
        orders.data.items.length === 0 ? (
          <EmptyBlock label="No orders match these filters." />
        ) : (
          <>
            <table className="table">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Customer</th>
                  <th className="num">Total</th>
                  <th className="num">Items</th>
                  <th>Status</th>
                  <th>Created</th>
                </tr>
              </thead>
              <tbody>
                {orders.data.items.map((order) => (
                  <tr key={order.id}>
                    <td>
                      <Link className="link mono" to={`/orders/${order.id}`}>
                        {order.order_number}
                      </Link>
                    </td>
                    <td>{order.customer_name}</td>
                    <td className="num">{formatMoney(order.total_amount)}</td>
                    <td className="num">{order.items.length}</td>
                    <td>
                      <StatusBadge status={order.status} />
                    </td>
                    <td>{formatDateTime(order.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pagination
              page={orders.data.page}
              pages={orders.data.pages}
              total={orders.data.total}
              pageSize={orders.data.page_size}
              onPageChange={setPage}
            />
          </>
        )
      ) : null}

      <NewOrderDialog
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onCreated={async (orderId) => {
          setModalOpen(false);
          await queryClient.invalidateQueries({ queryKey: ["orders"] });
          void orderId;
        }}
      />
    </PageShell>
  );
}

function NewOrderDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (orderId: number) => void;
}) {
  const [customerName, setCustomerName] = useState("");
  const [customerEmail, setCustomerEmail] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<LineDraft[]>([newLine(1)]);
  const [nextKey, setNextKey] = useState(2);
  const idempotencyKey = useMemo(
    () => (open ? crypto.randomUUID() : ""),
    [open],
  );

  const reference = useQuery({
    queryKey: ["inventory", "reference"],
    queryFn: async () => {
      const [products, warehouses] = await Promise.all([
        productsApi.list({ page_size: 100, sort: "sku", order: "asc" }),
        warehousesApi.list({ page_size: 100, sort: "code", order: "asc" }),
      ]);
      return { products: products.items, warehouses: warehouses.items };
    },
    enabled: open,
  });

  const createMutation = useMutation({
    mutationFn: (payload: OrderInput) => ordersApi.create(payload, idempotencyKey),
    onSuccess: (order) => onCreated(order.id),
  });

  const priceById = useMemo(() => {
    const map = new Map<number, string>();
    reference.data?.products.forEach((product: Product) =>
      map.set(product.id, product.unit_price),
    );
    return map;
  }, [reference.data]);

  const estimatedTotal = lines.reduce((sum, line) => {
    const price = priceById.get(Number(line.product_id));
    const quantity = Number(line.quantity);
    if (!price || !Number.isFinite(quantity)) {
      return sum;
    }
    return sum + Number(price) * quantity;
  }, 0);

  const submit = () => {
    const items = lines
      .filter((line) => line.product_id && line.warehouse_id && Number(line.quantity) > 0)
      .map((line) => ({
        product_id: Number(line.product_id),
        warehouse_id: Number(line.warehouse_id),
        quantity: Number(line.quantity),
      }));
    createMutation.mutate({
      customer_name: customerName.trim(),
      customer_email: customerEmail.trim() || null,
      notes: notes.trim() || null,
      items,
    });
  };

  const products: Product[] = reference.data?.products ?? [];
  const warehouses: Warehouse[] = reference.data?.warehouses ?? [];

  return (
    <Modal
      open={open}
      title="New order"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={createMutation.isPending}
            onClick={submit}
          >
            {createMutation.isPending ? "Creating…" : "Create draft order"}
          </button>
        </>
      }
    >
      <ErrorBanner error={createMutation.error} />
      <Field label="Customer name" htmlFor="order-customer">
        <input
          id="order-customer"
          value={customerName}
          onChange={(event) => setCustomerName(event.target.value)}
          required
        />
      </Field>
      <Field label="Customer email" htmlFor="order-email">
        <input
          id="order-email"
          type="email"
          value={customerEmail}
          onChange={(event) => setCustomerEmail(event.target.value)}
        />
      </Field>
      <Field label="Notes" htmlFor="order-notes">
        <textarea
          id="order-notes"
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
        />
      </Field>

      <div className="line-items">
        <div className="line-items-header">
          <strong>Line items</strong>
          <button
            type="button"
            className="btn btn-link"
            onClick={() => {
              setLines([...lines, newLine(nextKey)]);
              setNextKey(nextKey + 1);
            }}
          >
            Add line
          </button>
        </div>
        {lines.map((line) => (
          <div className="line-item" key={line.key}>
            <select
              aria-label="Product"
              value={line.product_id}
              onChange={(event) =>
                setLines(
                  lines.map((item) =>
                    item.key === line.key
                      ? { ...item, product_id: event.target.value }
                      : item,
                  ),
                )
              }
            >
              <option value="">Product…</option>
              {products.map((product) => (
                <option key={product.id} value={product.id}>
                  {product.sku} — {product.name}
                </option>
              ))}
            </select>
            <select
              aria-label="Warehouse"
              value={line.warehouse_id}
              onChange={(event) =>
                setLines(
                  lines.map((item) =>
                    item.key === line.key
                      ? { ...item, warehouse_id: event.target.value }
                      : item,
                  ),
                )
              }
            >
              <option value="">Warehouse…</option>
              {warehouses.map((warehouse) => (
                <option key={warehouse.id} value={warehouse.id}>
                  {warehouse.code}
                </option>
              ))}
            </select>
            <input
              aria-label="Quantity"
              type="number"
              min="1"
              value={line.quantity}
              onChange={(event) =>
                setLines(
                  lines.map((item) =>
                    item.key === line.key
                      ? { ...item, quantity: event.target.value }
                      : item,
                  ),
                )
              }
            />
            <button
              type="button"
              className="btn btn-link"
              disabled={lines.length === 1}
              onClick={() => setLines(lines.filter((item) => item.key !== line.key))}
            >
              Remove
            </button>
          </div>
        ))}
      </div>

      <p className="muted">Estimated total: {formatMoney(estimatedTotal)}</p>
    </Modal>
  );
}
