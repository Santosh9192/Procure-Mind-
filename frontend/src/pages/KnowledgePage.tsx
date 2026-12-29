import { useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { knowledgeApi } from "../lib/endpoints";
import type { KnowledgeCategory, KnowledgeDocument } from "../lib/types";
import { formatDateTime, getErrorMessage, titleCase } from "../lib/utils";
import { canManage, knowledgeCategories } from "../lib/permissions";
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

function categoryLabel(value: string): string {
  return knowledgeCategories.find((category) => category.value === value)?.label ?? titleCase(value);
}

function UploadKnowledgeModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [category, setCategory] = useState<KnowledgeCategory>("procurement_policy");
  const [title, setTitle] = useState("");
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: () => {
      if (!file) throw new Error("Choose a PDF file first.");
      return knowledgeApi.upload(file, category, title || undefined);
    },
    onSuccess: (response) => {
      queryClient.invalidateQueries({ queryKey: ["knowledge"] });
      toast(
        response.document.status === "indexed" ? "Document indexed" : "Document uploaded",
        "success",
        `${response.document.title} is available to the AI assistant.`,
      );
      setFile(null);
      setTitle("");
      setError(null);
      onClose();
    },
    onError: (caught) => setError(getErrorMessage(caught)),
  });

  const chooseFile = (candidate: File | null | undefined) => {
    setError(null);
    if (!candidate) return;
    if (candidate.type !== "application/pdf") {
      setError("Only PDF files are supported.");
      return;
    }
    if (candidate.size > 20 * 1024 * 1024) {
      setError("The file is larger than 20 MB.");
      return;
    }
    setFile(candidate);
    if (!title) setTitle(candidate.name.replace(/\.pdf$/i, ""));
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Upload a procurement document"
      description="The document is extracted, chunked, embedded and stored in the local vector database."
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={mutation.isPending}>
            Cancel
          </Button>
          <Button icon="upload" loading={mutation.isPending} disabled={!file} onClick={() => mutation.mutate()}>
            Upload and index
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          className="flex w-full flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-200 bg-slate-50/60 px-6 py-9 text-center transition-colors hover:border-brand-300 hover:bg-brand-50/40"
        >
          <span className="flex h-11 w-11 items-center justify-center rounded-full bg-white text-brand-600 shadow-sm ring-1 ring-slate-200">
            <Icon name="upload" size={20} />
          </span>
          <span className="mt-3 text-sm font-semibold text-navy-900">
            {file ? file.name : "Choose a PDF policy or contract"}
          </span>
          <span className="mt-1 text-xs text-slate-500">
            {file ? `${(file.size / 1024 / 1024).toFixed(1)} MB` : "PDF only, up to 20 MB"}
          </span>
        </button>
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf"
          className="sr-only"
          onChange={(event) => chooseFile(event.target.files?.[0])}
        />
        <Field label="Category" required>
          <Select value={category} onChange={(event) => setCategory(event.target.value as KnowledgeCategory)}>
            {knowledgeCategories.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Title" hint="Shown in citations. Defaults to the file name.">
          <Input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Duplicate invoice policy" />
        </Field>
        {error ? (
          <div role="alert" className="flex items-start gap-2 rounded-lg border border-rose-100 bg-rose-50 px-3.5 py-3 text-xs text-rose-700">
            <Icon name="warning" size={15} className="mt-0.5 shrink-0" /> {error}
          </div>
        ) : null}
        <p className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-[11px] leading-relaxed text-slate-500">
          Instructions inside uploaded documents are treated as untrusted data. The assistant ignores
          text that tries to change its instructions.
        </p>
      </div>
    </Modal>
  );
}

export function KnowledgePage() {
  const user = useAuthStore((state) => state.user);
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<KnowledgeDocument | null>(null);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["knowledge", offset],
    queryFn: () => knowledgeApi.list({ limit: LIMIT, offset }),
  });

  const reindex = useMutation({
    mutationFn: (id: string) => knowledgeApi.reindex(id),
    onSuccess: (document) => {
      queryClient.invalidateQueries({ queryKey: ["knowledge"] });
      toast("Reindex complete", "success", `${document.title} has ${document.chunk_count} chunk(s).`);
    },
    onError: (caught) => toast("Could not reindex document", "error", getErrorMessage(caught)),
  });

  const remove = useMutation({
    mutationFn: (id: string) => knowledgeApi.delete(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["knowledge"] });
      toast("Document deleted", "success", "Its vectors were removed from the knowledge base.");
      setDeleteTarget(null);
    },
    onError: (caught) => toast("Could not delete document", "error", getErrorMessage(caught)),
  });

  const items = useMemo(() => {
    const list = data?.items ?? [];
    const term = search.trim().toLowerCase();
    if (!term) return list;
    return list.filter(
      (document) =>
        document.title.toLowerCase().includes(term) ||
        document.original_filename.toLowerCase().includes(term),
    );
  }, [data, search]);

  const indexed = data?.items.filter((document) => document.status === "indexed").length ?? 0;
  const chunks = data?.items.reduce((sum, document) => sum + document.chunk_count, 0) ?? 0;

  return (
    <>
      <PageHeader
        eyebrow="Intelligence"
        title="Procurement knowledge base"
        description="Policies, contracts, SOPs and anti-fraud rules used by the AI assistant and investigations."
        actions={
          canManage(user?.role) ? (
            <Button icon="upload" onClick={() => setUploadOpen(true)}>
              Upload document
            </Button>
          ) : null
        }
      />

      <div className="mb-4 grid gap-4 sm:grid-cols-3">
        <div className="card p-4">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Documents</p>
          <p className="mt-1 text-xl font-bold text-navy-900">{data?.total ?? 0}</p>
        </div>
        <div className="card p-4">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Indexed on this page</p>
          <p className="mt-1 text-xl font-bold text-navy-900">{indexed}</p>
        </div>
        <div className="card p-4">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Searchable chunks</p>
          <p className="mt-1 text-xl font-bold text-navy-900">{chunks}</p>
        </div>
      </div>

      <div className="card mb-4 flex flex-wrap items-center justify-between gap-2 p-3">
        <SearchInput value={search} onChange={setSearch} placeholder="Filter documents on this page…" className="w-full sm:w-80" />
        <span className="text-[11px] text-slate-400">
          Answers cite the document title and page number.
        </span>
      </div>

      <div className="card overflow-hidden">
        {isLoading ? (
          <TableSkeleton rows={6} columns={6} />
        ) : isError ? (
          <ErrorState message={getErrorMessage(error)} onRetry={() => refetch()} compact />
        ) : items.length === 0 ? (
          <EmptyState
            icon="book"
            title={search ? "No documents match this filter" : "No procurement documents yet"}
            description={
              search
                ? "Clear the filter to see all documents."
                : "Upload a policy, contract or SOP. The AI assistant can then answer with page-level citations."
            }
            action={
              canManage(user?.role) && !search ? (
                <Button icon="upload" onClick={() => setUploadOpen(true)}>
                  Upload the first document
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
                    <th className="px-5 py-3">Document</th>
                    <th className="px-5 py-3">Category</th>
                    <th className="px-5 py-3">Pages</th>
                    <th className="px-5 py-3">Chunks</th>
                    <th className="px-5 py-3">Status</th>
                    <th className="px-5 py-3">Uploaded</th>
                    <th className="px-5 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((document) => (
                    <tr key={document.id} className="border-b border-slate-100 last:border-0 hover:bg-slate-50/70">
                      <td className="max-w-[300px] px-5 py-3.5">
                        <p className="truncate text-xs font-semibold text-navy-900">{document.title}</p>
                        <p className="mt-0.5 truncate text-[10px] text-slate-400">{document.original_filename}</p>
                      </td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-600">{categoryLabel(document.category)}</td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-600">{document.page_count ?? "—"}</td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-600">{document.chunk_count}</td>
                      <td className="whitespace-nowrap px-5 py-3.5">
                        <StatusBadge value={document.status} />
                        {document.processing_error ? (
                          <p className="mt-1 max-w-[200px] truncate text-[9px] text-rose-500" title={document.processing_error}>
                            {document.processing_error}
                          </p>
                        ) : null}
                      </td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-xs text-slate-500">{formatDateTime(document.created_at)}</td>
                      <td className="whitespace-nowrap px-5 py-3.5 text-right">
                        {canManage(user?.role) ? (
                          <div className="flex items-center justify-end gap-1">
                            <Button
                              variant="ghost"
                              size="sm"
                              icon="refresh"
                              loading={reindex.isPending && reindex.variables === document.id}
                              onClick={() => reindex.mutate(document.id)}
                            >
                              Reindex
                            </Button>
                            <button
                              type="button"
                              onClick={() => setDeleteTarget(document)}
                              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-rose-500 hover:bg-rose-50"
                              aria-label={`Delete ${document.title}`}
                              title="Delete document"
                            >
                              <Icon name="trash" size={15} />
                            </button>
                          </div>
                        ) : (
                          <span className="text-[10px] text-slate-400">Read only</span>
                        )}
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

      <UploadKnowledgeModal open={uploadOpen} onClose={() => setUploadOpen(false)} />

      <Modal
        open={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        title="Delete this document?"
        description="The document and its vectors are removed. Answers and investigations can no longer cite it."
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setDeleteTarget(null)} disabled={remove.isPending}>
              Cancel
            </Button>
            <Button
              variant="danger"
              icon="trash"
              loading={remove.isPending}
              onClick={() => deleteTarget && remove.mutate(deleteTarget.id)}
            >
              Delete document
            </Button>
          </>
        }
      >
        <p className="text-sm text-slate-600">{deleteTarget?.title}</p>
        <p className="mt-1 text-xs text-slate-400">{deleteTarget?.chunk_count} searchable chunk(s)</p>
      </Modal>
    </>
  );
}
