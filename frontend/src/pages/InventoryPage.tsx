import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState, type FormEvent } from "react";
import { inventoryApi, productsApi, warehousesApi } from "../api/resources";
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
} from "../components/StateViews";
import { formatDateTime } from "../lib/format";

const PAGE_SIZE = 10;

type Dialog = "receipt" | "adjustment" | null;

export function InventoryPage() {
  const { canManageInventory } = useAuth();
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [lowStockOnly, setLowStockOnly] = useState(false);
  const [dialog, setDialog] = useState<Dialog>(null);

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

  const balances = useQuery({
    queryKey: ["inventory", "balances", { page, lowStockOnly }],
    queryFn: () =>
      inventoryApi.listBalances({
        page,
        page_size: PAGE_SIZE,
        low_stock: lowStockOnly || undefined,
      }),
  });

  const productName = useMemo(() => {
    const map = new Map<number, { sku: string; name: string }>();
    reference.data?.products.forEach((product) => {
      map.set(product.id, { sku: product.sku, name: product.name });
    });
    return map;
  }, [reference.data]);

  const warehouseName = useMemo(() => {
    const map = new Map<number, string>();
    reference.data?.warehouses.forEach((warehouse) => {
      map.set(warehouse.id, `${warehouse.code} — ${warehouse.name}`);
    });
    return map;
  }, [reference.data]);

  const onSaved = async () => {
    setDialog(null);
    await queryClient.invalidateQueries({ queryKey: ["inventory"] });
    await queryClient.invalidateQueries({ queryKey: ["dashboard"] });
  };

  return (
    <PageShell
      title="Inventory"
      subtitle="On-hand and reserved quantities per product and warehouse."
      actions={
        canManageInventory ? (
          <>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => setDialog("adjustment")}
            >
              Adjust stock
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => setDialog("receipt")}
            >
              Receive stock
            </button>
          </>
        ) : null
      }
    >
      <div className="toolbar">
        <label className="checkbox">
          <input
            type="checkbox"
            checked={lowStockOnly}
            onChange={(event) => {
              setLowStockOnly(event.target.checked);
              setPage(1);
            }}
          />
          Only low stock
        </label>
      </div>

      {balances.isPending ? <LoadingBlock /> : null}
      {balances.isError ? (
        <ErrorBlock error={balances.error} onRetry={() => balances.refetch()} />
      ) : null}

      {balances.data ? (
        balances.data.items.length === 0 ? (
          <EmptyBlock label="No inventory balances recorded yet." />
        ) : (
          <>
            <table className="table">
              <thead>
                <tr>
                  <th>Product</th>
                  <th>Warehouse</th>
                  <th className="num">On hand</th>
                  <th className="num">Reserved</th>
                  <th className="num">Available</th>
                  <th>Updated</th>
                </tr>
              </thead>
              <tbody>
                {balances.data.items.map((balance) => {
                  const product = productName.get(balance.product_id);
                  return (
                    <tr key={`${balance.product_id}-${balance.warehouse_id}`}>
                      <td>
                        {product ? (
                          <>
                            <span className="mono">{product.sku}</span>
                            <span className="muted"> {product.name}</span>
                          </>
                        ) : (
                          `#${balance.product_id}`
                        )}
                      </td>
                      <td>
                        {warehouseName.get(balance.warehouse_id) ??
                          `#${balance.warehouse_id}`}
                      </td>
                      <td className="num">{balance.quantity_on_hand}</td>
                      <td className="num">{balance.quantity_reserved}</td>
                      <td className="num">{balance.quantity_available}</td>
                      <td>{formatDateTime(balance.updated_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <Pagination
              page={balances.data.page}
              pages={balances.data.pages}
              total={balances.data.total}
              pageSize={balances.data.page_size}
              onPageChange={setPage}
            />
          </>
        )
      ) : null}

      <StockDialog
        mode={dialog}
        products={reference.data?.products ?? []}
        warehouses={reference.data?.warehouses ?? []}
        onClose={() => setDialog(null)}
        onSaved={onSaved}
      />
    </PageShell>
  );
}

function StockDialog({
  mode,
  products,
  warehouses,
  onClose,
  onSaved,
}: {
  mode: Dialog;
  products: { id: number; sku: string; name: string }[];
  warehouses: { id: number; code: string; name: string }[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [productId, setProductId] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [reason, setReason] = useState("");

  const mutation = useMutation({
    mutationFn: async (event: FormEvent | null) => {
      void event;
      const product = Number(productId);
      const warehouse = Number(warehouseId);
      const amount = Number(quantity);
      if (mode === "receipt") {
        return inventoryApi.receive({
          product_id: product,
          warehouse_id: warehouse,
          quantity: amount,
          reason: reason.trim() || undefined,
        });
      }
      return inventoryApi.adjust({
        product_id: product,
        warehouse_id: warehouse,
        quantity_delta: amount,
        reason: reason.trim(),
      });
    },
    onSuccess: onSaved,
  });

  const title = mode === "receipt" ? "Receive stock" : "Adjust stock";

  return (
    <Modal
      open={mode !== null}
      title={title}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button
            type="submit"
            form="stock-form"
            className="btn btn-primary"
            disabled={mutation.isPending}
          >
            {mutation.isPending ? "Saving…" : "Save"}
          </button>
        </>
      }
    >
      <form
        id="stock-form"
        onSubmit={(event) => {
          event.preventDefault();
          mutation.mutate(event);
        }}
      >
        <ErrorBanner error={mutation.error} />
        <Field label="Product" htmlFor="stock-product">
          <select
            id="stock-product"
            value={productId}
            onChange={(event) => setProductId(event.target.value)}
            required
          >
            <option value="">Select a product…</option>
            {products.map((product) => (
              <option key={product.id} value={product.id}>
                {product.sku} — {product.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Warehouse" htmlFor="stock-warehouse">
          <select
            id="stock-warehouse"
            value={warehouseId}
            onChange={(event) => setWarehouseId(event.target.value)}
            required
          >
            <option value="">Select a warehouse…</option>
            {warehouses.map((warehouse) => (
              <option key={warehouse.id} value={warehouse.id}>
                {warehouse.code} — {warehouse.name}
              </option>
            ))}
          </select>
        </Field>
        <Field
          label={mode === "receipt" ? "Quantity received" : "Quantity delta"}
          htmlFor="stock-quantity"
          hint={
            mode === "adjustment"
              ? "Use a negative number to reduce on-hand stock."
              : undefined
          }
        >
          <input
            id="stock-quantity"
            type="number"
            value={quantity}
            onChange={(event) => setQuantity(event.target.value)}
            required
          />
        </Field>
        <Field
          label="Reason"
          htmlFor="stock-reason"
          hint={mode === "adjustment" ? "Required for adjustments." : "Optional."}
        >
          <input
            id="stock-reason"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            required={mode === "adjustment"}
          />
        </Field>
      </form>
    </Modal>
  );
}
