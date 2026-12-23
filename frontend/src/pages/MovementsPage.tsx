import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { inventoryApi, productsApi, warehousesApi } from "../api/resources";
import { Pagination } from "../components/Pagination";
import {
  EmptyBlock,
  ErrorBlock,
  LoadingBlock,
  PageShell,
  StatusBadge,
} from "../components/StateViews";
import { formatDateTime, signedQuantity } from "../lib/format";

const PAGE_SIZE = 20;
const MOVEMENT_TYPES = ["RECEIPT", "ADJUSTMENT", "RESERVATION", "RELEASE", "FULFILL"];

export function MovementsPage() {
  const [page, setPage] = useState(1);
  const [productId, setProductId] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [movementType, setMovementType] = useState("");

  const reference = useQuery({
    queryKey: ["inventory", "reference"],
    queryFn: async () => {
      const [products, warehouses] = await Promise.all([
        productsApi.list({ page_size: 100, sort: "sku", order: "asc" }),
        warehousesApi.list({ page_size: 100, sort: "code", order: "asc" }),
      ]);
      return { products: products.items, warehouses: warehouses.items };
    },
  });

  const movements = useQuery({
    queryKey: ["inventory", "movements", { page, productId, warehouseId, movementType }],
    queryFn: () =>
      inventoryApi.listMovements({
        page,
        page_size: PAGE_SIZE,
        product_id: productId || undefined,
        warehouse_id: warehouseId || undefined,
        movement_type: movementType || undefined,
      }),
  });

  const productLabel = useMemo(() => {
    const map = new Map<number, string>();
    reference.data?.products.forEach((product) => map.set(product.id, product.sku));
    return map;
  }, [reference.data]);

  const warehouseLabel = useMemo(() => {
    const map = new Map<number, string>();
    reference.data?.warehouses.forEach((warehouse) =>
      map.set(warehouse.id, warehouse.code),
    );
    return map;
  }, [reference.data]);

  return (
    <PageShell
      title="Stock movements"
      subtitle="Append-only ledger of every stock change."
    >
      <div className="toolbar">
        <select
          aria-label="Filter by product"
          value={productId}
          onChange={(event) => {
            setProductId(event.target.value);
            setPage(1);
          }}
        >
          <option value="">All products</option>
          {reference.data?.products.map((product) => (
            <option key={product.id} value={product.id}>
              {product.sku} — {product.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by warehouse"
          value={warehouseId}
          onChange={(event) => {
            setWarehouseId(event.target.value);
            setPage(1);
          }}
        >
          <option value="">All warehouses</option>
          {reference.data?.warehouses.map((warehouse) => (
            <option key={warehouse.id} value={warehouse.id}>
              {warehouse.code} — {warehouse.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by type"
          value={movementType}
          onChange={(event) => {
            setMovementType(event.target.value);
            setPage(1);
          }}
        >
          <option value="">All types</option>
          {MOVEMENT_TYPES.map((type) => (
            <option key={type} value={type}>
              {type}
            </option>
          ))}
        </select>
      </div>

      {movements.isPending ? <LoadingBlock /> : null}
      {movements.isError ? (
        <ErrorBlock error={movements.error} onRetry={() => movements.refetch()} />
      ) : null}

      {movements.data ? (
        movements.data.items.length === 0 ? (
          <EmptyBlock label="No movements match these filters." />
        ) : (
          <>
            <table className="table">
              <thead>
                <tr>
                  <th>When</th>
                  <th>Type</th>
                  <th>Product</th>
                  <th>Warehouse</th>
                  <th className="num">On hand Δ</th>
                  <th className="num">Reserved Δ</th>
                  <th className="num">On hand after</th>
                  <th>Reference</th>
                </tr>
              </thead>
              <tbody>
                {movements.data.items.map((movement) => (
                  <tr key={movement.id}>
                    <td>{formatDateTime(movement.created_at)}</td>
                    <td>
                      <StatusBadge status={movement.movement_type} />
                    </td>
                    <td>{productLabel.get(movement.product_id) ?? `#${movement.product_id}`}</td>
                    <td>
                      {warehouseLabel.get(movement.warehouse_id) ??
                        `#${movement.warehouse_id}`}
                    </td>
                    <td className="num">
                      {signedQuantity(movement.quantity_delta_on_hand)}
                    </td>
                    <td className="num">
                      {signedQuantity(movement.quantity_delta_reserved)}
                    </td>
                    <td className="num">{movement.on_hand_after}</td>
                    <td>
                      {movement.reference_type
                        ? `${movement.reference_type} #${movement.reference_id ?? "—"}`
                        : movement.reason ?? "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pagination
              page={movements.data.page}
              pages={movements.data.pages}
              total={movements.data.total}
              pageSize={movements.data.page_size}
              onPageChange={setPage}
            />
          </>
        )
      ) : null}
    </PageShell>
  );
}
