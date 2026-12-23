import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { usersApi } from "../api/resources";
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
import type { RoleName, UserDetail } from "../types/api";

const PAGE_SIZE = 10;

export function UsersPage() {
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<UserDetail | null>(null);

  const users = useQuery({
    queryKey: ["users", { page, search }],
    queryFn: () =>
      usersApi.list({ page, page_size: PAGE_SIZE, q: search || undefined }),
  });

  const roles = useQuery({
    queryKey: ["roles"],
    queryFn: usersApi.roles,
  });

  const roleOptions = (roles.data ?? []).map((role) => role.name as RoleName);

  const updateMutation = useMutation({
    mutationFn: (input: { id: number; roles: RoleName[]; is_active: boolean }) =>
      usersApi.update(input.id, {
        roles: input.roles,
        is_active: input.is_active,
      }),
    onSuccess: async () => {
      setEditing(null);
      await queryClient.invalidateQueries({ queryKey: ["users"] });
    },
  });

  return (
    <PageShell
      title="Users"
      subtitle="Administrator-only user and role management."
      actions={
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => setCreateOpen(true)}
        >
          New user
        </button>
      }
    >
      <div className="toolbar">
        <input
          type="search"
          placeholder="Search by email or name…"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
            setPage(1);
          }}
        />
      </div>

      <ErrorBanner error={updateMutation.error} />

      {users.isPending ? <LoadingBlock /> : null}
      {users.isError ? (
        <ErrorBlock error={users.error} onRetry={() => users.refetch()} />
      ) : null}

      {users.data ? (
        users.data.items.length === 0 ? (
          <EmptyBlock label="No users match your search." />
        ) : (
          <>
            <table className="table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Email</th>
                  <th>Roles</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {users.data.items.map((user) => (
                  <tr key={user.id}>
                    <td>{user.full_name}</td>
                    <td className="mono">{user.email}</td>
                    <td>{user.roles.join(", ") || "—"}</td>
                    <td>
                      <span
                        className={`badge badge-${user.is_active ? "success" : "neutral"}`}
                      >
                        {user.is_active ? "Active" : "Disabled"}
                      </span>
                    </td>
                    <td className="row-actions">
                      <button
                        type="button"
                        className="btn btn-link"
                        onClick={() => {
                          updateMutation.reset();
                          setEditing(user);
                        }}
                      >
                        Edit
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pagination
              page={users.data.page}
              pages={users.data.pages}
              total={users.data.total}
              pageSize={users.data.page_size}
              onPageChange={setPage}
            />
          </>
        )
      ) : null}

      <CreateUserDialog
        open={createOpen}
        roleOptions={roleOptions}
        onClose={() => setCreateOpen(false)}
        onCreated={async () => {
          setCreateOpen(false);
          await queryClient.invalidateQueries({ queryKey: ["users"] });
        }}
      />

      <EditUserDialog
        user={editing}
        roleOptions={roleOptions}
        saving={updateMutation.isPending}
        onClose={() => setEditing(null)}
        onSave={(roles2, isActive) => {
          if (editing) {
            updateMutation.mutate({
              id: editing.id,
              roles: roles2,
              is_active: isActive,
            });
          }
        }}
      />
    </PageShell>
  );
}

function CreateUserDialog({
  open,
  roleOptions,
  onClose,
  onCreated,
}: {
  open: boolean;
  roleOptions: RoleName[];
  onClose: () => void;
  onCreated: () => void;
}) {
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [roles, setRoles] = useState<RoleName[]>([]);

  const mutation = useMutation({
    mutationFn: () =>
      usersApi.create({
        email: email.trim(),
        full_name: fullName.trim(),
        password,
        roles,
      }),
    onSuccess: () => {
      setEmail("");
      setFullName("");
      setPassword("");
      setRoles([]);
      onCreated();
    },
  });

  return (
    <Modal
      open={open}
      title="New user"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={mutation.isPending}
            onClick={() => mutation.mutate()}
          >
            {mutation.isPending ? "Creating…" : "Create user"}
          </button>
        </>
      }
    >
      <ErrorBanner error={mutation.error} />
      <Field label="Full name" htmlFor="user-name">
        <input
          id="user-name"
          value={fullName}
          onChange={(event) => setFullName(event.target.value)}
          required
        />
      </Field>
      <Field label="Email" htmlFor="user-email">
        <input
          id="user-email"
          type="email"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          required
        />
      </Field>
      <Field
        label="Password"
        htmlFor="user-password"
        hint="At least 8 characters."
      >
        <input
          id="user-password"
          type="password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          required
        />
      </Field>
      <RoleChecklist
        roleOptions={roleOptions}
        selected={roles}
        onChange={setRoles}
      />
    </Modal>
  );
}

function EditUserDialog({
  user,
  roleOptions,
  saving,
  onClose,
  onSave,
}: {
  user: UserDetail | null;
  roleOptions: RoleName[];
  saving: boolean;
  onClose: () => void;
  onSave: (roles: RoleName[], isActive: boolean) => void;
}) {
  const [roles, setRoles] = useState<RoleName[]>([]);
  const [isActive, setIsActive] = useState(true);
  const [initialised, setInitialised] = useState<number | null>(null);

  if (user && initialised !== user.id) {
    setRoles(user.roles as RoleName[]);
    setIsActive(user.is_active);
    setInitialised(user.id);
  }

  return (
    <Modal
      open={user !== null}
      title={user ? `Edit ${user.email}` : "Edit user"}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancel
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={saving}
            onClick={() => onSave(roles, isActive)}
          >
            {saving ? "Saving…" : "Save changes"}
          </button>
        </>
      }
    >
      <RoleChecklist roleOptions={roleOptions} selected={roles} onChange={setRoles} />
      <label className="checkbox">
        <input
          type="checkbox"
          checked={isActive}
          onChange={(event) => setIsActive(event.target.checked)}
        />
        Account active
      </label>
    </Modal>
  );
}

function RoleChecklist({
  roleOptions,
  selected,
  onChange,
}: {
  roleOptions: RoleName[];
  selected: RoleName[];
  onChange: (roles: RoleName[]) => void;
}) {
  const toggle = (role: RoleName) => {
    if (selected.includes(role)) {
      onChange(selected.filter((item) => item !== role));
    } else {
      onChange([...selected, role]);
    }
  };

  return (
    <div className="field">
      <span className="field-label">Roles</span>
      <div className="checkbox-group">
        {roleOptions.map((role) => (
          <label className="checkbox" key={role}>
            <input
              type="checkbox"
              checked={selected.includes(role)}
              onChange={() => toggle(role)}
            />
            {role}
          </label>
        ))}
      </div>
    </div>
  );
}
