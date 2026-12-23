import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { warehousesApi } from "../api/resources";
import { useAuth } from "../auth/context";
import { Field } from "../components/Field";
import { Modal } from "../components/Modal";
import {
  EmptyBlock,
  ErrorBanner,
  ErrorBlock,
  LoadingBlock,
  PageShell,
} from "../components/StateViews";
import type { Warehouse } from "../types/api";

interface WarehouseFormState {
  code: string;
  name: string;
  address_line: string;
  city: string;
  country: string;
}

const EMPTY_FORM: WarehouseFormState = {
  code: "",
  name: "",
  address_line: "",
  city: "",
  country: "",
};

export function WarehousesPage() {
  const { canManageInventory } = useAuth();
  const queryClient = useQueryClient();
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Warehouse | null>(null);
  const [form, setForm] = useState<WarehouseFormState>(EMPTY_FORM);

  const query = useQuery({
    queryKey: ["warehouses"],
    queryFn: () =>
      warehousesApi.list({ page_size: 100, sort: "code", order: "asc" }),
  });

  const saveMutation = useMutation({
    mutationFn: (values: WarehouseFormState) => {
      const payload = {
        name: values.name.trim(),
        address_line: values.address_line.trim() || null,
        city: values.city.trim() || null,
        country: values.country.trim() || null,
      };
      if (editing) {
        return warehousesApi.update(editing.id, payload);
      }
      return warehousesApi.create({ code: values.code.trim(), ...payload });
    },
    onSuccess: async () => {
      setModalOpen(false);
      setEditing(null);
      setForm(EMPTY_FORM);
      await queryClient.invalidateQueries({ queryKey: ["warehouses"] });
    },
  });

  const toggleActive = useMutation({
    mutationFn: (warehouse: Warehouse) =>
      warehousesApi.update(warehouse.id, { is_active: !warehouse.is_active }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["warehouses"] });
    },
  });

  const openCreate = () => {
    setEditing(null);
    setForm(EMPTY_FORM);
    saveMutation.reset();
    setModalOpen(true);
  };

  const openEdit = (warehouse: Warehouse) => {
    setEditing(warehouse);
    setForm({
      code: warehouse.code,
      name: warehouse.name,
      address_line: warehouse.address_line ?? "",
      city: warehouse.city ?? "",
      country: warehouse.country ?? "",
    });
    saveMutation.reset();
    setModalOpen(true);
  };

  return (
    <PageShell
      title="Warehouses"
      subtitle="Physical locations that hold stock."
      actions={
        canManageInventory ? (
          <button type="button" className="btn btn-primary" onClick={openCreate}>
            New warehouse
          </button>
        ) : null
      }
    >
      <ErrorBanner error={toggleActive.error} />
      {query.isPending ? <LoadingBlock /> : null}
      {query.isError ? (
        <ErrorBlock error={query.error} onRetry={() => query.refetch()} />
      ) : null}

      {query.data ? (
        query.data.items.length === 0 ? (
          <EmptyBlock label="No warehouses yet." />
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Code</th>
                <th>Name</th>
                <th>City</th>
                <th>Country</th>
                <th>Status</th>
                {canManageInventory ? <th /> : null}
              </tr>
            </thead>
            <tbody>
              {query.data.items.map((warehouse) => (
                <tr key={warehouse.id}>
                  <td className="mono">{warehouse.code}</td>
                  <td>{warehouse.name}</td>
                  <td>{warehouse.city ?? "—"}</td>
                  <td>{warehouse.country ?? "—"}</td>
                  <td>
                    <span
                      className={`badge badge-${warehouse.is_active ? "success" : "neutral"}`}
                    >
                      {warehouse.is_active ? "Active" : "Inactive"}
                    </span>
                  </td>
                  {canManageInventory ? (
                    <td className="row-actions">
                      <button
                        type="button"
                        className="btn btn-link"
                        onClick={() => openEdit(warehouse)}
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        className="btn btn-link"
                        onClick={() => toggleActive.mutate(warehouse)}
                      >
                        {warehouse.is_active ? "Deactivate" : "Activate"}
                      </button>
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        )
      ) : null}

      <Modal
        open={modalOpen}
        title={editing ? `Edit ${editing.code}` : "New warehouse"}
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
              form="warehouse-form"
              className="btn btn-primary"
              disabled={saveMutation.isPending}
            >
              {saveMutation.isPending ? "Saving…" : "Save"}
            </button>
          </>
        }
      >
        <form
          id="warehouse-form"
          onSubmit={(event) => {
            event.preventDefault();
            saveMutation.mutate(form);
          }}
        >
          <ErrorBanner error={saveMutation.error} />
          <Field label="Code" htmlFor="warehouse-code">
            <input
              id="warehouse-code"
              value={form.code}
              disabled={Boolean(editing)}
              onChange={(event) => setForm({ ...form, code: event.target.value })}
              required
            />
          </Field>
          <Field label="Name" htmlFor="warehouse-name">
            <input
              id="warehouse-name"
              value={form.name}
              onChange={(event) => setForm({ ...form, name: event.target.value })}
              required
            />
          </Field>
          <div className="form-row">
            <Field label="Address" htmlFor="warehouse-address">
              <input
                id="warehouse-address"
                value={form.address_line}
                onChange={(event) =>
                  setForm({ ...form, address_line: event.target.value })
                }
              />
            </Field>
            <Field label="City" htmlFor="warehouse-city">
              <input
                id="warehouse-city"
                value={form.city}
                onChange={(event) => setForm({ ...form, city: event.target.value })}
              />
            </Field>
            <Field label="Country" htmlFor="warehouse-country">
              <input
                id="warehouse-country"
                value={form.country}
                onChange={(event) => setForm({ ...form, country: event.target.value })}
              />
            </Field>
          </div>
        </form>
      </Modal>
    </PageShell>
  );
}
