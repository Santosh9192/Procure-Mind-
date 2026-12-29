import { useDeferredValue, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { auditApi } from "../lib/endpoints";
import type { AuditLog } from "../lib/types";
import { formatDateTime, getErrorMessage, titleCase } from "../lib/utils";
import { Icon } from "../components/icons";
import {
  Drawer,
  EmptyState,
  ErrorState,
  PageHeader,
  Pagination,
  SearchInput,
  TableSkeleton,
} from "../components/ui";

const LIMIT = 25;

function actionTone(action: string): string {
  if (action.includes("failed") || action.includes("rejected")) return "text-rose-600";
  if (action.includes("approved") || action.includes("completed")) return "text-emerald-600";
  if (action.includes("created") || action.includes("uploaded")) return "text-brand-600";
  return "text-slate-500";
}

function LogDrawer({ log, onClose }: { log: AuditLog | null; onClose: () => void }) {
  return (
    <Drawer open={Boolean(log)} onClose={onClose} title={log?.action ?? "Audit event"} description={log ? formatDateTime(log.created_at) : undefined}>
      {log ? (
        <div className="space-y-5">
          <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Description</p>
            <p className="mt-1 text-xs leading-relaxed text-slate-700">{log.description || "No description"}</p>
          </div>
          <dl className="grid grid-cols-2 gap-4 text-xs">
            <div>
              <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Entity type</dt>
              <dd className="mt-0.5 font-medium text-slate-700">{log.entity_type || "—"}</dd>
            </div>
            <div>
              <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Entity ID</dt>
              <dd className="mt-0.5 break-all font-mono text-[10px] text-slate-600">{log.entity_id || "—"}</dd>
            </div>
            <div>
              <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Actor user ID</dt>
              <dd className="mt-0.5 break-all font-mono text-[10px] text-slate-600">{log.actor_user_id || "system / unauthenticated"}</dd>
            </div>
            <div>
              <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Request ID</dt>
              <dd className="mt-0.5 break-all font-mono text-[10px] text-slate-600">{log.request_id || "—"}</dd>
            </div>
            <div>
              <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">IP address</dt>
              <dd className="mt-0.5 font-mono text-[10px] text-slate-600">{log.ip_address || "—"}</dd>
            </div>
            <div>
              <dt className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">User agent</dt>
              <dd className="mt-0.5 line-clamp-2 text-[10px] text-slate-600">{log.user_agent || "—"}</dd>
            </div>
          </dl>
          <div>
            <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-wide text-slate-400">Metadata</p>
            <pre className="scrollbar-thin max-h-[420px] overflow-auto rounded-lg bg-navy-950 p-4 text-[11px] leading-relaxed text-slate-200">
              {JSON.stringify(log.metadata ?? {}, null, 2)}
            </pre>
          </div>
        </div>
      ) : null}
    </Drawer>
  );
}

export function AuditLogsPage() {
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search.trim());
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<AuditLog | null>(null);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["audit-logs", { deferredSearch, offset }],
    queryFn: () => auditApi.list({ action: deferredSearch || undefined, limit: LIMIT, offset }),
  });

  return (
    <>
      <PageHeader
        eyebrow="Governance"
        title="Audit logs"
        description="Immutable evidence of user actions, agent runs and human decisions."
      />

      <div className="card mb-4 flex flex-wrap items-center gap-2 p-3">
        <SearchInput
          value={search}
          onChange={(value) => {
            setSearch(value);
            setOffset(0);
          }}
          placeholder="Filter by action, for example investigation.…"
          className="w-full sm:w-96"
        />
        <span className="ml-auto flex items-center gap-1.5 text-[11px] text-slate-400">
          <Icon name="lock" size={12} /> Organization scoped
        </span>
      </div>

      <div className="card overflow-hidden">
        {isLoading ? (
          <TableSkeleton rows={9} columns={5} />
        ) : isError ? (
          <ErrorState message={getErrorMessage(error)} onRetry={() => refetch()} compact />
        ) : (data?.items.length ?? 0) === 0 ? (
          <EmptyState
            icon="history"
            title={deferredSearch ? "No audit events match this filter" : "No audit events yet"}
            description={
              deferredSearch
                ? "Try a different action prefix, or clear the filter."
                : "Actions are recorded when users and agents change or review data."
            }
          />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[1000px] text-left">
                <thead className="table-head">
                  <tr>
                    <th className="px-5 py-3">Time</th>
                    <th className="px-5 py-3">Action</th>
                    <th className="px-5 py-3">Entity</th>
                    <th className="px-5 py-3">Description</th>
                    <th className="px-5 py-3">Actor</th>
                    <th className="px-5 py-3 text-right">Detail</th>
                  </tr>
                </thead>
                <tbody>
                  {data?.items.map((log) => (
                    <tr key={log.id} className="border-b border-slate-100 last:border-0 hover:bg-slate-50/70">
                      <td className="whitespace-nowrap px-5 py-3 text-[11px] text-slate-500">{formatDateTime(log.created_at)}</td>
                      <td className={`whitespace-nowrap px-5 py-3 font-mono text-[10px] font-semibold ${actionTone(log.action)}`}>
                        {log.action}
                      </td>
                      <td className="whitespace-nowrap px-5 py-3 text-[11px] text-slate-600">
                        {log.entity_type ? titleCase(log.entity_type) : "—"}
                      </td>
                      <td className="max-w-[360px] px-5 py-3">
                        <p className="line-clamp-2 text-[11px] text-slate-600">{log.description || "—"}</p>
                      </td>
                      <td className="whitespace-nowrap px-5 py-3 font-mono text-[10px] text-slate-400">
                        {log.actor_user_id ? `${log.actor_user_id.slice(0, 8)}…` : "system"}
                      </td>
                      <td className="whitespace-nowrap px-5 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => setSelected(log)}
                          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-semibold text-brand-600 hover:bg-brand-50"
                        >
                          Inspect <Icon name="chevronRight" size={12} />
                        </button>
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

      <LogDrawer log={selected} onClose={() => setSelected(null)} />
    </>
  );
}
