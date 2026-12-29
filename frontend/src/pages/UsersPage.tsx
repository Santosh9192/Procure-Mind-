import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { userApi } from "../lib/endpoints";
import type { User } from "../lib/types";
import { formatDateTime, getErrorMessage, initials } from "../lib/utils";
import { roleLabel } from "../lib/permissions";
import { useAuthStore } from "../store/auth";
import { toast } from "../store/ui";
import { Icon } from "../components/icons";
import {
  Button,
  EmptyState,
  ErrorState,
  Field,
  Input,
  Modal,
  PageHeader,
  SearchInput,
  Select,
  StatusBadge,
  TableSkeleton,
} from "../components/ui";

const createSchema = z.object({
  full_name: z.string().min(2, "Enter the full name.").max(255),
  email: z.string().min(1, "Enter an email.").email("Enter a valid email."),
  password: z
    .string()
    .min(10, "Password must have at least 10 characters.")
    .regex(/[A-Za-z]/, "Password must contain a letter.")
    .regex(/\d/, "Password must contain a number."),
  role: z.enum(["admin", "procurement_manager", "auditor"]),
});

type CreateValues = z.infer<typeof createSchema>;

function CreateUserModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const form = useForm<CreateValues>({
    resolver: zodResolver(createSchema),
    defaultValues: { full_name: "", email: "", password: "", role: "auditor" },
  });
  const mutation = useMutation({
    mutationFn: (values: CreateValues) => userApi.create(values),
    onSuccess: (user) => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
      toast("User created", "success", `${user.full_name} can now sign in.`);
      form.reset();
      onClose();
    },
    onError: (error) => toast("Could not create user", "error", getErrorMessage(error)),
  });

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Add a user"
      description="The user joins this organization. Roles control access to write and review actions."
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button icon="plus" loading={mutation.isPending} onClick={form.handleSubmit((values) => mutation.mutate(values))}>
            Create user
          </Button>
        </>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Full name" error={form.formState.errors.full_name?.message} required>
          <Input placeholder="Jordan Lee" {...form.register("full_name")} />
        </Field>
        <Field label="Email" error={form.formState.errors.email?.message} required>
          <Input type="email" placeholder="jordan@company.com" {...form.register("email")} />
        </Field>
        <Field label="Temporary password" error={form.formState.errors.password?.message} required hint="At least 10 characters, with a letter and a number.">
          <Input type="password" placeholder="Set a strong password" {...form.register("password")} />
        </Field>
        <Field label="Role" error={form.formState.errors.role?.message} required>
          <Select {...form.register("role")}>
            <option value="auditor">Auditor (read only)</option>
            <option value="procurement_manager">Procurement manager</option>
            <option value="admin">Administrator</option>
          </Select>
        </Field>
      </div>
    </Modal>
  );
}

function EditUserModal({ user, onClose }: { user: User | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const currentUser = useAuthStore((state) => state.user);
  const [fullName, setFullName] = useState(user?.full_name ?? "");
  const [role, setRole] = useState(user?.role ?? "auditor");
  const [active, setActive] = useState(user?.is_active ?? true);

  const mutation = useMutation({
    mutationFn: () => userApi.update(user?.id ?? "", { full_name: fullName, role, is_active: active }),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
      toast("User updated", "success", `${updated.full_name} was saved.`);
      onClose();
    },
    onError: (error) => toast("Could not update user", "error", getErrorMessage(error)),
  });

  return (
    <Modal
      open={Boolean(user)}
      onClose={onClose}
      title={`Edit ${user?.full_name ?? "user"}`}
      description="Role changes take effect on the next request."
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button loading={mutation.isPending} onClick={() => mutation.mutate()}>
            Save user
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field label="Full name" required>
          <Input value={fullName} onChange={(event) => setFullName(event.target.value)} />
        </Field>
        <Field label="Role">
          <Select value={role} onChange={(event) => setRole(event.target.value as User["role"])} disabled={user?.id === currentUser?.id}>
            <option value="auditor">Auditor (read only)</option>
            <option value="procurement_manager">Procurement manager</option>
            <option value="admin">Administrator</option>
          </Select>
        </Field>
        <label className="flex items-center gap-2.5 rounded-lg border border-slate-200 px-3 py-2.5 text-xs text-slate-700">
          <input
            type="checkbox"
            checked={active}
            onChange={(event) => setActive(event.target.checked)}
            disabled={user?.id === currentUser?.id}
            className="h-4 w-4 rounded border-slate-300 text-brand-600 focus:ring-brand-500"
          />
          Account is active
        </label>
        {user?.id === currentUser?.id ? (
          <p className="text-[11px] text-slate-400">You cannot change your own role or deactivate yourself.</p>
        ) : null}
      </div>
    </Modal>
  );
}

export function UsersPage() {
  const currentUser = useAuthStore((state) => state.user);
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [editTarget, setEditTarget] = useState<User | null>(null);
  const [deactivateTarget, setDeactivateTarget] = useState<User | null>(null);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["users"],
    queryFn: () => userApi.list({ limit: 100, offset: 0 }),
  });

  const deactivate = useMutation({
    mutationFn: (id: string) => userApi.deactivate(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
      toast("User deactivated", "success", "The account can no longer sign in.");
      setDeactivateTarget(null);
    },
    onError: (caught) => toast("Could not deactivate user", "error", getErrorMessage(caught)),
  });

  const items = (data?.items ?? []).filter((user) => {
    const term = search.trim().toLowerCase();
    if (!term) return true;
    return user.full_name.toLowerCase().includes(term) || user.email.toLowerCase().includes(term);
  });

  return (
    <>
      <PageHeader
        eyebrow="Governance"
        title="User management"
        description="Organization members, roles and account status."
        actions={
          <Button icon="plus" onClick={() => setCreateOpen(true)}>
            Add user
          </Button>
        }
      />

      <div className="card mb-4 flex flex-wrap items-center gap-2 p-3">
        <SearchInput value={search} onChange={setSearch} placeholder="Search name or email…" className="w-full sm:w-80" />
        <span className="ml-auto text-[11px] text-slate-400">Auditors have read-only access. Managers can review investigations.</span>
      </div>

      <div className="card overflow-hidden">
        {isLoading ? (
          <TableSkeleton rows={6} columns={6} />
        ) : isError ? (
          <ErrorState message={getErrorMessage(error)} onRetry={() => refetch()} compact />
        ) : items.length === 0 ? (
          <EmptyState
            icon="users"
            title={search ? "No users match this search" : "No users in this organization"}
            description={search ? "Clear the search and try again." : "Add a teammate to start collaborating."}
            action={!search ? <Button icon="plus" onClick={() => setCreateOpen(true)}>Add a user</Button> : undefined}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] text-left">
              <thead className="table-head">
                <tr>
                  <th className="px-5 py-3">User</th>
                  <th className="px-5 py-3">Role</th>
                  <th className="px-5 py-3">Status</th>
                  <th className="px-5 py-3">Last login</th>
                  <th className="px-5 py-3">Created</th>
                  <th className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((user) => (
                  <tr key={user.id} className="border-b border-slate-100 last:border-0 hover:bg-slate-50/70">
                    <td className="px-5 py-3.5">
                      <div className="flex items-center gap-3">
                        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-navy-900 text-[10px] font-bold text-white">
                          {initials(user.full_name)}
                        </span>
                        <div className="min-w-0">
                          <p className="flex items-center gap-1.5 text-xs font-semibold text-navy-900">
                            {user.full_name}
                            {user.id === currentUser?.id ? (
                              <span className="rounded bg-brand-50 px-1.5 py-0.5 text-[9px] font-bold uppercase text-brand-600">You</span>
                            ) : null}
                          </p>
                          <p className="truncate text-[10px] text-slate-400">{user.email}</p>
                        </div>
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-5 py-3.5">
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-600">
                        {roleLabel(user.role)}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-5 py-3.5">
                      <StatusBadge value={user.is_active ? "active" : "inactive"} label={user.is_active ? "Active" : "Inactive"} />
                    </td>
                    <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-500">{formatDateTime(user.last_login_at)}</td>
                    <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-500">{formatDateTime(user.created_at)}</td>
                    <td className="whitespace-nowrap px-5 py-3.5 text-right">
                      <div className="flex items-center justify-end gap-1">
                        <Button variant="ghost" size="sm" icon="settings" onClick={() => setEditTarget(user)}>
                          Edit
                        </Button>
                        {user.is_active && user.id !== currentUser?.id ? (
                          <button
                            type="button"
                            onClick={() => setDeactivateTarget(user)}
                            className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-rose-500 hover:bg-rose-50"
                            aria-label={`Deactivate ${user.full_name}`}
                            title="Deactivate user"
                          >
                            <Icon name="trash" size={15} />
                          </button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <CreateUserModal open={createOpen} onClose={() => setCreateOpen(false)} />
      <EditUserModal key={editTarget?.id ?? "none"} user={editTarget} onClose={() => setEditTarget(null)} />

      <Modal
        open={Boolean(deactivateTarget)}
        onClose={() => setDeactivateTarget(null)}
        title="Deactivate this user?"
        description="The account keeps its history but can no longer sign in."
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setDeactivateTarget(null)} disabled={deactivate.isPending}>
              Cancel
            </Button>
            <Button variant="danger" icon="trash" loading={deactivate.isPending} onClick={() => deactivateTarget && deactivate.mutate(deactivateTarget.id)}>
              Deactivate
            </Button>
          </>
        }
      >
        <p className="text-sm text-slate-600">{deactivateTarget?.full_name}</p>
        <p className="mt-1 text-xs text-slate-400">{deactivateTarget?.email}</p>
      </Modal>
    </>
  );
}
