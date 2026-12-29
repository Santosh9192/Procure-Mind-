import { useDeferredValue, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { vendorApi } from "../lib/endpoints";
import { formatDate, formatMoney, getErrorMessage } from "../lib/utils";
import { canManage } from "../lib/permissions";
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
  Pagination,
  SearchInput,
  Select,
  StatusBadge,
  TableSkeleton,
} from "../components/ui";

const LIMIT = 20;

const vendorSchema = z.object({
  name: z.string().min(2, "Enter the vendor name.").max(255),
  code: z.string().min(1, "Enter a vendor code.").max(64),
  tax_id: z.string().max(64).optional(),
  contact_email: z.string().email("Enter a valid email.").optional().or(z.literal("")),
  phone: z.string().max(64).optional(),
  country: z.string().length(2, "Use a 2-letter country code.").optional().or(z.literal("")),
  bank_name: z.string().max(128).optional(),
  bank_account: z.string().max(64).optional(),
  status: z.enum(["active", "pending_review", "blocked", "inactive"]),
});

type VendorValues = z.infer<typeof vendorSchema>;

function CreateVendorModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const form = useForm<VendorValues>({
    resolver: zodResolver(vendorSchema),
    defaultValues: {
      name: "",
      code: "",
      tax_id: "",
      contact_email: "",
      phone: "",
      country: "",
      bank_name: "",
      bank_account: "",
      status: "pending_review",
    },
  });

  const mutation = useMutation({
    mutationFn: (values: VendorValues) =>
      vendorApi.create({
        ...values,
        tax_id: values.tax_id || null,
        contact_email: values.contact_email || null,
        phone: values.phone || null,
        country: values.country ? values.country.toUpperCase() : null,
        bank_name: values.bank_name || null,
        bank_account: values.bank_account || null,
      }),
    onSuccess: (vendor) => {
      queryClient.invalidateQueries({ queryKey: ["vendors"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      toast("Vendor created", "success", `${vendor.name} is now in the vendor master.`);
      form.reset();
      onClose();
    },
    onError: (error) => toast("Could not create vendor", "error", getErrorMessage(error)),
  });

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Add a vendor"
      description="Create a vendor master record. The masked bank account is returned, never the full number."
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button icon="plus" loading={mutation.isPending} onClick={form.handleSubmit((values) => mutation.mutate(values))}>
            Create vendor
          </Button>
        </>
      }
    >
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={form.handleSubmit((values) => mutation.mutate(values))}>
        <Field label="Vendor name" error={form.formState.errors.name?.message} required>
          <Input placeholder="Northwind Supplies" {...form.register("name")} />
        </Field>
        <Field label="Vendor code" error={form.formState.errors.code?.message} required>
          <Input placeholder="V-0001" {...form.register("code")} />
        </Field>
        <Field label="Tax ID" error={form.formState.errors.tax_id?.message}>
          <Input placeholder="US-94-1234567" {...form.register("tax_id")} />
        </Field>
        <Field label="Contact email" error={form.formState.errors.contact_email?.message}>
          <Input type="email" placeholder="ap@vendor.com" {...form.register("contact_email")} />
        </Field>
        <Field label="Phone" error={form.formState.errors.phone?.message}>
          <Input placeholder="+1 555 0100" {...form.register("phone")} />
        </Field>
        <Field label="Country" error={form.formState.errors.country?.message} hint="Two-letter code, for example US.">
          <Input placeholder="US" maxLength={2} {...form.register("country")} />
        </Field>
        <Field label="Bank name" error={form.formState.errors.bank_name?.message}>
          <Input placeholder="First National Bank" {...form.register("bank_name")} />
        </Field>
        <Field label="Bank account" error={form.formState.errors.bank_account?.message}>
          <Input placeholder="Account number" {...form.register("bank_account")} />
        </Field>
        <Field label="Status" error={form.formState.errors.status?.message}>
          <Select {...form.register("status")}>
            <option value="pending_review">Pending review</option>
            <option value="active">Active</option>
            <option value="blocked">Blocked</option>
            <option value="inactive">Inactive</option>
          </Select>
        </Field>
      </form>
    </Modal>
  );
}

export function VendorsPage() {
  const user = useAuthStore((state) => state.user);
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search.trim());
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [createOpen, setCreateOpen] = useState(false);

  useEffect(() => setOffset(0), [deferredSearch, status]);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["vendors", { deferredSearch, status, offset }],
    queryFn: () =>
      vendorApi.list({
        search: deferredSearch || undefined,
        status: status || undefined,
        limit: LIMIT,
        offset,
      }),
  });

  return (
    <>
      <PageHeader
        eyebrow="Procure to pay"
        title="Vendors"
        description="Vendor master, bank details and risk exposure."
        actions={
          canManage(user?.role) ? (
            <Button icon="plus" onClick={() => setCreateOpen(true)}>
              Add vendor
            </Button>
          ) : null
        }
      />

      <div className="card mb-4 flex flex-wrap items-center gap-2 p-3">
        <SearchInput value={search} onChange={setSearch} placeholder="Search name, code, tax ID or email…" className="w-full sm:w-96" />
        <Select value={status} onChange={(event) => setStatus(event.target.value)} aria-label="Filter by vendor status" className="w-full sm:w-48">
          <option value="">All statuses</option>
          <option value="active">Active</option>
          <option value="pending_review">Pending review</option>
          <option value="blocked">Blocked</option>
          <option value="inactive">Inactive</option>
        </Select>
      </div>

      <div className="card overflow-hidden">
        {isLoading ? (
          <TableSkeleton rows={7} columns={6} />
        ) : isError ? (
          <ErrorState message={getErrorMessage(error)} onRetry={() => refetch()} compact />
        ) : (data?.items.length ?? 0) === 0 ? (
          <EmptyState
            icon="building"
            title={deferredSearch || status ? "No vendors match these filters" : "No vendors yet"}
            description={
              deferredSearch || status
                ? "Clear the filters and try again."
                : "Vendors are created from invoices, or you can add one to the master."
            }
            action={
              canManage(user?.role) && !deferredSearch && !status ? (
                <Button icon="plus" onClick={() => setCreateOpen(true)}>
                  Add the first vendor
                </Button>
              ) : undefined
            }
          />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[860px] text-left">
                <thead className="table-head">
                  <tr>
                    <th className="px-5 py-3">Vendor</th>
                    <th className="px-5 py-3">Code</th>
                    <th className="px-5 py-3">Country</th>
                    <th className="px-5 py-3">Bank</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3">Risk score</th>
                    <th className="px-5 py-3">Added</th>
                    <th className="px-5 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {data?.items.map((vendor) => (
                    <tr key={vendor.id} className="border-b border-slate-100 last:border-0 hover:bg-slate-50/70">
                      <td className="max-w-[240px] px-5 py-3.5">
                        <Link to={`/vendors/${vendor.id}`} className="truncate text-xs font-semibold text-navy-900 hover:text-brand-700">
                          {vendor.name}
                        </Link>
                        <p className="mt-0.5 truncate text-[10px] text-slate-400">{vendor.contact_email || vendor.tax_id || "No contact"}</p>
                      </td>
                      <td className="whitespace-nowrap px-5 py-3.5 font-mono text-[11px] text-slate-600">{vendor.code}</td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-600">{vendor.country || "—"}</td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-600">
                        {vendor.bank_name ? (
                          <>
                            <p className="text-[11px]">{vendor.bank_name}</p>
                            <p className="font-mono text-[10px] text-slate-400">{vendor.bank_account || "—"}</p>
                          </>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="whitespace-nowrap px-5 py-3.5">
                        <StatusBadge value={vendor.status} />
                      </td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs font-semibold text-slate-700">
                        {vendor.risk_score ? formatMoney(vendor.risk_score, "USD").replace("$", "") : "—"}
                      </td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-500">{formatDate(vendor.created_at)}</td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-right">
                        <Link
                          to={`/vendors/${vendor.id}`}
                          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-semibold text-brand-600 hover:bg-brand-50"
                        >
                          View <Icon name="chevronRight" size={12} />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination total={data?.total ?? 0} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </div>

      <CreateVendorModal open={createOpen} onClose={() => setCreateOpen(false)} />
    </>
  );
}
