import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { investigationApi } from "../lib/endpoints";
import type { AgentStep, Finding, InvestigationDetail, InvestigationListItem, SourceRef } from "../lib/types";
import { formatDateTime, getErrorMessage, relativeTime, titleCase } from "../lib/utils";
import { canManage } from "../lib/permissions";
import { useAuthStore } from "../store/auth";
import { toast } from "../store/ui";
import { Icon, type IconName } from "../components/icons";
import { ReportContent } from "../components/ReportContent";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  Field,
  Modal,
  PageHeader,
  SearchInput,
  Skeleton,
  StatusBadge,
  Tabs,
  Textarea,
} from "../components/ui";

const agentIcons: Record<string, IconName> = {
  supervisor: "shield",
  invoice_analysis: "invoice",
  vendor_analysis: "building",
  purchase_order_matching: "cart",
  evidence_retrieval: "book",
  evidence_aggregation: "file",
  synthesis: "sparkles",
  recommendation: "check",
  report_generation: "report",
  human_review: "approval",
  audit_logging: "history",
};

const agentLabels: Record<string, string> = {
  supervisor: "Supervisor",
  invoice_analysis: "Invoice Analysis",
  vendor_analysis: "Vendor Analysis",
  purchase_order_matching: "PO Matching",
  evidence_retrieval: "Evidence Retrieval",
  evidence_aggregation: "Evidence Aggregation",
  synthesis: "Investigation Synthesis",
  recommendation: "Recommendation",
  report_generation: "Report Generation",
  human_review: "Human Review Gate",
  audit_logging: "Audit Logging",
};

function SourceChip({ source }: { source: SourceRef }) {
  const isInvoice = source.source_type === "invoice" && /^[0-9a-f-]{36}$/i.test(source.source_id);
  const label = `${titleCase(source.source_type)} · ${source.label}${source.page_number ? ` · p.${source.page_number}` : ""}`;
  const className =
    "inline-flex max-w-full items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-[10px] font-medium text-slate-600";
  if (isInvoice) {
    return (
      <Link to={`/invoices/${source.source_id}`} className={`${className} hover:border-brand-200 hover:bg-brand-50 hover:text-brand-700`}>
        <Icon name="invoice" size={11} />
        <span className="truncate">{label}</span>
      </Link>
    );
  }
  return (
    <span className={className} title={`${source.source_type}: ${source.source_id}`}>
      <Icon name={source.source_type === "knowledge_document" ? "book" : "file"} size={11} />
      <span className="truncate">{label}</span>
    </span>
  );
}

function FindingCard({ finding }: { finding: Finding }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex min-w-0 items-start gap-2">
          <span className="mt-0.5 rounded-md bg-navy-900 px-1.5 py-0.5 font-mono text-[10px] font-bold text-white">
            {finding.finding_id}
          </span>
          <div className="min-w-0">
            <p className="text-sm font-semibold text-navy-900">{finding.title}</p>
            <p className="mt-0.5 text-[10px] uppercase tracking-wide text-slate-400">
              {titleCase(finding.category)} · confidence {Math.round(finding.confidence * 100)}%
            </p>
          </div>
        </div>
        <StatusBadge value={finding.severity} />
      </div>
      <p className="mt-2.5 whitespace-pre-wrap text-xs leading-relaxed text-slate-600">{finding.detail}</p>
      <div className="mt-3 flex flex-wrap gap-1.5 border-t border-slate-100 pt-2.5">
        {finding.source_refs.map((source, index) => (
          <SourceChip key={index} source={source} />
        ))}
      </div>
    </div>
  );
}

function TimelineStep({ step, isLast }: { step: AgentStep; isLast: boolean }) {
  const [open, setOpen] = useState(false);
  const icon = agentIcons[step.agent] ?? "activity";
  const tone =
    step.status === "failed"
      ? "bg-rose-50 text-rose-600 ring-rose-100"
      : step.status === "degraded"
        ? "bg-amber-50 text-amber-600 ring-amber-100"
        : "bg-emerald-50 text-emerald-600 ring-emerald-100";
  return (
    <li className="relative pl-9">
      {!isLast ? <span className="absolute left-[13px] top-8 h-[calc(100%-16px)] w-px bg-slate-200" /> : null}
      <span className={`absolute left-0 top-1 flex h-7 w-7 items-center justify-center rounded-full ring-4 ${tone}`}>
        <Icon name={icon} size={13} />
      </span>
      <div className="pb-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-xs font-semibold text-navy-900">
              {step.sequence}. {agentLabels[step.agent] ?? titleCase(step.agent)}
            </p>
            <StatusBadge value={step.status} dot={false} />
          </div>
          <span className="text-[10px] text-slate-400">
            {step.duration_ms} ms · {formatDateTime(step.started_at)}
          </span>
        </div>
        <p className="mt-1 text-xs leading-relaxed text-slate-500">{step.summary || "No summary recorded."}</p>
        {step.error ? (
          <p className="mt-1 rounded-md bg-rose-50 px-2 py-1 text-[10px] text-rose-700">{step.error}</p>
        ) : null}
        {step.tool_calls.length > 0 ? (
          <div className="mt-2">
            <button
              type="button"
              onClick={() => setOpen((value) => !value)}
              className="inline-flex items-center gap-1 text-[10px] font-semibold text-brand-600 hover:text-brand-700"
            >
              <Icon name={open ? "chevronDown" : "chevronRight"} size={11} />
              {step.tool_calls.length} tool call(s)
            </button>
            {open ? (
              <div className="mt-2 space-y-1.5">
                {step.tool_calls.map((call, index) => (
                  <div key={index} className="rounded-lg border border-slate-200 bg-slate-50/70 px-3 py-2 text-[10px]">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-slate-700">{call.tool}</span>
                      <span className={call.status === "completed" ? "text-emerald-600" : "text-rose-600"}>
                        {call.status} · {call.duration_ms} ms
                      </span>
                    </div>
                    <p className="mt-0.5 text-slate-500">{call.result_summary}</p>
                    {Object.keys(call.arguments || {}).length > 0 ? (
                      <p className="mt-0.5 truncate font-mono text-[9px] text-slate-400">
                        {JSON.stringify(call.arguments)}
                      </p>
                    ) : null}
                  </div>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}
      </div>
    </li>
  );
}

function WorkspaceSkeleton() {
  return (
    <div className="space-y-4">
      <Skeleton className="h-24" />
      <div className="grid gap-4 lg:grid-cols-2">
        <Skeleton className="h-52" />
        <Skeleton className="h-52" />
      </div>
      <Skeleton className="h-64" />
    </div>
  );
}

function InvestigationPanel({ investigationId }: { investigationId: string }) {
  const queryClient = useQueryClient();
  const user = useAuthStore((state) => state.user);
  const canRun = canManage(user?.role);
  const [tab, setTab] = useState<"overview" | "timeline" | "evidence" | "report">("overview");
  const [reviewDecision, setReviewDecision] = useState<"approve" | "reject" | null>(null);
  const [note, setNote] = useState("");
  const [now, setNow] = useState(Date.now());

  const detailQuery = useQuery({
    queryKey: ["investigation", investigationId],
    queryFn: () => investigationApi.get(investigationId),
    enabled: Boolean(investigationId),
    refetchInterval: (query) => {
      const detail = query.state.data as InvestigationDetail | undefined;
      return detail?.latest_run?.status === "running" ? 3000 : false;
    },
  });

  const runMutation = useMutation({
    mutationFn: () => investigationApi.run(investigationId),
    onSuccess: (detail) => {
      queryClient.setQueryData(["investigation", investigationId], detail);
      queryClient.invalidateQueries({ queryKey: ["investigations"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      toast("Investigation run finished", "success", "The workflow is waiting for human review.");
      setTab(detail.latest_run?.status === "failed" ? "overview" : "timeline");
    },
    onError: (error) => toast("Investigation run failed", "error", getErrorMessage(error)),
  });

  const reviewMutation = useMutation({
    mutationFn: (decision: "approve" | "reject") =>
      investigationApi.review(investigationId, decision, note || undefined),
    onSuccess: (detail, decision) => {
      queryClient.setQueryData(["investigation", investigationId], detail);
      queryClient.invalidateQueries({ queryKey: ["investigations"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      queryClient.invalidateQueries({ queryKey: ["approvals"] });
      queryClient.invalidateQueries({ queryKey: ["reports"] });
      toast(
        decision === "approve" ? "Investigation approved" : "Recommendation rejected",
        "success",
        decision === "approve"
          ? "The investigation is closed and the report is approved."
          : "The investigation returned to open status.",
      );
      setReviewDecision(null);
      setNote("");
    },
    onError: (error) => toast("Review failed", "error", getErrorMessage(error)),
  });

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const evidenceQuery = useQuery({
    queryKey: ["investigation-evidence", investigationId],
    queryFn: () => investigationApi.evidence(investigationId),
    enabled: Boolean(investigationId) && tab === "evidence",
  });

  const detail = detailQuery.data;
  const running = runMutation.isPending || detail?.latest_run?.status === "running";
  const awaitingReview = detail?.latest_run?.status === "awaiting_review";

  if (detailQuery.isLoading) return <WorkspaceSkeleton />;
  if (detailQuery.isError || !detail) {
    return <ErrorState message={getErrorMessage(detailQuery.error)} onRetry={() => detailQuery.refetch()} />;
  }

  const investigation = detail.investigation;
  const findings = detail.findings;
  const recommendation = detail.recommendation;
  const steps = detail.steps;
  const elapsed = running && detail.latest_run?.started_at
    ? Math.max(0, Math.round((now - new Date(detail.latest_run.started_at).getTime()) / 1000))
    : 0;

  return (
    <div className="space-y-4">
      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-start justify-between gap-4 p-5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-md bg-navy-900 px-1.5 py-0.5 font-mono text-[9px] font-bold uppercase tracking-wide text-white">
                {investigation.priority} priority
              </span>
              <StatusBadge value={investigation.status} />
              {detail.latest_run ? <StatusBadge value={detail.latest_run.status} label={`Run ${titleCase(detail.latest_run.status)}`} /> : null}
              {recommendation ? (
                <StatusBadge value={recommendation.risk_level} label={`${titleCase(recommendation.risk_level)} risk`} />
              ) : null}
            </div>
            <h2 className="mt-2 text-lg font-bold tracking-tight text-navy-900">{investigation.title}</h2>
            <p className="mt-1 max-w-2xl text-xs leading-relaxed text-slate-500">
              {investigation.description || "No description recorded."}
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-slate-400">
              <span>Created {formatDateTime(investigation.created_at)}</span>
              {detail.latest_run?.model ? <span>Model {detail.latest_run.model}</span> : null}
              {detail.alert ? (
                <Link to={`/invoices/${detail.alert.invoice_id}`} className="font-semibold text-brand-600 hover:text-brand-700">
                  Source invoice
                </Link>
              ) : null}
              {detail.alert?.invoice_id ? (
                <Link to="/risk-alerts" className="font-semibold text-brand-600 hover:text-brand-700">
                  Alert {detail.alert.rule_id}
                </Link>
              ) : null}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {canRun && (!detail.latest_run || ["failed", "rejected"].includes(detail.latest_run.status)) ? (
              <Button icon="play" loading={running} onClick={() => runMutation.mutate()}>
                {running ? "Agents working…" : "Run investigation"}
              </Button>
            ) : null}
            {canRun && awaitingReview ? (
              <>
                <Button variant="secondary" icon="close" onClick={() => setReviewDecision("reject")}>
                  Reject
                </Button>
                <Button icon="check" onClick={() => setReviewDecision("approve")}>
                  Approve
                </Button>
              </>
            ) : null}
          </div>
        </div>

        {running ? (
          <div className="flex items-center gap-3 border-t border-brand-100 bg-brand-50/70 px-5 py-3.5">
            <Icon name="refresh" size={16} className="animate-spin text-brand-600" />
            <div>
              <p className="text-xs font-semibold text-brand-800">
                Agents are collecting evidence{detail.latest_run?.current_step ? ` · ${titleCase(detail.latest_run.current_step)}` : ""}
              </p>
              <p className="mt-0.5 text-[11px] text-brand-700">
                {elapsed}s elapsed. Read-only tools only. The run stops for human review.
              </p>
            </div>
          </div>
        ) : null}

        {detail.latest_run?.status === "failed" ? (
          <div className="border-t border-rose-100 bg-rose-50/70 px-5 py-3.5 text-xs text-rose-700">
            <span className="font-semibold">The last run did not finish.</span>{" "}
            {detail.latest_run.error || "Check the workflow warnings and try again."}
          </div>
        ) : null}

        {detail.warnings.length > 0 && !running ? (
          <div className="border-t border-amber-100 bg-amber-50/60 px-5 py-3">
            <ul className="space-y-1 text-[11px] text-amber-800">
              {detail.warnings.map((warning, index) => (
                <li key={index} className="flex items-start gap-1.5">
                  <Icon name="info" size={12} className="mt-0.5 shrink-0" /> {warning}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </Card>

      {!detail.latest_run ? (
        <Card>
          <EmptyState
            icon="search"
            title="This investigation has not run yet"
            description="Run the controlled workflow. The supervisor plans the work, then invoice, vendor, purchase order and document agents collect evidence. A human makes the final decision."
            action={
              canRun ? (
                <Button icon="play" loading={runMutation.isPending} onClick={() => runMutation.mutate()}>
                  Run investigation
                </Button>
              ) : (
                <p className="text-xs text-slate-500">An auditor can view the run but cannot start it.</p>
              )
            }
          />
        </Card>
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Tabs
              value={tab}
              onChange={setTab}
              tabs={[
                { value: "overview", label: "Findings & recommendation", count: detail.findings.length },
                { value: "timeline", label: "Agent timeline", count: steps.length },
                { value: "evidence", label: "Evidence", count: detail.evidence_count },
                { value: "report", label: "Report" },
              ]}
            />
            <span className="flex items-center gap-1.5 text-[11px] text-slate-400">
              <Icon name="lock" size={12} /> Read-only agent tools
            </span>
          </div>

          {tab === "overview" ? (
            <div className="grid gap-4 xl:grid-cols-3">
              <div className="space-y-3 xl:col-span-2">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-navy-900">Findings</h3>
                  <span className="text-[11px] text-slate-400">{findings.length} grounded finding(s)</span>
                </div>
                {findings.length === 0 ? (
                  <Card>
                    <EmptyState
                      icon="shield"
                      title="No findings recorded"
                      description="The agents did not record a risk finding for this invoice."
                    />
                  </Card>
                ) : (
                  findings.map((finding) => <FindingCard key={finding.finding_id} finding={finding} />)
                )}
              </div>

              <div className="space-y-4">
                <Card>
                  <div className="border-b border-slate-100 px-5 py-4">
                    <h3 className="text-sm font-semibold text-navy-900">AI synthesis</h3>
                    <p className="mt-0.5 text-[11px] text-slate-500">
                      {detail.synthesis
                        ? `${titleCase(detail.synthesis.method)} · confidence ${Math.round(detail.synthesis.confidence * 100)}%`
                        : "No synthesis available."}
                    </p>
                  </div>
                  <div className="p-5">
                    {detail.synthesis ? (
                      <>
                        <p className="text-xs leading-relaxed text-slate-600">{detail.synthesis.summary}</p>
                        <div className="mt-3 flex flex-wrap gap-1.5">
                          {detail.synthesis.finding_ids.map((id) => (
                            <span key={id} className="rounded-md bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                              {id}
                            </span>
                          ))}
                        </div>
                      </>
                    ) : (
                      <p className="text-xs text-slate-400">Run the workflow to generate a synthesis.</p>
                    )}
                  </div>
                </Card>

                <Card>
                  <div className="border-b border-slate-100 px-5 py-4">
                    <h3 className="text-sm font-semibold text-navy-900">Recommendation</h3>
                    <p className="mt-0.5 text-[11px] text-slate-500">Advisory only. A human must approve.</p>
                  </div>
                  {recommendation ? (
                    <div className="space-y-4 p-5">
                      <div className="flex items-center justify-between">
                        <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Risk level</span>
                        <StatusBadge value={recommendation.risk_level} />
                      </div>
                      <p className="text-xs leading-relaxed text-slate-600">{recommendation.recommendation}</p>
                      <div className="space-y-2">
                        {recommendation.actions.map((action, index) => (
                          <div key={`${action.action}-${index}`} className="rounded-lg border border-slate-200 bg-slate-50/60 p-3">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="text-xs font-semibold text-navy-900">{titleCase(action.action)}</span>
                              <span className="flex flex-wrap gap-1">
                                {action.finding_ids.map((id) => (
                                  <span key={id} className="rounded bg-white px-1.5 py-0.5 font-mono text-[9px] text-slate-500 ring-1 ring-slate-200">
                                    {id}
                                  </span>
                                ))}
                              </span>
                            </div>
                            <p className="mt-1 text-[11px] leading-relaxed text-slate-500">{action.reason}</p>
                          </div>
                        ))}
                      </div>
                      <div className="flex items-start gap-2 rounded-lg border border-amber-100 bg-amber-50/70 px-3 py-2.5 text-[11px] text-amber-800">
                        <Icon name="approval" size={14} className="mt-0.5 shrink-0" />
                        <span>
                          Human approval is required. Agents did not pay, approve, delete or change any record.
                        </span>
                      </div>
                      {awaitingReview && canRun ? (
                        <div className="flex gap-2">
                          <Button variant="secondary" className="flex-1" onClick={() => setReviewDecision("reject")}>
                            Reject
                          </Button>
                          <Button className="flex-1" icon="check" onClick={() => setReviewDecision("approve")}>
                            Approve
                          </Button>
                        </div>
                      ) : awaitingReview ? (
                        <p className="text-[11px] text-slate-500">
                          Waiting for a manager or administrator to review this recommendation.
                        </p>
                      ) : null}
                      {investigation.status === "closed" ? (
                        <div className="rounded-lg border border-emerald-100 bg-emerald-50/70 px-3 py-2.5 text-[11px] text-emerald-800">
                          Approved and closed. {investigation.conclusion || ""}
                        </div>
                      ) : null}
                    </div>
                  ) : (
                    <p className="p-5 text-xs text-slate-400">No recommendation recorded yet.</p>
                  )}
                </Card>
              </div>
            </div>
          ) : null}

          {tab === "timeline" ? (
            <Card className="p-5">
              {steps.length === 0 ? (
                <EmptyState icon="activity" title="No agent steps yet" description="Run the investigation to record the timeline." />
              ) : (
                <ol>
                  {steps.map((step, index) => (
                    <TimelineStep key={`${step.sequence}-${step.agent}`} step={step} isLast={index === steps.length - 1} />
                  ))}
                </ol>
              )}
            </Card>
          ) : null}

          {tab === "evidence" ? (
            <Card>
              {evidenceQuery.isLoading ? (
                <div className="space-y-3 p-5">
                  <Skeleton className="h-16" />
                  <Skeleton className="h-16" />
                  <Skeleton className="h-16" />
                </div>
              ) : evidenceQuery.isError ? (
                <ErrorState message={getErrorMessage(evidenceQuery.error)} onRetry={() => evidenceQuery.refetch()} compact />
              ) : (evidenceQuery.data?.items.length ?? 0) === 0 ? (
                <EmptyState
                  icon="file"
                  title="No saved evidence"
                  description="Evidence records are saved when the workflow aggregates findings."
                />
              ) : (
                <div className="divide-y divide-slate-100">
                  {evidenceQuery.data?.items.map((item) => (
                    <div key={item.id} className="p-5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
                            <Icon name={item.evidence_type === "document" ? "book" : item.evidence_type === "alert" ? "alert" : "file"} size={14} />
                          </span>
                          <p className="text-xs font-semibold text-navy-900">{item.title}</p>
                        </div>
                        <div className="flex items-center gap-2">
                          {item.locator.finding_id ? (
                            <span className="rounded bg-navy-900 px-1.5 py-0.5 font-mono text-[9px] font-bold text-white">
                              {item.locator.finding_id}
                            </span>
                          ) : null}
                          <span className="text-[10px] text-slate-400">{formatDateTime(item.created_at)}</span>
                        </div>
                      </div>
                      <p className="mt-2 text-xs leading-relaxed text-slate-600">{item.content}</p>
                      {item.locator.sources && item.locator.sources.length > 0 ? (
                        <div className="mt-2.5 flex flex-wrap gap-1.5">
                          {item.locator.sources.map((source, index) => (
                            <SourceChip key={index} source={source} />
                          ))}
                        </div>
                      ) : null}
                    </div>
                  ))}
                </div>
              )}
            </Card>
          ) : null}

          {tab === "report" ? (
            <Card>
              {detail.report ? (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-5 py-4">
                    <div>
                      <h3 className="text-sm font-semibold text-navy-900">{detail.report.title}</h3>
                      <p className="mt-0.5 text-[11px] text-slate-500">Draft report from the workflow. Human approval decides its final status.</p>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge value={detail.report.status} />
                      <Link to="/reports" className="text-xs font-semibold text-brand-600 hover:text-brand-700">
                        All reports
                      </Link>
                    </div>
                  </div>
                  <div className="p-5">
                    <ReportContent content={detail.report.content} />
                  </div>
                </>
              ) : (
                <EmptyState
                  icon="report"
                  title="No report generated"
                  description="Run the workflow to generate a draft report with cited findings."
                />
              )}
            </Card>
          ) : null}
        </>
      )}

      <Modal
        open={Boolean(reviewDecision)}
        onClose={() => setReviewDecision(null)}
        title={reviewDecision === "approve" ? "Approve this investigation?" : "Reject this recommendation?"}
        description={
          reviewDecision === "approve"
            ? "Approval closes the investigation and marks its report as approved. No payment is executed."
            : "Rejection returns the investigation to open status so it can be reviewed again."
        }
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setReviewDecision(null)} disabled={reviewMutation.isPending}>
              Cancel
            </Button>
            <Button
              variant={reviewDecision === "approve" ? "primary" : "danger"}
              icon={reviewDecision === "approve" ? "check" : "close"}
              loading={reviewMutation.isPending}
              onClick={() => reviewDecision && reviewMutation.mutate(reviewDecision)}
            >
              {reviewDecision === "approve" ? "Approve and close" : "Reject"}
            </Button>
          </>
        }
      >
        <Field label="Review note" hint="This note is saved in the audit log and investigation conclusion.">
          <Textarea
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder="Explain your decision…"
          />
        </Field>
      </Modal>
    </div>
  );
}


export function InvestigationsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedId = searchParams.get("id");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  const listQuery = useQuery({
    queryKey: ["investigations", { statusFilter }],
    queryFn: () =>
      investigationApi.list({ status: statusFilter || undefined, limit: 50, offset: 0 }),
  });

  const filtered = useMemo(() => {
    const items = listQuery.data?.items ?? [];
    const term = search.trim().toLowerCase();
    if (!term) return items;
    return items.filter((item) => item.title.toLowerCase().includes(term));
  }, [listQuery.data, search]);

  const activeId = selectedId ?? filtered[0]?.id ?? null;

  const select = (item: InvestigationListItem) => {
    setSearchParams({ id: item.id });
  };

  return (
    <>
      <PageHeader
        eyebrow="Risk"
        title="Investigation workspace"
        description="Run a controlled agent workflow, inspect cited evidence and make the human decision."
        actions={
          <Link to="/risk-alerts">
            <Button variant="secondary" icon="plus">
              New from risk alert
            </Button>
          </Link>
        }
      />

      <div className="grid gap-4 lg:grid-cols-[320px_minmax(0,1fr)]">
        <div className="space-y-3">
          <div className="card p-3">
            <SearchInput value={search} onChange={setSearch} placeholder="Search investigations…" />
            <div className="mt-2 flex flex-wrap gap-1">
              {[
                { value: "", label: "All" },
                { value: "open", label: "Open" },
                { value: "in_progress", label: "In progress" },
                { value: "pending_approval", label: "Awaiting review" },
                { value: "closed", label: "Closed" },
              ].map((option) => (
                <button
                  key={option.value}
                  type="button"
                  onClick={() => setStatusFilter(option.value)}
                  className={`rounded-md px-2 py-1 text-[10px] font-semibold transition ${
                    statusFilter === option.value
                      ? "bg-navy-900 text-white"
                      : "bg-slate-100 text-slate-500 hover:bg-slate-200"
                  }`}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </div>

          <div className="card overflow-hidden">
            {listQuery.isLoading ? (
              <div className="space-y-2 p-3">
                {[0, 1, 2, 3].map((index) => (
                  <Skeleton key={index} className="h-16" />
                ))}
              </div>
            ) : listQuery.isError ? (
              <ErrorState message={getErrorMessage(listQuery.error)} onRetry={() => listQuery.refetch()} compact />
            ) : filtered.length === 0 ? (
              <EmptyState
                icon="search"
                title={search || statusFilter ? "No matching investigations" : "No investigations yet"}
                description={
                  search || statusFilter
                    ? "Clear the search or change the status filter."
                    : "Open a risk alert and choose Investigate to create the first investigation."
                }
                className="py-8"
                action={
                  !search && !statusFilter ? (
                    <Link to="/risk-alerts">
                      <Button variant="secondary" size="sm" icon="alert">Open risk alerts</Button>
                    </Link>
                  ) : undefined
                }
              />
            ) : (
              <ul className="max-h-[70vh] divide-y divide-slate-100 overflow-y-auto">
                {filtered.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => select(item)}
                      className={`w-full px-4 py-3 text-left transition-colors ${
                        activeId === item.id ? "bg-brand-50/70" : "hover:bg-slate-50"
                      }`}
                      aria-current={activeId === item.id}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <p className="line-clamp-2 text-xs font-semibold text-navy-900">{item.title}</p>
                        <StatusBadge value={item.status} dot={false} />
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[10px] text-slate-400">
                        <span>{relativeTime(item.created_at)}</span>
                        <span>·</span>
                        <span>{item.finding_count} finding(s)</span>
                        {item.latest_risk_level ? (
                          <>
                            <span>·</span>
                            <span className="font-semibold text-slate-500">{titleCase(item.latest_risk_level)} risk</span>
                          </>
                        ) : null}
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        <div className="min-w-0">
          {activeId ? (
            <InvestigationPanel key={activeId} investigationId={activeId} />
          ) : (
            <Card>
              <EmptyState
                icon="search"
                title="Select or start an investigation"
                description="Start from a suspicious invoice alert. The workflow will collect invoice, vendor, purchase order and policy evidence."
                action={
                  <Link to="/risk-alerts">
                    <Button icon="alert">Go to risk alerts</Button>
                  </Link>
                }
              />
            </Card>
          )}
        </div>
      </div>
    </>
  );
}
