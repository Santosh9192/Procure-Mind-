import { useDeferredValue, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { documentApi, invoiceApi } from "../lib/endpoints";
import type { DocumentMeta, Invoice } from "../lib/types";
import { formatDate, formatMoney, getErrorMessage, titleCase } from "../lib/utils";
import { useAuthStore } from "../store/auth";
import { canManage } from "../lib/permissions";
import { toast } from "../store/ui";
import { Icon } from "../components/icons";
import {
  Button,
  EmptyState,
  ErrorState,
  Modal,
  PageHeader,
  Pagination,
  SearchInput,
  Select,
  StatusBadge,
  TableSkeleton,
} from "../components/ui";

const LIMIT = 20;

function UploadInvoiceModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const user = useAuthStore((state) => state.user);
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [progressText, setProgressText] = useState("");
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: async (uploadFile: File) => {
      const response = await invoiceApi.upload(uploadFile);
      const documentId: string = response.document.id;
      setProgressText("Extracting invoice fields and matching the purchase order…");
      for (let attempt = 0; attempt < 45; attempt += 1) {
        await new Promise((resolve) => window.setTimeout(resolve, 2000));
        const document = (await documentApi.get(documentId)) as DocumentMeta;
        if (document.status === "processed") return document;
        if (document.status === "failed") {
          throw new Error(document.processing_error || "Invoice processing failed.");
        }
      }
      throw new Error("Processing is taking longer than expected. Check the invoice list shortly.");
    },
    onSuccess: (document) => {
      queryClient.invalidateQueries({ queryKey: ["invoices"] });
      queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      toast("Invoice processed", "success", "Fields were extracted and risk rules were evaluated.");
      onClose();
      if (document.invoice_id) navigate(`/invoices/${document.invoice_id}`);
    },
    onError: (caught) => {
      setError(getErrorMessage(caught));
      setProgressText("");
    },
  });

  useEffect(() => {
    if (!open) {
      setFile(null);
      setError(null);
      setProgressText("");
      mutation.reset();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const chooseFile = (candidate: File | null | undefined) => {
    setError(null);
    if (!candidate) return;
    if (candidate.type !== "application/pdf") {
      setError("Choose a PDF file. Other formats are not supported.");
      return;
    }
    if (candidate.size > 20 * 1024 * 1024) {
      setError("The file is larger than 20 MB.");
      return;
    }
    setFile(candidate);
  };

  if (!canManage(user?.role)) return null;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Upload an invoice"
      description="ProcureMind extracts fields, matches a purchase order and runs risk rules."
      size="md"
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button
            icon="upload"
            disabled={!file}
            loading={mutation.isPending}
            onClick={() => file && mutation.mutate(file)}
          >
            Upload and process
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          onDragOver={(event) => {
            event.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragOver(false);
            chooseFile(event.dataTransfer.files?.[0]);
          }}
          className={`flex w-full flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors ${
            dragOver
              ? "border-brand-400 bg-brand-50"
              : "border-slate-200 bg-slate-50/60 hover:border-brand-300 hover:bg-brand-50/40"
          }`}
        >
          <span className="flex h-11 w-11 items-center justify-center rounded-full bg-white text-brand-600 shadow-sm ring-1 ring-slate-200">
            <Icon name="upload" size={20} />
          </span>
          <span className="mt-3 text-sm font-semibold text-navy-900">
            {file ? file.name : "Drop a PDF here, or click to browse"}
          </span>
          <span className="mt-1 text-xs text-slate-500">
            {file
              ? `${(file.size / 1024 / 1024).toFixed(1)} MB · ready to upload`
              : "Digital PDF or scanned PDF, up to 20 MB"}
          </span>
        </button>
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf"
          className="sr-only"
          onChange={(event) => chooseFile(event.target.files?.[0])}
        />

        {mutation.isPending ? (
          <div className="flex items-start gap-3 rounded-lg border border-brand-100 bg-brand-50/60 px-4 py-3">
            <Icon name="refresh" size={17} className="mt-0.5 animate-spin text-brand-600" />
            <div>
              <p className="text-xs font-semibold text-brand-800">Processing invoice</p>
              <p className="mt-0.5 text-xs text-brand-700">
                {progressText || "Uploading the document…"}
              </p>
            </div>
          </div>
        ) : null}

        {error ? (
          <div role="alert" className="flex items-start gap-2 rounded-lg border border-rose-100 bg-rose-50 px-3.5 py-3 text-xs text-rose-700">
            <Icon name="warning" size={15} className="mt-0.5 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        <div className="rounded-lg border border-slate-200 bg-white px-4 py-3 text-[11px] leading-relaxed text-slate-500">
          <span className="font-semibold text-slate-700">Tip:</span> Use the vendor tax ID, invoice
          number, date, purchase order number and line items. Matching is deterministic and rejects
          duplicate files.
        </div>
      </div>
    </Modal>
  );
}

function InvoiceRow({ invoice }: { invoice: Invoice }) {
  return (
    <tr className="group border-b border-slate-100 last:border-0 hover:bg-slate-50/70">
      <td className="whitespace-nowrap px-5 py-3.5">
        <Link to={`/invoices/${invoice.id}`} className="text-xs font-semibold text-navy-900 hover:text-brand-700">
          {invoice.invoice_number}
        </Link>
        <p className="mt-0.5 text-[10px] text-slate-400">{invoice.po_number_raw || "No PO reference"}</p>
      </td>
      <td className="max-w-[220px] px-5 py-3.5">
        <p className="truncate text-xs font-medium text-slate-700">{invoice.vendor.name}</p>
        <p className="mt-0.5 truncate text-[10px] text-slate-400">{invoice.vendor.code}</p>
      </td>
      <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-600">
        {formatDate(invoice.invoice_date)}
      </td>
      <td className="whitespace-nowrap px-5 py-3.5 text-right text-xs font-bold text-navy-900">
        {formatMoney(invoice.total_amount, invoice.currency)}
      </td>
      <td className="whitespace-nowrap px-5 py-3.5">
        <StatusBadge value={invoice.match_status} />
      </td>
      <td className="whitespace-nowrap px-5 py-3.5">
        <StatusBadge value={invoice.status} />
      </td>
      <td className="whitespace-nowrap px-5 py-3.5 text-right">
        <Link
          to={`/invoices/${invoice.id}`}
          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-semibold text-brand-600 hover:bg-brand-50"
        >
          Inspect <Icon name="chevronRight" size={12} />
        </Link>
      </td>
    </tr>
  );
}

export function InvoicesPage() {
  const user = useAuthStore((state) => state.user);
  const [search, setSearch] = useState("");
  const deferredSearch = useDeferredValue(search.trim());
  const [status, setStatus] = useState("");
  const [matchStatus, setMatchStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [uploadOpen, setUploadOpen] = useState(false);

  useEffect(() => {
    setOffset(0);
  }, [deferredSearch, status, matchStatus]);

  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ["invoices", { deferredSearch, status, matchStatus, offset }],
    queryFn: () =>
      invoiceApi.list({
        search: deferredSearch || undefined,
        status: status || undefined,
        match_status: matchStatus || undefined,
        limit: LIMIT,
        offset,
      }),
  });

  return (
    <>
      <PageHeader
        eyebrow="Procure to pay"
        title="Invoices"
        description="Review extracted invoices, matching outcomes and risk indicators."
        actions={
          canManage(user?.role) ? (
            <Button icon="upload" onClick={() => setUploadOpen(true)}>
              Upload invoice
            </Button>
          ) : null
        }
      />

      <div className="card mb-4 flex flex-wrap items-center gap-2 p-3">
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder="Search invoice, vendor or PO…"
          className="w-full sm:w-80"
        />
        <Select
          value={status}
          onChange={(event) => setStatus(event.target.value)}
          aria-label="Filter by invoice status"
          className="w-full sm:w-44"
        >
          <option value="">All invoice statuses</option>
          {["received", "validated", "exception", "matched", "approved", "rejected"].map((value) => (
            <option key={value} value={value}>
              {titleCase(value)}
            </option>
          ))}
        </Select>
        <Select
          value={matchStatus}
          onChange={(event) => setMatchStatus(event.target.value)}
          aria-label="Filter by match status"
          className="w-full sm:w-44"
        >
          <option value="">All match statuses</option>
          {["not_evaluated", "matched", "mismatched", "unmatched"].map((value) => (
            <option key={value} value={value}>
              {titleCase(value)}
            </option>
          ))}
        </Select>
        {isFetching && !isLoading ? (
          <span className="ml-auto flex items-center gap-1.5 text-[11px] text-slate-400">
            <Icon name="refresh" size={12} className="animate-spin" /> Updating
          </span>
        ) : null}
      </div>

      <div className="card overflow-hidden">
        {isLoading ? (
          <TableSkeleton rows={7} columns={6} />
        ) : isError ? (
          <ErrorState message={getErrorMessage(error)} onRetry={() => refetch()} compact />
        ) : (data?.items.length ?? 0) === 0 ? (
          <EmptyState
            icon="invoice"
            title={deferredSearch || status || matchStatus ? "No invoices match these filters" : "No invoices yet"}
            description={
              deferredSearch || status || matchStatus
                ? "Clear one or more filters and try again."
                : "Upload a PDF invoice to extract fields, match a purchase order and run risk rules."
            }
            action={
              !deferredSearch && !status && !matchStatus && canManage(user?.role) ? (
                <Button icon="upload" onClick={() => setUploadOpen(true)}>
                  Upload the first invoice
                </Button>
              ) : undefined
            }
          />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[900px] text-left">
                <thead className="table-head">
                  <tr>
                    <th className="px-5 py-3">Invoice</th>
                    <th className="px-5 py-3">Vendor</th>
                    <th className="px-5 py-3">Date</th>
                    <th className="px-5 py-3 text-right">Total</th>
                    <th className="px-5 py-3">PO match</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {data?.items.map((invoice) => (
                    <InvoiceRow key={invoice.id} invoice={invoice} />
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination total={data?.total ?? 0} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </div>

      <UploadInvoiceModal open={uploadOpen} onClose={() => setUploadOpen(false)} />
    </>
  );
}
