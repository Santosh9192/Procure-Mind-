import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { vendorApi } from "../lib/endpoints";
import { formatDate, formatDateTime, formatMoney, formatPercent, getErrorMessage, titleCase } from "../lib/utils";
import { canManage } from "../lib/permissions";
import { useAuthStore } from "../store/auth";
import { toast } from "../store/ui";
import { Icon } from "../components/icons";
import {
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  Field,
  Input,
  KeyValue,
  Modal,
  PageHeader,
  Select,
  Skeleton,
  StatusBadge,
} from "../components/ui";

export function VendorDetailPage() {
  const { id = "" } = useParams();
  const queryClient = useQueryClient();
  const user = useAuthStore((state) => state.user);
  const [editOpen, setEditOpen] = useState(false);
  const [form, setForm] = useState({ name: "", status: "active", contact_email: "", phone: "", bank_name: "", bank_account: "" });

  const vendorQuery = useQuery({
    queryKey: ["vendor", id],
    queryFn: () => vendorApi.get(id),
    enabled: Boolean(id),
  });
  const changesQuery = useQuery({
    queryKey: ["vendor-changes", id],
    queryFn: () => vendorApi.changes(id),
    enabled: Boolean(id),
  });
  const riskQuery = useQuery({
    queryKey: ["vendor-risk", id],
    queryFn: () => vendorApi.risk(id),
    enabled: Boolean(id),
    retry: false,
  });

  const update = useMutation({
    mutationFn: () =>
      vendorApi.update(id, {
        name: form.name,
        status: form.status,
        ...(form.contact_email ? { contact_email: form.contact_email } : {}),
        ...(form.phone ? { phone: form.phone } : {}),
        ...(form.bank_name ? { bank_name: form.bank_name } : {}),
        ...(form.bank_account ? { bank_account: form.bank_account } : {}),
      }),
    onSuccess: (vendor) => {
      queryClient.invalidateQueries({ queryKey: ["vendor", id] });
      queryClient.invalidateQueries({ queryKey: ["vendor-changes", id] });
      queryClient.invalidateQueries({ queryKey: ["vendors"] });
      toast("Vendor updated", "success", `${vendor.name} was saved. Profile changes are recorded.`);
      setEditOpen(false);
    },
    onError: (error) => toast("Could not update vendor", "error", getErrorMessage(error)),
  });

  if (vendorQuery.isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-56" />
        <div className="grid gap-4 xl:grid-cols-3">
          <Skeleton className="h-96 xl:col-span-2" />
          <Skeleton className="h-96" />
        </div>
      </div>
    );
  }
  if (vendorQuery.isError || !vendorQuery.data) {
    return (
      <>
        <PageHeader title="Vendor" description="Vendor details" />
        <ErrorState message={getErrorMessage(vendorQuery.error)} onRetry={() => vendorQuery.refetch()} />
      </>
    );
  }

  const vendor = vendorQuery.data;
  const risk = riskQuery.data;
  const openEdit = () => {
    setForm({
      name: vendor.name,
      status: vendor.status,
      contact_email: vendor.contact_email ?? "",
      phone: vendor.phone ?? "",
      bank_name: vendor.bank_name ?? "",
      bank_account: "",
    });
    setEditOpen(true);
  };

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-2 text-xs text-slate-500">
        <Link to="/vendors" className="inline-flex items-center gap-1 font-semibold text-slate-500 hover:text-brand-700">
          <Icon name="arrowLeft" size={13} /> Vendors
        </Link>
        <Icon name="chevronRight" size={12} className="text-slate-300" />
        <span className="font-medium text-slate-700">{vendor.name}</span>
      </div>

      <PageHeader
        eyebrow={`Vendor ${vendor.code}`}
        title={vendor.name}
        description={`${vendor.country || "Country not set"} · Added ${formatDate(vendor.created_at)}`}
        actions={
          canManage(user?.role) ? (
            <Button variant="secondary" icon="settings" onClick={openEdit}>
              Edit vendor
            </Button>
          ) : null
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <StatusBadge value={vendor.status} />
        {risk ? (
          <StatusBadge value={risk.risk_level} label={`${titleCase(risk.risk_level)} ML risk`} />
        ) : null}
        {vendor.bank_account ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[10px] text-slate-600">
            <Icon name="bank" size={11} /> {vendor.bank_account}
          </span>
        ) : null}
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card className="p-5">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Invoice value</p>
          <p className="mt-1.5 text-xl font-bold text-navy-900">
            {risk ? formatMoney(risk.total_amount) : "—"}
          </p>
          <p className="mt-1 text-[11px] text-slate-400">From ML vendor analysis</p>
        </Card>
        <Card className="p-5">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Invoices scored</p>
          <p className="mt-1.5 text-xl font-bold text-navy-900">{risk?.invoice_count ?? "—"}</p>
          <p className="mt-1 text-[11px] text-slate-400">Recent invoice sample</p>
        </Card>
        <Card className="p-5">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Flagged invoices</p>
          <p className="mt-1.5 text-xl font-bold text-navy-900">{risk?.flagged_invoice_count ?? "—"}</p>
          <p className="mt-1 text-[11px] text-slate-400">Fraud or anomaly signal</p>
        </Card>
        <Card className="p-5">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Open alerts</p>
          <p className="mt-1.5 text-xl font-bold text-navy-900">{risk?.open_alert_count ?? "—"}</p>
          <p className="mt-1 text-[11px] text-slate-400">Profile or duplicate risk</p>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <Card>
            <CardHeader
              title="Vendor profile"
              description="Master data used for invoice identity checks."
            />
            <dl className="grid gap-x-6 gap-y-4 p-5 sm:grid-cols-2 lg:grid-cols-3">
              <KeyValue label="Legal name">{vendor.name}</KeyValue>
              <KeyValue label="Vendor code">{vendor.code}</KeyValue>
              <KeyValue label="Tax ID">{vendor.tax_id || "—"}</KeyValue>
              <KeyValue label="Email">{vendor.contact_email || "—"}</KeyValue>
              <KeyValue label="Phone">{vendor.phone || "—"}</KeyValue>
              <KeyValue label="Country">{vendor.country || "—"}</KeyValue>
              <KeyValue label="Bank name">{vendor.bank_name || "—"}</KeyValue>
              <KeyValue label="Bank account">
                <span className="font-mono text-xs">{vendor.bank_account || "Not recorded"}</span>
              </KeyValue>
              <KeyValue label="Address">{vendor.address || "—"}</KeyValue>
              <KeyValue label="Risk score">{vendor.risk_score || "—"}</KeyValue>
              <KeyValue label="Last updated">{formatDateTime(vendor.updated_at)}</KeyValue>
            </dl>
          </Card>

          <Card>
            <CardHeader
              title="ML risk analysis"
              description="Aggregated model signals. Statistical, not a final verdict."
            />
            {riskQuery.isLoading ? (
              <div className="space-y-3 p-5">
                <Skeleton className="h-16" />
                <Skeleton className="h-28" />
              </div>
            ) : riskQuery.isError || !risk ? (
              <div className="p-5">
                <div className="flex items-start gap-2.5 rounded-lg border border-amber-100 bg-amber-50/70 px-3.5 py-3">
                  <Icon name="info" size={16} className="mt-0.5 shrink-0 text-amber-600" />
                  <div>
                    <p className="text-xs font-semibold text-amber-900">Vendor risk analysis unavailable</p>
                    <p className="mt-0.5 text-[11px] leading-relaxed text-amber-800">
                      {getErrorMessage(riskQuery.error)}
                    </p>
                  </div>
                </div>
              </div>
            ) : (
              <div className="p-5">
                {risk.insufficient_data ? (
                  <p className="mb-4 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-[11px] text-slate-600">
                    There is not enough invoice history for a reliable aggregate. The values below are
                    descriptive only.
                  </p>
                ) : null}
                <div className="grid gap-3 sm:grid-cols-3">
                  <div className="rounded-lg bg-slate-50 p-3">
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Mean fraud probability</p>
                    <p className="mt-1 text-lg font-bold text-navy-900">
                      {formatPercent(risk.mean_fraud_probability)}
                    </p>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-3">
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Max fraud probability</p>
                    <p className="mt-1 text-lg font-bold text-navy-900">
                      {formatPercent(risk.max_fraud_probability)}
                    </p>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-3">
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Duplicate alerts</p>
                    <p className="mt-1 text-lg font-bold text-navy-900">{risk.duplicate_alert_count}</p>
                  </div>
                </div>
                {risk.top_drivers.length > 0 ? (
                  <div className="mt-5">
                    <p className="mb-2 text-[10px] font-semibold uppercase tracking-wide text-slate-500">Top drivers</p>
                    <div className="space-y-2.5">
                      {risk.top_drivers.slice(0, 5).map((driver) => {
                        const max = Math.max(...risk.top_drivers.map((item) => Math.abs(item.importance)), 0.001);
                        return (
                          <div key={driver.feature}>
                            <div className="flex items-center justify-between gap-2 text-[11px]">
                              <span className="truncate text-slate-600">{titleCase(driver.feature)}</span>
                              <span className="font-semibold text-slate-800">{driver.importance.toFixed(3)}</span>
                            </div>
                            <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-100">
                              <div
                                className="h-full rounded-full bg-brand-400"
                                style={{ width: `${Math.max(4, (Math.abs(driver.importance) / max) * 100)}%` }}
                              />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ) : null}
                <p className="mt-4 text-[10px] leading-relaxed text-slate-400">{risk.disclaimer}</p>
              </div>
            )}
          </Card>

          <Card className="overflow-hidden">
            <CardHeader
              title="Recent invoices"
              description="Latest invoices scored for this vendor."
              actions={
                <Link to="/invoices" className="text-xs font-semibold text-brand-600 hover:text-brand-700">
                  All invoices
                </Link>
              }
            />
            {!risk || risk.recent_invoices.length === 0 ? (
              <EmptyState
                icon="invoice"
                title="No scored invoices"
                description="Invoices will appear here after the ML model scores them."
                className="py-8"
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-left text-xs">
                  <thead className="table-head">
                    <tr>
                      <th className="px-5 py-2.5">Invoice</th>
                      <th className="px-5 py-2.5">Date</th>
                      <th className="px-5 py-2.5 text-right">Total</th>
                      <th className="px-5 py-2.5 text-right">Fraud</th>
                      <th className="px-5 py-2.5 text-right">Anomaly</th>
                      <th className="px-5 py-2.5">Risk</th>
                    </tr>
                  </thead>
                  <tbody>
                    {risk.recent_invoices.map((invoice) => (
                      <tr key={invoice.invoice_id} className="border-b border-slate-100 last:border-0 hover:bg-slate-50/60">
                        <td className="px-5 py-3">
                          <Link to={`/invoices/${invoice.invoice_id}`} className="font-semibold text-navy-900 hover:text-brand-700">
                            {invoice.invoice_number}
                          </Link>
                        </td>
                        <td className="px-5 py-3 text-slate-500">{formatDate(invoice.invoice_date)}</td>
                        <td className="px-5 py-3 text-right font-semibold text-slate-800">{formatMoney(invoice.total_amount)}</td>
                        <td className="px-5 py-3 text-right text-slate-600">{formatPercent(invoice.fraud_probability)}</td>
                        <td className="px-5 py-3 text-right text-slate-600">{invoice.anomaly_score.toFixed(3)}</td>
                        <td className="px-5 py-3"><StatusBadge value={invoice.risk_level} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Profile change history" description="Tracked changes to sensitive vendor fields." />
            {changesQuery.isLoading ? (
              <div className="space-y-3 p-5">
                <Skeleton className="h-12" />
                <Skeleton className="h-12" />
              </div>
            ) : changesQuery.isError ? (
              <ErrorState message={getErrorMessage(changesQuery.error)} onRetry={() => changesQuery.refetch()} compact />
            ) : (changesQuery.data?.items.length ?? 0) === 0 ? (
              <EmptyState
                icon="history"
                title="No profile changes"
                description="Changes to name, tax ID, bank details or status will appear here."
                className="py-9"
              />
            ) : (
              <ol className="divide-y divide-slate-100">
                {changesQuery.data?.items.map((change) => (
                  <li key={change.id} className="px-5 py-3.5">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-xs font-semibold text-slate-800">{titleCase(change.field_name)}</p>
                      {["bank_account", "bank_name", "tax_id"].includes(change.field_name) ? (
                        <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[9px] font-bold uppercase text-amber-700">
                          Sensitive
                        </span>
                      ) : null}
                    </div>
                    <p className="mt-1 break-words text-[11px] text-slate-500">
                      <span className="line-through">{change.old_value || "empty"}</span>{" "}
                      <Icon name="arrowRight" size={11} className="inline text-slate-400" />{" "}
                      <span className="font-medium text-slate-700">{change.new_value || "empty"}</span>
                    </p>
                    <p className="mt-1 text-[10px] text-slate-400">
                      {formatDateTime(change.created_at)} · source {change.source}
                    </p>
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>
      </div>

      <Modal
        open={editOpen}
        onClose={() => setEditOpen(false)}
        title="Edit vendor"
        description="Sensitive field changes are written to the profile change history."
        footer={
          <>
            <Button variant="secondary" onClick={() => setEditOpen(false)} disabled={update.isPending}>
              Cancel
            </Button>
            <Button loading={update.isPending} onClick={() => update.mutate()}>
              Save changes
            </Button>
          </>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Vendor name" required>
            <Input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} />
          </Field>
          <Field label="Status">
            <Select value={form.status} onChange={(event) => setForm({ ...form, status: event.target.value })}>
              <option value="active">Active</option>
              <option value="pending_review">Pending review</option>
              <option value="blocked">Blocked</option>
              <option value="inactive">Inactive</option>
            </Select>
          </Field>
          <Field label="Contact email">
            <Input type="email" value={form.contact_email} onChange={(event) => setForm({ ...form, contact_email: event.target.value })} />
          </Field>
          <Field label="Phone">
            <Input value={form.phone} onChange={(event) => setForm({ ...form, phone: event.target.value })} />
          </Field>
          <Field label="Bank name">
            <Input value={form.bank_name} onChange={(event) => setForm({ ...form, bank_name: event.target.value })} />
          </Field>
          <Field label="New bank account" hint="Leave blank to keep the current masked account.">
            <Input value={form.bank_account} onChange={(event) => setForm({ ...form, bank_account: event.target.value })} />
          </Field>
        </div>
      </Modal>
    </>
  );
}
