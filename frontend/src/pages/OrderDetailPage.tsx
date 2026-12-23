import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ordersApi } from "../api/resources";
import { useAuth } from "../auth/context";
import {
  ErrorBanner,
  ErrorBlock,
  LoadingBlock,
  PageShell,
  StatusBadge,
} from "../components/StateViews";
import { formatDateTime, formatMoney } from "../lib/format";

export function OrderDetailPage() {
  const params = useParams();
  const orderId = Number(params.orderId);
  const { canManageOrders, hasRole } = useAuth();
  const queryClient = useQueryClient();
  const [cancelReason, setCancelReason] = useState("");

  const order = useQuery({
    queryKey: ["orders", "detail", orderId],
    queryFn: () => ordersApi.get(orderId),
    enabled: Number.isFinite(orderId) && orderId > 0,
  });

  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ["orders"] });
    await queryClient.invalidateQueries({ queryKey: ["inventory"] });
    await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };

  const action = useMutation({
    mutationFn: async (kind: "place" | "reserve" | "cancel" | "fulfill") => {
      if (kind === "place") return ordersApi.place(orderId);
      if (kind === "reserve") return ordersApi.reserve(orderId);
      if (kind === "fulfill") return ordersApi.fulfill(orderId);
      return ordersApi.cancel(orderId, cancelReason.trim() || undefined);
    },
    onSuccess: refresh,
  });

  const canFulfill = hasRole("ORDER_OPERATOR", "INVENTORY_MANAGER");

  return (
    <PageShell
      title={order.data ? order.data.order_number : "Order"}
      subtitle={order.data ? `Customer: ${order.data.customer_name}` : undefined}
      actions={
        <Link to="/orders" className="btn btn-secondary">
          Back to orders
        </Link>
      }
    >
      {order.isPending ? <LoadingBlock /> : null}
      {order.isError ? (
        <ErrorBlock error={order.error} onRetry={() => order.refetch()} />
      ) : null}

      {order.data ? (
        <>
          <ErrorBanner error={action.error} />

          <div className="card">
            <div className="card-header">
              <h2>Summary</h2>
              <StatusBadge status={order.data.status} />
            </div>
            <dl className="detail-grid">
              <div>
                <dt>Customer</dt>
                <dd>{order.data.customer_name}</dd>
              </div>
              <div>
                <dt>Email</dt>
                <dd>{order.data.customer_email ?? "—"}</dd>
              </div>
              <div>
                <dt>Total</dt>
                <dd>{formatMoney(order.data.total_amount)}</dd>
              </div>
              <div>
                <dt>Created</dt>
                <dd>{formatDateTime(order.data.created_at)}</dd>
              </div>
              <div>
                <dt>Placed</dt>
                <dd>{formatDateTime(order.data.placed_at)}</dd>
              </div>
              <div>
                <dt>Reserved</dt>
                <dd>{formatDateTime(order.data.reserved_at)}</dd>
              </div>
              <div>
                <dt>Fulfilled</dt>
                <dd>{formatDateTime(order.data.fulfilled_at)}</dd>
              </div>
              <div>
                <dt>Cancelled</dt>
                <dd>{formatDateTime(order.data.cancelled_at)}</dd>
              </div>
            </dl>
            {order.data.notes ? (
              <p className="muted">Notes: {order.data.notes}</p>
            ) : null}

            {canManageOrders ? (
              <div className="action-bar">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={order.data.status !== "DRAFT" || action.isPending}
                  onClick={() => action.mutate("place")}
                >
                  Place order
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={order.data.status !== "PLACED" || action.isPending}
                  onClick={() => action.mutate("reserve")}
                >
                  Retry reservation
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={
                    !canFulfill ||
                    order.data.status !== "RESERVED" ||
                    action.isPending
                  }
                  onClick={() => action.mutate("fulfill")}
                >
                  Fulfil
                </button>
                <input
                  aria-label="Cancellation reason"
                  placeholder="Cancellation reason (optional)"
                  value={cancelReason}
                  onChange={(event) => setCancelReason(event.target.value)}
                />
                <button
                  type="button"
                  className="btn btn-danger"
                  disabled={
                    !["DRAFT", "PLACED", "RESERVED"].includes(order.data.status) ||
                    action.isPending
                  }
                  onClick={() => action.mutate("cancel")}
                >
                  Cancel
                </button>
              </div>
            ) : null}
          </div>

          <div className="card">
            <h2>Items</h2>
            <table className="table">
              <thead>
                <tr>
                  <th>SKU</th>
                  <th>Warehouse</th>
                  <th className="num">Quantity</th>
                  <th className="num">Unit price</th>
                  <th className="num">Line total</th>
                  <th>Reservation</th>
                </tr>
              </thead>
              <tbody>
                {order.data.items.map((item) => (
                  <tr key={item.id}>
                    <td className="mono">{item.sku}</td>
                    <td>#{item.warehouse_id}</td>
                    <td className="num">{item.quantity}</td>
                    <td className="num">{formatMoney(item.unit_price)}</td>
                    <td className="num">{formatMoney(item.line_total)}</td>
                    <td>
                      {item.reservation_status ? (
                        <StatusBadge status={item.reservation_status} />
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="card">
            <h2>Status history</h2>
            {order.data.history.length === 0 ? (
              <p className="muted">No transitions recorded yet.</p>
            ) : (
              <ol className="timeline">
                {order.data.history.map((entry, index) => (
                  <li key={index}>
                    <span className="timeline-time">
                      {formatDateTime(entry.created_at)}
                    </span>
                    <span>
                      {entry.from_status ?? "—"} → <strong>{entry.to_status}</strong>
                    </span>
                    {entry.reason ? (
                      <span className="muted"> — {entry.reason}</span>
                    ) : null}
                  </li>
                ))}
              </ol>
            )}
          </div>
        </>
      ) : null}
    </PageShell>
  );
}
