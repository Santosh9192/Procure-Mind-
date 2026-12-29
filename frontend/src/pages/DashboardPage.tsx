import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { dashboardApi } from "../lib/endpoints";
import { formatDate, formatMoney, getErrorMessage, titleCase } from "../lib/utils";
import { useAuthStore } from "../store/auth";
import { Icon } from "../components/icons";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  PageHeader,
  Panel,
  Skeleton,
  StatCard,
  StatusBadge,
} from "../components/ui";

const riskColors = ["#1d67f0", "#f59e0b", "#f43f5e", "#8b5cf6", "#0ea5a4", "#64748b"];

function monthLabel(value: string): string {
  const [year, month] = value.split("-");
  const date = new Date(Number(year), Number(month) - 1, 1);
  return new Intl.DateTimeFormat("en-US", { month: "short" }).format(date);
}

export function DashboardPage() {
  const user = useAuthStore((state) => state.user);
  const organization = useAuthStore((state) => state.organization);
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["dashboard", "summary"],
    queryFn: dashboardApi.summary,
    staleTime: 30_000,
  });

  const greeting = new Date().getHours() < 12 ? "Good morning" : new Date().getHours() < 18 ? "Good afternoon" : "Good evening";

  if (isError) {
    return (
      <>
        <PageHeader title="Dashboard" description="Procurement performance and risk at a glance." />
        <ErrorState message={getErrorMessage(error)} onRetry={() => refetch()} />
      </>
    );
  }

  return (
    <>
      <PageHeader
        eyebrow={organization?.name ?? "Workspace"}
        title={`${greeting}, ${user?.full_name.split(" ")[0] ?? "there"}`}
        description="A live view of spend, invoice quality, vendor exposure and investigations."
        actions={
          <>
            <Link to="/invoices">
              <Button variant="secondary" icon="upload">
                Upload invoice
              </Button>
            </Link>
            <Link to="/assistant">
              <Button icon="sparkles">Ask the assistant</Button>
            </Link>
          </>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Invoices processed"
          value={data?.invoice_count ?? 0}
          hint={`${data?.invoices_last_30_days ?? 0} in the last 30 days`}
          icon="invoice"
          tone="brand"
          loading={isLoading}
        />
        <StatCard
          label="Total procurement spend"
          value={formatMoney(data?.total_spend, "USD", true)}
          hint={`${formatMoney(data?.spend_last_30_days, "USD", true)} in the last 30 days`}
          icon="chart"
          tone="navy"
          loading={isLoading}
        />
        <StatCard
          label="Open risk alerts"
          value={data?.open_alert_count ?? 0}
          hint={
            (data?.open_alert_count ?? 0) > 0
              ? "Requires triage or investigation"
              : "No open alerts in this workspace"
          }
          icon="alert"
          tone={(data?.open_alert_count ?? 0) > 0 ? "rose" : "emerald"}
          loading={isLoading}
        />
        <StatCard
          label="Active vendors"
          value={`${data?.active_vendor_count ?? 0} / ${data?.vendor_count ?? 0}`}
          hint={`${data?.pending_review_count ?? 0} investigation(s) awaiting approval`}
          icon="building"
          tone="emerald"
          loading={isLoading}
        />
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Panel
          className="xl:col-span-2"
          title="Procurement spend trend"
          description="Invoice value in the last six months."
          actions={
            <Link
              to="/invoices"
              className="flex items-center gap-1 text-xs font-semibold text-brand-600 hover:text-brand-700"
            >
              View invoices <Icon name="arrowRight" size={13} />
            </Link>
          }
        >
          <div className="h-72 px-2 pb-3 pt-5">
            {isLoading ? (
              <Skeleton className="mx-4 h-64" />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data?.spending_trend ?? []} margin={{ top: 8, right: 20, left: 4, bottom: 0 }}>
                  <defs>
                    <linearGradient id="spendFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#1d67f0" stopOpacity={0.24} />
                      <stop offset="100%" stopColor="#1d67f0" stopOpacity={0.01} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
                  <XAxis
                    dataKey="month"
                    tickFormatter={monthLabel}
                    tick={{ fontSize: 11, fill: "#64748b" }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <YAxis
                    tickFormatter={(value: number) => formatMoney(value, "USD", true)}
                    tick={{ fontSize: 11, fill: "#64748b" }}
                    axisLine={false}
                    tickLine={false}
                    width={66}
                  />
                  <Tooltip
                    formatter={(value) => [formatMoney(Number(value)), "Spend"]}
                    labelFormatter={(label) => `${monthLabel(String(label))} ${String(label).slice(0, 4)}`}
                    contentStyle={{ borderRadius: 10, borderColor: "#e2e8f0", fontSize: 12 }}
                  />
                  <Area
                    type="monotone"
                    dataKey="amount"
                    stroke="#1d67f0"
                    strokeWidth={2.2}
                    fill="url(#spendFill)"
                    dot={{ r: 2.5, fill: "#1d67f0" }}
                    activeDot={{ r: 4 }}
                  />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </Panel>

        <Panel
          title="Risk category distribution"
          description="All alerts by procurement risk category."
          bodyClassName="px-4 pb-4 pt-3"
        >
          {isLoading ? (
            <Skeleton className="h-64" />
          ) : (data?.risk_category_distribution.length ?? 0) === 0 ? (
            <EmptyState
              icon="shield"
              title="No risk alerts yet"
              description="Upload an invoice. Deterministic rules will raise alerts here."
              className="py-10"
            />
          ) : (
            <>
              <div className="h-48">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={data?.risk_category_distribution ?? []}
                      dataKey="count"
                      nameKey="key"
                      innerRadius={52}
                      outerRadius={76}
                      paddingAngle={3}
                      stroke="none"
                    >
                      {(data?.risk_category_distribution ?? []).map((entry, index) => (
                        <Cell key={entry.key} fill={riskColors[index % riskColors.length]} />
                      ))}
                    </Pie>
                    <Tooltip
                      formatter={(value, name) => [`${value} alert(s)`, titleCase(String(name))]}
                      contentStyle={{ borderRadius: 10, borderColor: "#e2e8f0", fontSize: 12 }}
                    />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="space-y-2">
                {(data?.risk_category_distribution ?? []).map((entry, index) => (
                  <div key={entry.key} className="flex items-center justify-between gap-2 text-xs">
                    <span className="flex min-w-0 items-center gap-2 text-slate-600">
                      <span
                        className="h-2 w-2 shrink-0 rounded-full"
                        style={{ backgroundColor: riskColors[index % riskColors.length] }}
                      />
                      <span className="truncate">{titleCase(entry.key)}</span>
                    </span>
                    <span className="font-semibold text-slate-800">{entry.count}</span>
                  </div>
                ))}
              </div>
            </>
          )}
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Panel
          title="PO discrepancy trend"
          description="Invoices with a mismatched or missing purchase order."
          bodyClassName="h-64 px-1 pb-3 pt-4"
        >
          {isLoading ? (
            <Skeleton className="mx-4 h-52" />
          ) : (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.po_discrepancy_trend ?? []} margin={{ top: 4, right: 12, left: -20, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
                <XAxis
                  dataKey="month"
                  tickFormatter={monthLabel}
                  tick={{ fontSize: 11, fill: "#64748b" }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  allowDecimals={false}
                  tick={{ fontSize: 11, fill: "#64748b" }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  formatter={(value) => [`${value} invoice(s)`, "Discrepancies"]}
                  labelFormatter={(label) => `${monthLabel(String(label))} ${String(label).slice(0, 4)}`}
                  contentStyle={{ borderRadius: 10, borderColor: "#e2e8f0", fontSize: 12 }}
                />
                <Bar dataKey="count" fill="#93b3dc" radius={[4, 4, 0, 0]} maxBarSize={30} />
              </BarChart>
            </ResponsiveContainer>
          )}
        </Panel>

        <Panel
          title="Top vendors by spend"
          description="Highest invoice value in this organization."
          actions={
            <Link to="/vendors" className="text-xs font-semibold text-brand-600 hover:text-brand-700">
              All vendors
            </Link>
          }
        >
          {isLoading ? (
            <div className="space-y-4 p-5">
              {[0, 1, 2, 3].map((index) => (
                <Skeleton key={index} className="h-8" />
              ))}
            </div>
          ) : (data?.top_vendors.length ?? 0) === 0 ? (
            <EmptyState
              icon="building"
              title="No vendor spend yet"
              description="Vendors appear after an invoice is processed."
              className="py-10"
            />
          ) : (
            <div className="divide-y divide-slate-100">
              {(data?.top_vendors ?? []).map((vendor) => {
                const max = Math.max(...(data?.top_vendors ?? []).map((item) => Number(item.total_amount)), 1);
                const width = Math.max(6, (Number(vendor.total_amount) / max) * 100);
                return (
                  <Link
                    key={vendor.vendor_id}
                    to={`/vendors/${vendor.vendor_id}`}
                    className="block px-5 py-3 transition-colors hover:bg-slate-50/80"
                  >
                    <div className="flex items-center justify-between gap-3">
                      <span className="truncate text-xs font-semibold text-slate-800">{vendor.name}</span>
                      <span className="shrink-0 text-xs font-bold text-navy-900">
                        {formatMoney(vendor.total_amount, "USD", true)}
                      </span>
                    </div>
                    <div className="mt-2 flex items-center gap-2">
                      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-100">
                        <div className="h-full rounded-full bg-brand-500" style={{ width: `${width}%` }} />
                      </div>
                      <span className="text-[10px] text-slate-400">{vendor.invoice_count} inv.</span>
                    </div>
                  </Link>
                );
              })}
            </div>
          )}
        </Panel>

        <Panel
          title="Recent investigations"
          description="Latest agentic reviews and their status."
          actions={
            <Link to="/investigations" className="text-xs font-semibold text-brand-600 hover:text-brand-700">
              Workspace
            </Link>
          }
        >
          {isLoading ? (
            <div className="space-y-4 p-5">
              {[0, 1, 2].map((index) => (
                <Skeleton key={index} className="h-10" />
              ))}
            </div>
          ) : (data?.recent_investigations.length ?? 0) === 0 ? (
            <EmptyState
              icon="search"
              title="No investigations yet"
              description="Start one from a risk alert to collect evidence and recommend next steps."
              action={
                <Link to="/risk-alerts">
                  <Button variant="secondary" size="sm" icon="alert">
                    Open risk alerts
                  </Button>
                </Link>
              }
              className="py-8"
            />
          ) : (
            <div className="divide-y divide-slate-100">
              {(data?.recent_investigations ?? []).map((investigation) => (
                <Link
                  key={investigation.id}
                  to={`/investigations?id=${investigation.id}`}
                  className="block px-5 py-3.5 transition-colors hover:bg-slate-50/80"
                >
                  <div className="flex items-start justify-between gap-2">
                    <p className="line-clamp-1 text-xs font-semibold text-slate-800">
                      {investigation.title}
                    </p>
                    <StatusBadge value={investigation.status} dot={false} />
                  </div>
                  <div className="mt-1.5 flex items-center justify-between gap-2">
                    <span className="text-[10px] text-slate-400">
                      {formatDate(investigation.created_at)}
                    </span>
                    {investigation.risk_level ? (
                      <StatusBadge value={investigation.risk_level} label={`${titleCase(investigation.risk_level)} risk`} dot={false} />
                    ) : null}
                  </div>
                </Link>
              ))}
            </div>
          )}
        </Panel>
      </div>

      <Card className="mt-4 overflow-hidden">
        <div className="flex flex-col gap-4 bg-gradient-to-r from-navy-900 to-navy-800 px-5 py-5 text-white sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-sm font-semibold">Need the policy behind a decision?</p>
            <p className="mt-1 max-w-xl text-xs leading-relaxed text-slate-300">
              The AI assistant answers only from your indexed procurement documents and shows the
              page it used.
            </p>
          </div>
          <Link to="/assistant">
            <Button variant="secondary" icon="sparkles">
              Ask a policy question
            </Button>
          </Link>
        </div>
      </Card>
    </>
  );
}
