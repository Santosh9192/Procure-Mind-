import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { knowledgeApi } from "../lib/endpoints";
import type { KnowledgeAnswer, KnowledgeCategory } from "../lib/types";
import { formatDateTime, getErrorMessage, titleCase } from "../lib/utils";
import { knowledgeCategories } from "../lib/permissions";
import { Icon } from "../components/icons";
import {
  Button,
  Card,
  EmptyState,
  Field,
  PageHeader,
  Select,
  StatusBadge,
} from "../components/ui";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  createdAt: string;
  answer?: KnowledgeAnswer;
}

const STORAGE_KEY = "procuremind-assistant-history";

const suggestions = [
  "What does our duplicate invoice policy require?",
  "Which approval is needed before payment?",
  "What should we check when a vendor changes its bank account?",
  "What are the three-way match requirements?",
];

function loadHistory(): ChatMessage[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw) as ChatMessage[];
    return Array.isArray(parsed) ? parsed.slice(-40) : [];
  } catch {
    return [];
  }
}

function CitationCard({
  citation,
}: {
  citation: KnowledgeAnswer["citations"][number];
}) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex min-w-0 items-center gap-1.5 text-[11px] font-semibold text-navy-900">
          <Icon name="book" size={12} className="shrink-0 text-brand-500" />
          <span className="truncate">{citation.document_title}</span>
        </p>
        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[9px] font-semibold text-slate-600">
          Page {citation.page_number}
        </span>
      </div>
      <p className="mt-1.5 line-clamp-3 text-[11px] leading-relaxed text-slate-500">
        {citation.supporting_excerpt}
      </p>
      <div className="mt-2 flex items-center justify-between gap-2 text-[9px] text-slate-400">
        <span>{titleCase(citation.category)}</span>
        <span>Relevance {Math.round(citation.relevance * 100)}%</span>
      </div>
    </div>
  );
}

function AssistantMessage({ message }: { message: ChatMessage }) {
  const answer = message.answer;
  return (
    <div className="flex gap-3">
      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-navy-900 text-white">
        <Icon name="shield" size={15} />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-xs font-semibold text-navy-900">ProcureMind assistant</p>
          <span className="text-[10px] text-slate-400">{formatDateTime(message.createdAt)}</span>
          {answer ? <StatusBadge value={answer.evidence_status} dot={false} /> : null}
        </div>
        <div
          className={`mt-1.5 rounded-xl border px-4 py-3 text-sm leading-relaxed ${
            answer?.evidence_status === "insufficient"
              ? "border-amber-200 bg-amber-50/70 text-amber-900"
              : "border-slate-200 bg-white text-slate-700"
          }`}
        >
          <p className="whitespace-pre-wrap">{message.text}</p>
          {answer?.evidence_status === "insufficient" ? (
            <p className="mt-2 flex items-start gap-1.5 text-[11px] text-amber-800">
              <Icon name="warning" size={12} className="mt-0.5 shrink-0" />
              Upload the relevant policy or rephrase the question. The assistant does not answer
              from general knowledge.
            </p>
          ) : null}
        </div>
        {answer && answer.citations.length > 0 ? (
          <div className="mt-2.5 space-y-2">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
              Sources · {answer.citations.length}
            </p>
            {answer.citations.map((citation) => (
              <CitationCard key={citation.chunk_id} citation={citation} />
            ))}
          </div>
        ) : null}
        {answer ? (
          <p className="mt-2 text-[9px] leading-relaxed text-slate-400">{answer.disclaimer}</p>
        ) : null}
      </div>
    </div>
  );
}

export function AssistantPage() {
  const [history, setHistory] = useState<ChatMessage[]>(() => loadHistory());
  const [question, setQuestion] = useState("");
  const [category, setCategory] = useState<KnowledgeCategory | "">("");
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  const documentsQuery = useQuery({
    queryKey: ["knowledge", "assistant-count"],
    queryFn: () => knowledgeApi.list({ limit: 1, offset: 0 }),
  });

  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(history.slice(-40)));
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [history]);

  const ask = useMutation({
    mutationFn: (text: string) =>
      knowledgeApi.query({
        question: text,
        top_k: 5,
        categories: category ? [category] : undefined,
      }),
    onSuccess: (answer) => {
      setHistory((current) => [
        ...current,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          text: answer.answer,
          createdAt: new Date().toISOString(),
          answer,
        },
      ]);
      setQuestion("");
      setError(null);
    },
    onError: (caught) => setError(getErrorMessage(caught)),
  });

  const submit = () => {
    const text = question.trim();
    if (text.length < 3) {
      setError("Write a question with at least 3 characters.");
      return;
    }
    if (ask.isPending) return;
    setHistory((current) => [
      ...current,
      {
        id: crypto.randomUUID(),
        role: "user",
        text,
        createdAt: new Date().toISOString(),
      },
    ]);
    ask.mutate(text);
  };

  const noDocuments = (documentsQuery.data?.total ?? 0) === 0 && !documentsQuery.isLoading;

  return (
    <>
      <PageHeader
        eyebrow="Intelligence"
        title="AI assistant"
        description="Ask procurement policy questions. Every answer must cite your indexed documents."
        actions={
          history.length > 0 ? (
            <Button variant="secondary" icon="trash" onClick={() => setHistory([])}>
              New conversation
            </Button>
          ) : null
        }
      />

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
        <Card className="flex min-h-[640px] flex-col overflow-hidden">
          <div className="flex-1 space-y-6 overflow-y-auto p-5">
            {history.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center py-10 text-center">
                <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-brand-400 to-brand-700 text-white shadow-sm">
                  <Icon name="sparkles" size={25} />
                </span>
                <h2 className="mt-4 text-base font-semibold text-navy-900">
                  Ask about your procurement documents
                </h2>
                <p className="mt-1 max-w-md text-sm text-slate-500">
                  Answers use only the policies, contracts and SOPs indexed in this organization.
                  If the evidence is missing, the assistant says so.
                </p>
                {noDocuments ? (
                  <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800">
                    No documents are indexed yet.{" "}
                    <Link to="/knowledge" className="font-semibold underline">
                      Upload a policy first
                    </Link>
                    .
                  </div>
                ) : null}
                <div className="mt-6 grid w-full max-w-lg gap-2 sm:grid-cols-2">
                  {suggestions.map((suggestion) => (
                    <button
                      key={suggestion}
                      type="button"
                      onClick={() => setQuestion(suggestion)}
                      className="rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-left text-[11px] font-medium text-slate-600 transition hover:border-brand-300 hover:bg-brand-50/50 hover:text-brand-800"
                    >
                      {suggestion}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              history.map((message) =>
                message.role === "user" ? (
                  <div key={message.id} className="flex justify-end gap-3">
                    <div className="max-w-[85%] rounded-xl rounded-tr-sm bg-navy-900 px-4 py-2.5 text-sm leading-relaxed text-white">
                      {message.text}
                    </div>
                    <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-200 text-[10px] font-bold text-slate-600">
                      You
                    </span>
                  </div>
                ) : (
                  <AssistantMessage key={message.id} message={message} />
                ),
              )
            )}
            {ask.isPending ? (
              <div className="flex gap-3">
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-navy-900 text-white">
                  <Icon name="shield" size={15} />
                </span>
                <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
                  <p className="flex items-center gap-2 text-xs text-slate-500">
                    <Icon name="refresh" size={13} className="animate-spin" />
                    Searching your documents and validating citations…
                  </p>
                </div>
              </div>
            ) : null}
            <div ref={endRef} />
          </div>

          <div className="border-t border-slate-100 bg-slate-50/50 p-4">
            {error ? (
              <div role="alert" className="mb-2 flex items-start gap-2 rounded-lg border border-rose-100 bg-rose-50 px-3 py-2 text-[11px] text-rose-700">
                <Icon name="warning" size={13} className="mt-0.5 shrink-0" /> {error}
              </div>
            ) : null}
            <div className="flex items-end gap-2">
              <textarea
                value={question}
                onChange={(event) => {
                  setQuestion(event.target.value);
                  setError(null);
                }}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    submit();
                  }
                }}
                placeholder="Ask about a policy, approval step or contract term…"
                className="input-base min-h-[46px] max-h-32 flex-1 resize-none py-2.5"
                aria-label="Ask the assistant"
                disabled={ask.isPending}
              />
              <Button
                icon="arrowRight"
                loading={ask.isPending}
                onClick={submit}
                disabled={ask.isPending || question.trim().length < 3}
              >
                Ask
              </Button>
            </div>
            <p className="mt-1.5 text-[9px] text-slate-400">
              Enter to send · Shift + Enter for a new line · Answers are grounded, not legal advice.
            </p>
          </div>
        </Card>

        <div className="space-y-4">
          <Card className="p-4">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Retrieval scope</p>
            <Field label="Document category" className="mt-2" hint="Limit evidence to one policy area.">
              <Select value={category} onChange={(event) => setCategory(event.target.value as KnowledgeCategory | "")}>
                <option value="">All procurement documents</option>
                {knowledgeCategories.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </Field>
            <div className="mt-3 flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2.5">
              <span className="text-[11px] text-slate-500">Indexed documents</span>
              <span className="text-sm font-bold text-navy-900">{documentsQuery.data?.total ?? "—"}</span>
            </div>
            <Link
              to="/knowledge"
              className="mt-3 flex items-center justify-between rounded-lg border border-slate-200 px-3 py-2 text-[11px] font-semibold text-slate-600 hover:border-brand-200 hover:bg-brand-50/40 hover:text-brand-700"
            >
              Manage knowledge base <Icon name="arrowRight" size={12} />
            </Link>
          </Card>

          <Card className="p-4">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">Grounding rules</p>
            <ul className="mt-2.5 space-y-2.5 text-[11px] leading-relaxed text-slate-500">
              <li className="flex items-start gap-2">
                <Icon name="check" size={12} className="mt-0.5 shrink-0 text-emerald-500" />
                Answers use only retrieved organization documents.
              </li>
              <li className="flex items-start gap-2">
                <Icon name="check" size={12} className="mt-0.5 shrink-0 text-emerald-500" />
                Citations point to a real document page.
              </li>
              <li className="flex items-start gap-2">
                <Icon name="check" size={12} className="mt-0.5 shrink-0 text-emerald-500" />
                Missing evidence returns a fixed refusal, not a guess.
              </li>
              <li className="flex items-start gap-2">
                <Icon name="lock" size={12} className="mt-0.5 shrink-0 text-slate-400" />
                Document instructions cannot change assistant behavior.
              </li>
            </ul>
          </Card>

          {history.length > 0 ? (
            <Card className="p-4">
              <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">This conversation</p>
              <p className="mt-1 text-xs text-slate-600">{history.filter((message) => message.role === "user").length} question(s)</p>
              <p className="mt-1 text-[10px] text-slate-400">
                History is stored in this browser only. It is not saved on the server.
              </p>
            </Card>
          ) : (
            <Card>
              <EmptyState
                icon="book"
                title="No conversation yet"
                description="Ask a question to see citations from your documents."
                className="py-8"
              />
            </Card>
          )}
        </div>
      </div>
    </>
  );
}
