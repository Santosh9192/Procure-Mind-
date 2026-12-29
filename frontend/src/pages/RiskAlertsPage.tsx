import { useDeferredValue, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { alertApi, investigationApi } from "../lib/endpoints";
import type { RiskAlert } from "../lib/types";
import { formatDateTime, getErrorMessage, titleCase } from "../lib/utils";
import { canManage } from "../lib/permissions";
import { useAuthStore } from "../store/auth";
import { toast } from "../store/ui";
import { Icon } from "../components/icons";
import {
  Button,
  Drawer,
  EmptyState,
  ErrorState,
  PageHeader,
  Pagination,
  SearchInput,
  Select,
  StatusBadge,
  TableSkeleton,
} from "../components/ui";

const LIMIT = 20;

const transitions: Record<string, Array<{ status: string; label: string; variant: "secondary" | "danger" | "primary" }>> = {
  open: [
    { status: "acknowledged", label: "Acknowledge", variant: "secondary" },
    { status: "investigating", label: "Start investigating", variant: "primary" },
    { status: "resolved", label: "Resolve", variant: "secondary" },
    { status: "dismissed", label: "Dismiss", variant: "danger" },
  ],
  acknowledged: [
    { status: "investigating", label: "Start investigating", variant: "primary" },
    { status: "resolved", label: "Resolve", variant: "secondary" },
    { status: "dismissed", label: "Dismiss", variant: "danger" },
  ],
  investigating: [
    { status: "resolved", label: "Resolve", variant: "secondary" },
    { status: "dismissed", label: "Dismiss", variant: "danger" },
  ],
  resolved: [],
  dismissed: [],
};

function AlertDrawer({ alert, onClose }: { alert: RiskAlert | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const user = useAuthStore((state) => state.user);
  const [note, setNote] = useState("");

  const updateStatus = useMutation({
    mutationFn: (status: string) => alertApi.update(alert?.id ?? "", { status, note: note || undefined }),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ["alerts"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      toast("Alert updated", "success", `Status changed to ${titleCase(updated.status)}.`);
      setNote("");
      onClose();
    },
    onError: (error) => toast("Could not update alert", "error", getErrorMessage(error)),
  });

  const investigate = useMutation({
    mutationFn: () => investigationApi.create(alert?.id ?? ""),
    onSuccess: (investigation) => {
      toast("Investigation created", "success", "Run the agents in the investigation workspace.");
      onClose();
      navigate(`/investigations?id=${investigation.id}`);
    },
    onError: (error) => toast("Could not create investigation", "error", getErrorMessage(error)),
  });

  const evidence = (alert?.evidence ?? []) as Array<Record<string, unknown>>;

  return (
    <Drawer
      open={Boolean(alert)}
      onClose={onClose}
      title={alert?.title ?? "Risk alert"}
      description={alert ? `${alert.rule_id} · ${titleCase(alert.category)}` : undefined}
    >
      {alert ? (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge value={alert.severity} />
            <StatusBadge value={alert.status} />
            {alert.score ? <span className="text-[11px] font-semibold text-slate-500">Score {alert.score}</span> : null}
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-4">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">What happened</p>
            <p className="mt-1.5 text-xs leading-relaxed text-slate-700">{alert.explanation || "No explanation stored."}</p>
            <dl className="mt-3 grid gap-3 sm:grid-cols-3">
              <div>
                <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Observed</dt>
                <dd className="mt-0.5 text-[11px] font-medium text-slate-700">{alert.observed_value || "—"}</dd>
              </div>
              <div>
                <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Expected</dt>
                <dd className="mt-0.5 text-[11px] font-medium text-slate-700">{alert.expected_value || "—"}</dd>
              </div>
              <div>
                <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Difference</dt>
                <dd className="mt-0.5 text-[11px] font-medium text-slate-700">{alert.difference || "—"}</dd>
              </div>
            </dl>
          </div>

          <div>
            <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Evidence references</p>
            {evidence.length === 0 ? (
              <p className="text-xs text-slate-400">No evidence references are stored on this alert.</p>
            ) : (
              <div className="space-y-2">
                {evidence.map((item, index) => (
                  <div key={index} className="rounded-lg border border-slate-200 px-3 py-2.5 text-[11px]">
                    <p className="font-semibold text-slate-700">
                      {String(item.label ?? item.type ?? "Evidence")}
                    </p>
                    <p className="mt-0.5 break-all font-mono text-[10px] text-slate-500">
                      {String(item.type ?? "record")} · {String(item.id ?? "—")}
                      {item.field ? ` · ${String(item.field)}` : ""}
                      {item.value ? ` · ${String(item.value)}` : ""}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="space-y-2 text-xs text-slate-500">
            <p>Created {formatDateTime(alert.created_at)}</p>
            {alert.invoice_id ? (
              <Link to={`/invoices/${alert.invoice_id}`} className="inline-flex items-center gap-1 font-semibold text-brand-600 hover:text-brand-700">
                Open source invoice <Icon name="arrowRight" size={13} />
              </Link>
            ) : null}
          </div>

          {canManage(user?.role) ? (
            <div className="rounded-lg border border-slate-200 p-4">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Human decision</p>
              <textarea
                value={note}
                onChange={(event) => setNote(event.target.value)}
                placeholder="Add a note for the audit log (optional)"
                className="input-base mt-2 min-h-[70px]"
                aria-label="Decision note"
              />
              <div className="mt-3 flex flex-wrap gap-2">
                {alert.invoice_id ? (
                  <Button size="sm" icon="search" loading={investigate.isPending} onClick={() => investigate.mutate()}>
                    Investigate
                  </Button>
                ) : null}
                {(transitions[alert.status] ?? []).map((transition) => (
                  <Button
                    key={transition.status}
                    size="sm"
                    variant={transition.variant}
                    loading={updateStatus.isPending && updateStatus.variables === transition.status}
                    onClick={() => updateStatus.mutate(transition.status)}
                  >
                    {transition.label}
                  </Button>
                ))}
              </div>
            </div>
          ) : (
            <p className="rounded-lg bg-slate-50 px-3 py-2 text-[11px] text-slate-500">
              Your auditor role can review alerts but cannot change their status.
            </p>
          )}
        </div>
      ) : null}
    </Drawer>
  );
}

export function RiskAlertsPage() {
  const [searchParams] = useSearchParams();
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search.trim());
  const [status, setStatus] = useState(searchParams.get("status") ?? "");
  const [severity, setSeverity] = useState("");
  const [category, setCategory] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<RiskAlert | null>(null);

  useEffect(() => {
    setStatus(searchParams.get("status") ?? "");
  }, [searchParams]);

  useEffect(() => setOffset(0), [deferredSearch, status, severity, category]);

  const alertsQuery = useQuery({
    queryKey: ["alerts", { deferredSearch, status, severity, category, offset }],
    queryFn: () =>
      alertApi.list({
        search: deferredSearch || undefined,
        status: status || undefined,
        severity: severity || undefined,
        category: category || undefined,
        limit: LIMIT,
        offset,
      }),
  });

  const rulesQuery = useQuery({ queryKey: ["risk-rules"], queryFn: alertApi.rules });

  return (
    <>
      <PageHeader
        eyebrow="Risk"
        title="Risk alerts"
        description="Deterministic signals from invoice integrity, vendor and purchase order rules."
        actions={
          <Link to="/investigations">
            <Button variant="secondary" icon="search">
              Investigation workspace
            </Button>
          </Link>
        }
      />

      <div className="card mb-4 flex flex-wrap items-center gap-2 p-3">
        <SearchInput value={search} onChange={setSearch} placeholder="Search alert title, rule or description…" className="w-full sm:w-80" />
        <Select value={status} onChange={(event) => setStatus(event.target.value)} aria-label="Filter by alert status" className="w-full sm:w-40">
          <option value="">All statuses</option>
          {["open", "acknowledged", "investigating", "resolved", "dismissed"].map((value) => (
            <option key={value} value={value}>{titleCase(value)}</option>
          ))}
        </Select>
        <Select value={severity} onChange={(event) => setSeverity(event.target.value)} aria-label="Filter by severity" className="w-full sm:w-36">
          <option value="">All severities</option>
          {["critical", "high", "medium", "low"].map((value) => (
            <option key={value} value={value}>{titleCase(value)}</option>
          ))}
        </Select>
        <Select value={category} onChange={(event) => setCategory(event.target.value)} aria-label="Filter by category" className="w-full sm:w-48">
          <option value="">All categories</option>
          {["invoice_integrity", "purchase_order", "vendor", "duplicate", "payment", "procurement"].map((value) => (
            <option key={value} value={value}>{titleCase(value)}</option>
          ))}
        </Select>
      </div>

      <div className="card overflow-hidden">
        {alertsQuery.isLoading ? (
          <TableSkeleton rows={8} columns={6} />
        ) : alertsQuery.isError ? (
          <ErrorState message={getErrorMessage(alertsQuery.error)} onRetry={() => alertsQuery.refetch()} compact />
        ) : (alertsQuery.data?.items.length ?? 0) === 0 ? (
          <EmptyState
            icon="shield"
            title={deferredSearch || status || severity || category ? "No alerts match these filters" : "No risk alerts"}
            description={
              deferredSearch || status || severity || category
                ? "Clear one or more filters and try again."
                : "Alerts appear when an invoice breaks a risk rule."
            }
            action={
              <Link to="/invoices">
                <Button variant="secondary" icon="invoice">Review invoices</Button>
              </Link>
            }
          />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[940px] text-left">
                <thead className="table-head">
                  <tr>
                    <th className="px-5 py-3">Alert</th>
                    <th className="px-5 py-3">Rule</th>
                    <th className="px-5 py-3">Category</th>
                    <th className="px-5 py-3">Severity</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3">Created</th>
                    <th className="px-5 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {alertsQuery.data?.items.map((alert) => (
                    <tr key={alert.id} className="border-b border-slate-100 last:border-0 hover:bg-slate-50/70">
                      <td className="max-w-[300px] px-5 py-3.5">
                        <button type="button" onClick={() => setSelected(alert)} className="text-left text-xs font-semibold text-navy-900 hover:text-brand-700">
                          {alert.title}
                        </button>
                        <p className="mt-0.5 line-clamp-1 text-[10px] text-slate-400">{alert.explanation || "No explanation"}</p>
                      </td>
                      <td className="whitespace-nowrap px-5 py-3.5">
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[9px] text-slate-500">{alert.rule_id}</span>
                      </td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-600">{titleCase(alert.category)}</td>
                      <td className="whitespace-nowrap px-5 py-3.5"><StatusBadge value={alert.severity} /></td>
                      <td className="whitespace-nowrap px-5 py-3.5"><StatusBadge value={alert.status} /></td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-500">{formatDateTime(alert.created_at)}</td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-right">
                        <button type="button" onClick={() => setSelected(alert)} className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-semibold text-brand-600 hover:bg-brand-50">
                          Review <Icon name="chevronRight" size={12} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination total={alertsQuery.data?.total ?? 0} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </div>

      <div className="card mt-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-5 py-4">
          <div>
            <h3 className="text-sm font-semibold text-navy-900">Detection rules</h3>
            <p className="mt-0.5 text-xs text-slate-500">Deterministic controls applied to each invoice.</p>
          </div>
          {rulesQuery.data ? (
            <span className="text-[11px] font-semibold text-slate-500">
              {rulesQuery.data.items.filter((rule) => rule.enabled).length} of {rulesQuery.data.items.length} enabled
            </span>
          ) : null}
        </div>
        {rulesQuery.isLoading ? (
          <div className="space-y-3 p-5">
            <SkeletonRows />
          </div>
        ) : rulesQuery.isError ? (
          <ErrorState message={getErrorMessage(rulesQuery.error)} onRetry={() => rulesQuery.refetch()} compact />
        ) : (
          <div className="grid gap-x-6 gap-y-3 p-5 sm:grid-cols-2 xl:grid-cols-3">
            {rulesQuery.data?.items.map((rule) => (
              <div key={rule.rule_id} className="flex items-start gap-2.5 rounded-lg border border-slate-100 px-3 py-2.5">
                <span className={`mt-1 h-2 w-2 shrink-0 rounded-full ${rule.enabled ? "bg-emerald-500" : "bg-slate-300"}`} />
                <div className="min-w-0">
                  <p className="truncate text-[11px] font-semibold text-slate-700">{rule.title}</p>
                  <p className="mt-0.5 text-[10px] text-slate-400">
                    {rule.rule_id} · {titleCase(rule.severity)} severity
                  </p>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <AlertDrawer alert={selected} onClose={() => setSelected(null)} />
    </>
  );
}

function SkeletonRows() {
  return (
    <>
      {[0, 1, 2].map((index) => (
        <div key={index} className="h-9 animate-pulse rounded-lg bg-slate-100" />
      ))}
    </>
  );
}
