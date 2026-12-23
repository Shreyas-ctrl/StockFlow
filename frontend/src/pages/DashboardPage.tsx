import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { dashboardApi } from "../api/resources";
import {
  EmptyBlock,
  ErrorBlock,
  LoadingBlock,
  PageShell,
  StatusBadge,
} from "../components/StateViews";
import { formatDateTime, signedQuantity } from "../lib/format";

export function DashboardPage() {
  const query = useQuery({
    queryKey: ["dashboard", "summary"],
    queryFn: dashboardApi.summary,
  });

  return (
    <PageShell
      title="Dashboard"
      subtitle="Live operational metrics computed from the database."
    >
      {query.isPending ? <LoadingBlock /> : null}
      {query.isError ? (
        <ErrorBlock error={query.error} onRetry={() => query.refetch()} />
      ) : null}

      {query.data ? (
        <>
          <div className="stat-grid">
            <StatCard label="Active products" value={query.data.active_products} />
            <StatCard label="Active warehouses" value={query.data.active_warehouses} />
            <StatCard label="Pending orders" value={query.data.pending_orders} />
            <StatCard
              label="Low-stock lines"
              value={query.data.low_stock_products.length}
            />
          </div>

          <div className="grid-2">
            <div className="card">
              <h2>Low stock</h2>
              {query.data.low_stock_products.length === 0 ? (
                <EmptyBlock label="No products are below their threshold." />
              ) : (
                <table className="table">
                  <thead>
                    <tr>
                      <th>SKU</th>
                      <th>Product</th>
                      <th className="num">Available</th>
                      <th className="num">Threshold</th>
                    </tr>
                  </thead>
                  <tbody>
                    {query.data.low_stock_products.map((item) => (
                      <tr key={`${item.product_id}-${item.warehouse_id}`}>
                        <td>{item.sku}</td>
                        <td>{item.name}</td>
                        <td className="num">{item.available}</td>
                        <td className="num">{item.threshold}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div className="card">
              <h2>Stock by warehouse</h2>
              {query.data.stock_by_warehouse.length === 0 ? (
                <EmptyBlock label="No stock recorded yet." />
              ) : (
                <table className="table">
                  <thead>
                    <tr>
                      <th>Warehouse</th>
                      <th className="num">On hand</th>
                      <th className="num">Reserved</th>
                    </tr>
                  </thead>
                  <tbody>
                    {query.data.stock_by_warehouse.map((row) => (
                      <tr key={row.warehouse_id}>
                        <td>{row.warehouse}</td>
                        <td className="num">{row.on_hand}</td>
                        <td className="num">{row.reserved}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <h2>Recent movements</h2>
              <Link className="link" to="/movements">
                View all
              </Link>
            </div>
            {query.data.recent_movements.length === 0 ? (
              <EmptyBlock label="No stock movements yet." />
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>When</th>
                    <th>Type</th>
                    <th>Product</th>
                    <th>Warehouse</th>
                    <th className="num">On hand Δ</th>
                    <th className="num">Reserved Δ</th>
                  </tr>
                </thead>
                <tbody>
                  {query.data.recent_movements.map((movement) => (
                    <tr key={movement.id}>
                      <td>{formatDateTime(movement.created_at)}</td>
                      <td>
                        <StatusBadge status={movement.movement_type} />
                      </td>
                      <td>#{movement.product_id}</td>
                      <td>#{movement.warehouse_id}</td>
                      <td className="num">
                        {signedQuantity(movement.quantity_delta_on_hand)}
                      </td>
                      <td className="num">
                        {signedQuantity(movement.quantity_delta_reserved)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      ) : null}
    </PageShell>
  );
}

function StatCard({ label, value }: { label: string; value: number }) {
  return (
    <div className="stat-card">
      <span className="stat-value">{value}</span>
      <span className="stat-label">{label}</span>
    </div>
  );
}
