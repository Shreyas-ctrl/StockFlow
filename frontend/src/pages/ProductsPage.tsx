import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { productsApi } from "../api/resources";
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
import { formatMoney } from "../lib/format";
import type { Product } from "../types/api";

const PAGE_SIZE = 10;

interface ProductFormState {
  sku: string;
  name: string;
  description: string;
  unit_price: string;
  unit_of_measure: string;
  low_stock_threshold: string;
}

const EMPTY_FORM: ProductFormState = {
  sku: "",
  name: "",
  description: "",
  unit_price: "0.00",
  unit_of_measure: "UNIT",
  low_stock_threshold: "0",
};

export function ProductsPage() {
  const { canManageInventory } = useAuth();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Product | null>(null);
  const [form, setForm] = useState<ProductFormState>(EMPTY_FORM);

  const query = useQuery({
    queryKey: ["products", { search, page }],
    queryFn: () =>
      productsApi.list({
        q: search || undefined,
        page,
        page_size: PAGE_SIZE,
        sort: "sku",
        order: "asc",
      }),
  });

  const saveMutation = useMutation({
    mutationFn: (values: ProductFormState) => {
      const payload = {
        name: values.name.trim(),
        description: values.description.trim() || null,
        unit_price: values.unit_price,
        unit_of_measure: values.unit_of_measure.trim() || "UNIT",
        low_stock_threshold: Number(values.low_stock_threshold) || 0,
      };
      if (editing) {
        return productsApi.update(editing.id, payload);
      }
      return productsApi.create({ sku: values.sku.trim(), ...payload });
    },
    onSuccess: async () => {
      setModalOpen(false);
      setEditing(null);
      setForm(EMPTY_FORM);
      await queryClient.invalidateQueries({ queryKey: ["products"] });
    },
  });

  const openCreate = () => {
    setEditing(null);
    setForm(EMPTY_FORM);
    saveMutation.reset();
    setModalOpen(true);
  };

  const openEdit = (product: Product) => {
    setEditing(product);
    setForm({
      sku: product.sku,
      name: product.name,
      description: product.description ?? "",
      unit_price: product.unit_price,
      unit_of_measure: product.unit_of_measure,
      low_stock_threshold: String(product.low_stock_threshold),
    });
    saveMutation.reset();
    setModalOpen(true);
  };

  return (
    <PageShell
      title="Products"
      subtitle="The catalogue of sellable items."
      actions={
        canManageInventory ? (
          <button type="button" className="btn btn-primary" onClick={openCreate}>
            New product
          </button>
        ) : null
      }
    >
      <div className="toolbar">
        <input
          type="search"
          placeholder="Search by SKU or name…"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
            setPage(1);
          }}
        />
      </div>

      {query.isPending ? <LoadingBlock /> : null}
      {query.isError ? (
        <ErrorBlock error={query.error} onRetry={() => query.refetch()} />
      ) : null}

      {query.data ? (
        query.data.items.length === 0 ? (
          <EmptyBlock label="No products match your search." />
        ) : (
          <>
            <table className="table">
              <thead>
                <tr>
                  <th>SKU</th>
                  <th>Name</th>
                  <th className="num">Unit price</th>
                  <th className="num">Low stock at</th>
                  <th>Status</th>
                  {canManageInventory ? <th /> : null}
                </tr>
              </thead>
              <tbody>
                {query.data.items.map((product) => (
                  <tr key={product.id}>
                    <td className="mono">{product.sku}</td>
                    <td>{product.name}</td>
                    <td className="num">{formatMoney(product.unit_price)}</td>
                    <td className="num">{product.low_stock_threshold}</td>
                    <td>
                      <span
                        className={`badge badge-${product.is_active ? "success" : "neutral"}`}
                      >
                        {product.is_active ? "Active" : "Inactive"}
                      </span>
                    </td>
                    {canManageInventory ? (
                      <td className="row-actions">
                        <button
                          type="button"
                          className="btn btn-link"
                          onClick={() => openEdit(product)}
                        >
                          Edit
                        </button>
                      </td>
                    ) : null}
                  </tr>
                ))}
              </tbody>
            </table>
            <Pagination
              page={query.data.page}
              pages={query.data.pages}
              total={query.data.total}
              pageSize={query.data.page_size}
              onPageChange={setPage}
            />
          </>
        )
      ) : null}

      <Modal
        open={modalOpen}
        title={editing ? `Edit ${editing.sku}` : "New product"}
        onClose={() => setModalOpen(false)}
        footer={
          <>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => setModalOpen(false)}
            >
              Cancel
            </button>
            <button
              type="submit"
              form="product-form"
              className="btn btn-primary"
              disabled={saveMutation.isPending}
            >
              {saveMutation.isPending ? "Saving…" : "Save"}
            </button>
          </>
        }
      >
        <form
          id="product-form"
          onSubmit={(event) => {
            event.preventDefault();
            saveMutation.mutate(form);
          }}
        >
          <ErrorBanner error={saveMutation.error} />
          <Field label="SKU" htmlFor="product-sku">
            <input
              id="product-sku"
              value={form.sku}
              disabled={Boolean(editing)}
              onChange={(event) => setForm({ ...form, sku: event.target.value })}
              required
            />
          </Field>
          <Field label="Name" htmlFor="product-name">
            <input
              id="product-name"
              value={form.name}
              onChange={(event) => setForm({ ...form, name: event.target.value })}
              required
            />
          </Field>
          <Field label="Description" htmlFor="product-description">
            <textarea
              id="product-description"
              value={form.description}
              onChange={(event) =>
                setForm({ ...form, description: event.target.value })
              }
            />
          </Field>
          <div className="form-row">
            <Field label="Unit price" htmlFor="product-price">
              <input
                id="product-price"
                type="number"
                min="0"
                step="0.01"
                value={form.unit_price}
                onChange={(event) =>
                  setForm({ ...form, unit_price: event.target.value })
                }
                required
              />
            </Field>
            <Field label="Unit of measure" htmlFor="product-uom">
              <input
                id="product-uom"
                value={form.unit_of_measure}
                onChange={(event) =>
                  setForm({ ...form, unit_of_measure: event.target.value })
                }
              />
            </Field>
            <Field label="Low stock threshold" htmlFor="product-threshold">
              <input
                id="product-threshold"
                type="number"
                min="0"
                value={form.low_stock_threshold}
                onChange={(event) =>
                  setForm({ ...form, low_stock_threshold: event.target.value })
                }
              />
            </Field>
          </div>
        </form>
      </Modal>
    </PageShell>
  );
}
