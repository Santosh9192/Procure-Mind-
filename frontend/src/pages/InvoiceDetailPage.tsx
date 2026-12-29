import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { invoiceApi, investigationApi, mlApi } from "../lib/endpoints";
import type { MLInference } from "../lib/types";
import {
  formatDate,
  formatDateTime,
  formatMoney,
  formatPercent,
  getErrorMessage,
  titleCase,
} from "../lib/utils";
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
  KeyValue,
  PageHeader,
  Skeleton,
  StatusBadge,
} from "../components/ui";

interface LineMatch {
  invoice_line: number;
  po_line: number;
  description_similarity: number;
  invoice_quantity: string;
  po_quantity: string;
  invoice_unit_price: string;
  po_unit_price: string;
  invoice_line_total: string;
  po_line_total: string;
}

interface UnmatchedLine {
  invoice_line: number;
  description: string;
  line_total: string;
}

function DocumentViewer({ documentId, mimeType }: { documentId: string; mimeType: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { isLoading } = useQuery({
    queryKey: ["document-file", documentId],
    queryFn: async () => {
      const objectUrl = await invoiceApi.fileUrl(documentId);
      setUrl(objectUrl);
      return objectUrl;
    },
    staleTime: 5 * 60_000,
    retry: 1,
  });

  useEffect(() => {
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [url]);

  useEffect(() => {
    if (!url) setError(null);
  }, [url]);

  if (isLoading) {
    return (
      <div className="space-y-3 p-5">
        <Skeleton className="h-8 w-40" />
        <Skeleton className="h-72" />
      </div>
    );
  }
  if (!url) {
    return (
      <EmptyState
        icon="file"
        title="Preview unavailable"
        description="The original file could not be opened. The extracted fields are still available."
        className="py-12"
      />
    );
  }
  const isPdf = mimeType === "application/pdf";
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-2.5">
        <span className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-500">
          <Icon name="eye" size={13} /> Original document
        </span>
        <div className="flex items-center gap-2">
          <a
            href={url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-[11px] font-semibold text-brand-600 hover:text-brand-700"
          >
            <Icon name="external" size={12} /> Open
          </a>
          <a
            href={url}
            download="invoice-document.pdf"
            className="inline-flex items-center gap-1 text-[11px] font-semibold text-brand-600 hover:text-brand-700"
          >
            <Icon name="download" size={12} /> Download
          </a>
        </div>
      </div>
      {error ? <p className="p-4 text-xs text-rose-600">{error}</p> : null}
      {isPdf ? (
        <iframe src={url} title="Original invoice document" className="h-[560px] w-full rounded-b-xl bg-slate-100" />
      ) : (
        <div className="p-4">
          <img src={url} alt="Original invoice" className="mx-auto max-h-[560px] rounded-lg border border-slate-200" />
        </div>
      )}
    </div>
  );
}

function MLFindings({ inference, loading, unavailable, message, onRetry, retrying }: {
  inference?: MLInference;
  loading: boolean;
  unavailable: boolean;
  message: string;
  onRetry: () => void;
  retrying: boolean;
}) {
  if (loading) {
    return (
      <div className="space-y-3 p-5">
        <Skeleton className="h-5 w-32" />
        <Skeleton className="h-16" />
        <Skeleton className="h-24" />
      </div>
    );
  }
  if (unavailable || !inference) {
    return (
      <div className="p-5">
        <div className="flex items-start gap-2.5 rounded-lg border border-amber-100 bg-amber-50/70 px-3.5 py-3">
          <Icon name="info" size={16} className="mt-0.5 shrink-0 text-amber-600" />
          <div>
            <p className="text-xs font-semibold text-amber-900">ML score not available</p>
            <p className="mt-0.5 text-[11px] leading-relaxed text-amber-800">{message}</p>
            <Button variant="secondary" size="sm" className="mt-3" loading={retrying} icon="refresh" onClick={onRetry}>
              Try again
            </Button>
          </div>
        </div>
        <p className="mt-3 text-[10px] leading-relaxed text-slate-400">
          Risk alerts and purchase order matching do not need the ML model. They still work.
        </p>
      </div>
    );
  }
  return (
    <div className="space-y-4 p-5">
      <div className="flex items-center justify-between">
        <StatusBadge value={inference.risk_level} label={`${titleCase(inference.risk_level)} risk`} />
        <span className="text-[10px] font-medium text-slate-400">
          Model {inference.model.version ?? "active"}
        </span>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div className="rounded-lg bg-slate-50 p-3">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Fraud probability</p>
          <p className="mt-1 text-lg font-bold text-navy-900">{formatPercent(inference.fraud.probability)}</p>
          <p className="text-[10px] text-slate-400">Threshold {formatPercent(inference.fraud.threshold, 0)}</p>
        </div>
        <div className="rounded-lg bg-slate-50 p-3">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Anomaly score</p>
          <p className="mt-1 text-lg font-bold text-navy-900">{inference.anomaly.score.toFixed(3)}</p>
          <p className="text-[10px] text-slate-400">
            {inference.anomaly.is_anomaly ? "Above threshold" : "Within range"}
          </p>
        </div>
      </div>
      <div>
        <p className="mb-2 text-[10px] font-semibold uppercase tracking-wide text-slate-500">Top factors</p>
        <div className="space-y-2.5">
          {inference.top_factors.slice(0, 5).map((factor) => {
            const max = Math.max(...inference.top_factors.map((item) => Math.abs(item.importance)), 0.001);
            const width = Math.max(4, (Math.abs(factor.importance) / max) * 100);
            return (
              <div key={factor.feature}>
                <div className="flex items-center justify-between gap-2 text-[11px]">
                  <span className="truncate text-slate-600">{titleCase(factor.feature)}</span>
                  <span className="font-semibold text-slate-800">{factor.importance.toFixed(3)}</span>
                </div>
                <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-100">
                  <div className="h-full rounded-full bg-brand-400" style={{ width: `${width}%` }} />
                </div>
              </div>
            );
          })}
        </div>
      </div>
      <p className="text-[10px] leading-relaxed text-slate-400">{inference.disclaimer}</p>
    </div>
  );
}

export function InvoiceDetailPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const user = useAuthStore((state) => state.user);
  const [MLErrorDismissed, setMLErrorDismissed] = useState(false);

  const invoiceQuery = useQuery({
    queryKey: ["invoice", id],
    queryFn: () => invoiceApi.get(id),
    enabled: Boolean(id),
  });

  const mlQuery = useQuery({
    queryKey: ["invoice-ml", id],
    queryFn: () => mlApi.inferInvoice(id),
    enabled: Boolean(id),
    retry: false,
  });

  const evaluate = useMutation({
    mutationFn: () => invoiceApi.evaluate(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["invoice", id] });
      queryClient.invalidateQueries({ queryKey: ["invoices"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      toast("Invoice re-evaluated", "success", "Risk alerts and matching are up to date.");
    },
    onError: (error) => toast("Could not evaluate invoice", "error", getErrorMessage(error)),
  });

  const investigate = useMutation({
    mutationFn: (alertId: string) => investigationApi.create(alertId),
    onSuccess: (investigation) => {
      toast("Investigation created", "success", "The workspace is ready to run the agents.");
      navigate(`/investigations?id=${investigation.id}`);
    },
    onError: (error) => toast("Could not create investigation", "error", getErrorMessage(error)),
  });

  if (invoiceQuery.isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-52" />
        <div className="grid gap-4 xl:grid-cols-3">
          <Skeleton className="h-[560px] xl:col-span-2" />
          <Skeleton className="h-[560px]" />
        </div>
      </div>
    );
  }
  if (invoiceQuery.isError || !invoiceQuery.data) {
    return (
      <>
        <PageHeader title="Invoice" description="Invoice details" />
        <ErrorState message={getErrorMessage(invoiceQuery.error)} onRetry={() => invoiceQuery.refetch()} />
      </>
    );
  }

  const invoice = invoiceQuery.data;
  const lineMatches = (invoice.match_summary.line_matches ?? []) as unknown as LineMatch[];
  const unmatched = (invoice.match_summary.unmatched_invoice_lines ?? []) as unknown as UnmatchedLine[];
  const totals = (invoice.match_summary.totals ?? {}) as Record<string, string | null>;

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-2 text-xs text-slate-500">
        <Link to="/invoices" className="inline-flex items-center gap-1 font-semibold text-slate-500 hover:text-brand-700">
          <Icon name="arrowLeft" size={13} /> Invoices
        </Link>
        <Icon name="chevronRight" size={12} className="text-slate-300" />
        <span className="font-medium text-slate-700">{invoice.invoice_number}</span>
      </div>

      <PageHeader
        eyebrow={invoice.vendor.name}
        title={`Invoice ${invoice.invoice_number}`}
        description={`${formatDate(invoice.invoice_date)} · ${invoice.po_number_raw ? `PO ${invoice.po_number_raw}` : "No purchase order reference"}`}
        actions={
          <>
            {canManage(user?.role) ? (
              <Button
                variant="secondary"
                icon="refresh"
                loading={evaluate.isPending}
                onClick={() => evaluate.mutate()}
              >
                Re-evaluate
              </Button>
            ) : null}
            <Link to="/risk-alerts">
              <Button variant="secondary" icon="alert">
                Risk alerts
              </Button>
            </Link>
          </>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <StatusBadge value={invoice.status} />
        <StatusBadge value={invoice.match_status} label={`PO ${titleCase(invoice.match_status)}`} />
        {invoice.alerts.length > 0 ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2 py-0.5 text-[11px] font-semibold text-rose-700 ring-1 ring-inset ring-rose-600/20">
            <Icon name="alert" size={11} /> {invoice.alerts.length} risk alert(s)
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 ring-1 ring-inset ring-emerald-600/20">
            <Icon name="check" size={11} /> No stored alerts
          </span>
        )}
        <span className="text-xs font-semibold text-navy-900">{formatMoney(invoice.total_amount, invoice.currency)}</span>
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <Card className="overflow-hidden">
            <CardHeader
              title="Original document"
              description={
                invoice.document
                  ? `${invoice.document.original_filename} · ${invoice.document.page_count ?? 1} page(s)`
                  : "No source document is linked to this invoice."
              }
            />
            {invoice.document ? (
              <DocumentViewer documentId={invoice.document.id} mimeType={invoice.document.mime_type} />
            ) : (
              <EmptyState
                icon="file"
                title="No document attached"
                description="This invoice has no original PDF in storage."
                className="py-10"
              />
            )}
          </Card>

          <Card>
            <CardHeader
              title="Extracted fields"
              description="Values parsed from the source document. Raw values are kept for audit."
              actions={
                invoice.extraction_confidence ? (
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-600">
                    Confidence {Number(invoice.extraction_confidence).toFixed(0)}%
                  </span>
                ) : null
              }
            />
            <dl className="grid gap-x-6 gap-y-4 p-5 sm:grid-cols-2 lg:grid-cols-3">
              <KeyValue label="Vendor">{invoice.vendor.name}</KeyValue>
              <KeyValue label="Vendor tax ID">{invoice.vendor_tax_id_raw || invoice.vendor.tax_id || "—"}</KeyValue>
              <KeyValue label="Invoice number">{invoice.invoice_number}</KeyValue>
              <KeyValue label="Invoice date">{formatDate(invoice.invoice_date)}</KeyValue>
              <KeyValue label="Due date">{formatDate(invoice.due_date)}</KeyValue>
              <KeyValue label="Currency">{invoice.currency}</KeyValue>
              <KeyValue label="Subtotal">{formatMoney(invoice.subtotal, invoice.currency)}</KeyValue>
              <KeyValue label="Tax">{formatMoney(invoice.tax_amount, invoice.currency)}</KeyValue>
              <KeyValue label="Total">
                <span className="font-bold text-navy-900">{formatMoney(invoice.total_amount, invoice.currency)}</span>
              </KeyValue>
              <KeyValue label="Extraction method">{titleCase(invoice.extraction_method)}</KeyValue>
              <KeyValue label="Matched at">{formatDateTime(invoice.matched_at)}</KeyValue>
              <KeyValue label="Received">{formatDateTime(invoice.created_at)}</KeyValue>
            </dl>
          </Card>

          <Card className="overflow-hidden">
            <CardHeader
              title="Line items"
              description={`${invoice.items.length} extracted line item(s).`}
            />
            {invoice.items.length === 0 ? (
              <EmptyState icon="invoice" title="No line items" description="The extractor found no line items on this invoice." className="py-8" />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] text-left text-xs">
                  <thead className="table-head">
                    <tr>
                      <th className="px-5 py-2.5">#</th>
                      <th className="px-5 py-2.5">Description</th>
                      <th className="px-5 py-2.5 text-right">Qty</th>
                      <th className="px-5 py-2.5 text-right">Unit price</th>
                      <th className="px-5 py-2.5 text-right">Line total</th>
                      <th className="px-5 py-2.5">PO line</th>
                    </tr>
                  </thead>
                  <tbody>
                    {invoice.items.map((item) => {
                      const match = lineMatches.find((line) => line.invoice_line === item.line_number);
                      return (
                        <tr key={item.id} className="border-b border-slate-100 last:border-0">
                          <td className="px-5 py-3 text-slate-400">{item.line_number}</td>
                          <td className="px-5 py-3 font-medium text-slate-700">{item.description}</td>
                          <td className="px-5 py-3 text-right text-slate-600">{item.quantity}</td>
                          <td className="px-5 py-3 text-right text-slate-600">
                            {formatMoney(item.unit_price, invoice.currency)}
                          </td>
                          <td className="px-5 py-3 text-right font-semibold text-navy-900">
                            {formatMoney(item.line_total, invoice.currency)}
                          </td>
                          <td className="px-5 py-3">
                            {match ? (
                              <span className="text-[10px] font-semibold text-emerald-600">Line {match.po_line}</span>
                            ) : (
                              <span className="text-[10px] font-semibold text-rose-600">Unmatched</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card>
            <CardHeader
              title="Purchase order comparison"
              description="Deterministic comparison between this invoice and the linked purchase order."
            />
            <div className="p-5">
              {invoice.po_number_raw || totals.po_number ? (
                <>
                  <div className="grid gap-3 sm:grid-cols-4">
                    {[
                      ["Invoice total", totals.invoice_total],
                      ["PO total", totals.po_total],
                      ["Other invoices", totals.other_invoices_total],
                      ["Remaining before invoice", totals.remaining_before_invoice],
                    ].map(([label, value]) => (
                      <div key={label} className="rounded-lg bg-slate-50 px-3 py-2.5">
                        <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">{label}</p>
                        <p className="mt-1 text-xs font-bold text-navy-900">
                          {value ? formatMoney(value, invoice.currency) : "—"}
                        </p>
                      </div>
                    ))}
                  </div>
                  <div className="mt-4 overflow-x-auto">
                    <table className="w-full min-w-[680px] text-left text-xs">
                      <thead className="table-head">
                        <tr>
                          <th className="px-3 py-2.5">Invoice line</th>
                          <th className="px-3 py-2.5">PO line</th>
                          <th className="px-3 py-2.5">Similarity</th>
                          <th className="px-3 py-2.5 text-right">Invoice qty</th>
                          <th className="px-3 py-2.5 text-right">PO qty</th>
                          <th className="px-3 py-2.5 text-right">Invoice price</th>
                          <th className="px-3 py-2.5 text-right">PO price</th>
                        </tr>
                      </thead>
                      <tbody>
                        {lineMatches.length === 0 ? (
                          <tr>
                            <td colSpan={7} className="px-3 py-6 text-center text-slate-400">
                              No line-level matches were recorded.
                            </td>
                          </tr>
                        ) : (
                          lineMatches.map((line) => (
                            <tr key={line.invoice_line} className="border-b border-slate-100 last:border-0">
                              <td className="px-3 py-2.5">{line.invoice_line}</td>
                              <td className="px-3 py-2.5">{line.po_line}</td>
                              <td className="px-3 py-2.5 text-slate-500">{line.description_similarity.toFixed(1)}%</td>
                              <td className="px-3 py-2.5 text-right">{line.invoice_quantity}</td>
                              <td className="px-3 py-2.5 text-right">{line.po_quantity}</td>
                              <td className="px-3 py-2.5 text-right">{formatMoney(line.invoice_unit_price, invoice.currency)}</td>
                              <td className="px-3 py-2.5 text-right">{formatMoney(line.po_unit_price, invoice.currency)}</td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                  {unmatched.length > 0 ? (
                    <div className="mt-4 rounded-lg border border-rose-100 bg-rose-50/60 p-3.5">
                      <p className="flex items-center gap-1.5 text-xs font-semibold text-rose-800">
                        <Icon name="warning" size={14} /> {unmatched.length} unmatched invoice line(s)
                      </p>
                      <ul className="mt-1.5 list-disc space-y-1 pl-5 text-[11px] text-rose-700">
                        {unmatched.map((line) => (
                          <li key={line.invoice_line}>
                            Line {line.invoice_line}: {line.description} ({formatMoney(line.line_total, invoice.currency)})
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </>
              ) : (
                <EmptyState
                  icon="cart"
                  title="No purchase order matched"
                  description="This invoice has no PO reference. The missing-PO rule will raise an alert."
                  className="py-6"
                />
              )}
            </div>
          </Card>
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Vendor snapshot" />
            <div className="space-y-3 p-5 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="text-slate-500">Vendor</span>
                <Link to={`/vendors/${invoice.vendor.id}`} className="max-w-[60%] truncate font-semibold text-brand-700 hover:underline">
                  {invoice.vendor.name}
                </Link>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-slate-500">Code</span>
                <span className="font-semibold text-slate-800">{invoice.vendor.code}</span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-slate-500">Status</span>
                <StatusBadge value={invoice.vendor.status} dot={false} />
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-slate-500">Country</span>
                <span className="font-semibold text-slate-800">{invoice.vendor.country || "—"}</span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-slate-500">Bank account</span>
                <span className="font-mono text-[11px] font-semibold text-slate-800">
                  {invoice.vendor.bank_account || "Not recorded"}
                </span>
              </div>
            </div>
          </Card>

          <Card>
            <CardHeader
              title="ML findings"
              description="Statistical signal from the saved model. Not a fraud verdict."
            />
            <MLFindings
              inference={mlQuery.data}
              loading={mlQuery.isLoading}
              unavailable={mlQuery.isError || MLErrorDismissed}
              message={getErrorMessage(mlQuery.error)}
              onRetry={() => {
                setMLErrorDismissed(false);
                mlQuery.refetch();
              }}
              retrying={mlQuery.isFetching}
            />
          </Card>

          <Card>
            <CardHeader
              title="Risk alerts"
              description={
                invoice.alerts.length > 0
                  ? `${invoice.alerts.length} deterministic alert(s) for this invoice.`
                  : "No deterministic alert was raised."
              }
            />
            {invoice.alerts.length === 0 ? (
              <EmptyState
                icon="shield"
                title="No risk alerts"
                description="Rules found no issue. This is not a guarantee that the invoice is valid."
                className="py-8"
              />
            ) : (
              <div className="divide-y divide-slate-100">
                {invoice.alerts.map((alert) => (
                  <div key={alert.id} className="p-4">
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-xs font-semibold text-slate-800">{alert.title}</p>
                      <StatusBadge value={alert.severity} dot={false} />
                    </div>
                    {alert.explanation ? (
                      <p className="mt-1.5 text-[11px] leading-relaxed text-slate-500">{alert.explanation}</p>
                    ) : null}
                    <div className="mt-2 space-y-1 rounded-lg bg-slate-50 px-3 py-2 text-[10px] text-slate-500">
                      <p>
                        <span className="font-semibold text-slate-600">Observed:</span>{" "}
                        {alert.observed_value || "—"}
                      </p>
                      <p>
                        <span className="font-semibold text-slate-600">Expected:</span>{" "}
                        {alert.expected_value || "—"}
                      </p>
                      <p>
                        <span className="font-semibold text-slate-600">Difference:</span>{" "}
                        {alert.difference || "—"}
                      </p>
                    </div>
                    <div className="mt-3 flex flex-wrap items-center gap-2">
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[9px] text-slate-500">
                        {alert.rule_id}
                      </span>
                      <StatusBadge value={alert.status} label={titleCase(alert.status)} dot={false} />
                      {canManage(user?.role) && alert.status !== "resolved" && alert.status !== "dismissed" ? (
                        <Button
                          size="sm"
                          variant="subtle"
                          icon="search"
                          className="ml-auto"
                          loading={investigate.isPending && investigate.variables === alert.id}
                          onClick={() => investigate.mutate(alert.id)}
                        >
                          Investigate
                        </Button>
                      ) : null}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>

          {invoice.validation_issues.length > 0 ? (
            <Card>
              <CardHeader title="Extraction validation" description="Issues found while parsing the document." />
              <ul className="divide-y divide-slate-100">
                {invoice.validation_issues.map((issue, index) => (
                  <li key={index} className="flex items-start gap-2 px-5 py-3 text-[11px] text-slate-600">
                    <Icon name="warning" size={13} className="mt-0.5 shrink-0 text-amber-500" />
                    <span>{String((issue as { message?: string }).message ?? JSON.stringify(issue))}</span>
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}
        </div>
      </div>
    </>
  );
}
