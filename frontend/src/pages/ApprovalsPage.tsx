import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { investigationApi } from "../lib/endpoints";
import type { InvestigationListItem } from "../lib/types";
import { formatDateTime, getErrorMessage, titleCase } from "../lib/utils";
import { canManage } from "../lib/permissions";
import { useAuthStore } from "../store/auth";
import { toast } from "../store/ui";
import {
  Button,
  Card,
  Drawer,
  EmptyState,
  ErrorState,
  Field,
  PageHeader,
  Skeleton,
  StatusBadge,
  Textarea,
} from "../components/ui";

function ApprovalDrawer({ item, onClose }: { item: InvestigationListItem | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const user = useAuthStore((state) => state.user);
  const [note, setNote] = useState("");

  const detailQuery = useQuery({
    queryKey: ["investigation", item?.id],
    queryFn: () => investigationApi.get(item?.id ?? ""),
    enabled: Boolean(item),
  });

  const review = useMutation({
    mutationFn: (decision: "approve" | "reject") =>
      investigationApi.review(item?.id ?? "", decision, note || undefined),
    onSuccess: (_, decision) => {
      queryClient.invalidateQueries({ queryKey: ["approvals"] });
      queryClient.invalidateQueries({ queryKey: ["investigations"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      queryClient.invalidateQueries({ queryKey: ["reports"] });
      toast(
        decision === "approve" ? "Investigation approved" : "Recommendation rejected",
        "success",
        "The decision is saved in the audit log.",
      );
      setNote("");
      onClose();
    },
    onError: (error) => toast("Could not save decision", "error", getErrorMessage(error)),
  });

  const detail = detailQuery.data;

  return (
    <Drawer
      open={Boolean(item)}
      onClose={onClose}
      title={item?.title ?? "Approval"}
      description="Review the agent findings before a human decision."
      width="max-w-3xl"
    >
      {detailQuery.isLoading ? (
        <div className="space-y-3">
          <Skeleton className="h-24" />
          <Skeleton className="h-48" />
        </div>
      ) : detailQuery.isError || !detail ? (
        <ErrorState message={getErrorMessage(detailQuery.error)} />
      ) : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge value={detail.investigation.status} />
            {detail.recommendation ? <StatusBadge value={detail.recommendation.risk_level} label={`${titleCase(detail.recommendation.risk_level)} risk`} /> : null}
            <span className="text-[11px] text-slate-400">{detail.findings.length} finding(s)</span>
            <Link to={`/investigations?id=${detail.investigation.id}`} className="ml-auto text-[11px] font-semibold text-brand-600 hover:text-brand-700">
              Full workspace
            </Link>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-4">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Synthesis</p>
            <p className="mt-1 text-xs leading-relaxed text-slate-600">
              {detail.synthesis?.summary || "No synthesis recorded."}
            </p>
          </div>

          <div>
            <p className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Findings</p>
            <div className="space-y-2">
              {detail.findings.slice(0, 6).map((finding) => (
                <div key={finding.finding_id} className="rounded-lg border border-slate-200 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-semibold text-slate-800">
                      <span className="mr-1.5 font-mono text-[10px] text-slate-400">{finding.finding_id}</span>
                      {finding.title}
                    </p>
                    <StatusBadge value={finding.severity} dot={false} />
                  </div>
                  <p className="mt-1 line-clamp-2 text-[11px] text-slate-500">{finding.detail}</p>
                </div>
              ))}
              {detail.findings.length > 6 ? (
                <p className="text-[11px] text-slate-400">+ {detail.findings.length - 6} more in the workspace</p>
              ) : null}
            </div>
          </div>

          {detail.recommendation ? (
            <div className="rounded-lg border border-amber-100 bg-amber-50/60 p-4">
              <p className="text-[10px] font-semibold uppercase tracking-wide text-amber-700">Recommendation</p>
              <p className="mt-1 text-xs leading-relaxed text-amber-900">{detail.recommendation.recommendation}</p>
              <ul className="mt-2 space-y-1">
                {detail.recommendation.actions.map((action, index) => (
                  <li key={index} className="text-[11px] text-amber-800">
                    <span className="font-semibold">{titleCase(action.action)}:</span> {action.reason}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          {canManage(user?.role) ? (
            <div className="rounded-lg border border-slate-200 p-4">
              <Field label="Decision note" hint="Saved with the audit event and investigation conclusion.">
                <Textarea value={note} onChange={(event) => setNote(event.target.value)} placeholder="Explain the human decision…" />
              </Field>
              <div className="mt-3 flex flex-wrap justify-end gap-2">
                <Button variant="secondary" icon="close" loading={review.isPending && review.variables === "reject"} onClick={() => review.mutate("reject")}>
                  Reject
                </Button>
                <Button icon="check" loading={review.isPending && review.variables === "approve"} onClick={() => review.mutate("approve")}>
                  Approve and close
                </Button>
              </div>
            </div>
          ) : (
            <p className="rounded-lg bg-slate-50 px-3 py-2 text-[11px] text-slate-500">
              Your role can view the queue but cannot approve or reject.
            </p>
          )}
        </div>
      )}
    </Drawer>
  );
}

export function ApprovalsPage() {
  const [selected, setSelected] = useState<InvestigationListItem | null>(null);
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["approvals"],
    queryFn: () => investigationApi.list({ status: "pending_approval", limit: 50, offset: 0 }),
  });

  return (
    <>
      <PageHeader
        eyebrow="Risk"
        title="Approvals"
        description="Investigations waiting for a human decision. Agents never approve or pay on their own."
      />

      {isLoading ? (
        <div className="space-y-3">
          {[0, 1, 2].map((index) => (
            <Skeleton key={index} className="h-24" />
          ))}
        </div>
      ) : isError ? (
        <ErrorState message={getErrorMessage(error)} onRetry={() => refetch()} />
      ) : (data?.items.length ?? 0) === 0 ? (
        <Card>
          <EmptyState
            icon="approval"
            title="No approvals waiting"
            description="When an investigation finishes, it stops here for human review. Run one from the workspace to see it in this queue."
            action={
              <Link to="/investigations">
                <Button icon="search">Investigation workspace</Button>
              </Link>
            }
          />
        </Card>
      ) : (
        <div className="space-y-3">
          {data?.items.map((item) => (
            <Card key={item.id} className="p-5">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge value={item.priority} label={`${titleCase(item.priority)} priority`} dot={false} />
                    <StatusBadge value={item.status} />
                    {item.latest_risk_level ? (
                      <StatusBadge value={item.latest_risk_level} label={`${titleCase(item.latest_risk_level)} risk`} dot={false} />
                    ) : null}
                  </div>
                  <h3 className="mt-2 text-sm font-semibold text-navy-900">{item.title}</h3>
                  <p className="mt-1 text-[11px] text-slate-500">
                    {item.finding_count} finding(s) · created {formatDateTime(item.created_at)}
                  </p>
                </div>
                <Button variant="secondary" icon="eye" onClick={() => setSelected(item)}>
                  Review evidence
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}

      <ApprovalDrawer item={selected} onClose={() => setSelected(null)} />
    </>
  );
}
