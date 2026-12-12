"use client";

import * as React from "react";
import {
  FileText,
  Ruler,
  Table,
  FileSignature,
  Mail,
  NotebookPen,
  File as FileIcon,
  Quote,
  Search,
  UploadCloud,
  BadgeCheck,
  SearchX,
  TriangleAlert,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { PageHeader } from "./page-header";
import { useSession } from "./session";
import {
  ask,
  listDocuments,
  uploadDocument,
  type AskOut,
  type DocumentRow,
} from "@/lib/api";
import { cn } from "@/lib/utils";

/** The doc_type values the backend accepts, in the order they are offered. */
const DOC_TYPES = [
  { id: "drawing", label: "Drawing", icon: Ruler, tone: "indigo" },
  { id: "spec", label: "Specification", icon: FileText, tone: "teal" },
  { id: "boq", label: "BOQ", icon: Table, tone: "brass" },
  { id: "contract", label: "Contract", icon: FileSignature, tone: "neutral" },
  { id: "mom", label: "Minutes", icon: NotebookPen, tone: "neutral" },
  { id: "letter", label: "Letter", icon: Mail, tone: "neutral" },
  { id: "other", label: "Other", icon: FileIcon, tone: "neutral" },
] as const;

type Tone = (typeof DOC_TYPES)[number]["tone"];

function kind(docType: string) {
  return (
    DOC_TYPES.find((t) => t.id === docType) ?? DOC_TYPES[DOC_TYPES.length - 1]
  );
}

export function Documents() {
  const { project } = useSession();
  // The loaded list remembers which project it is for, so switching project
  // reads as "loading" without an effect having to reset state synchronously.
  const [loaded, setLoaded] = React.useState<{
    projectId: string;
    rows: DocumentRow[] | null;
    error: string | null;
  } | null>(null);
  const [reload, setReload] = React.useState(0);

  const [query, setQuery] = React.useState("");
  const [asking, setAsking] = React.useState(false);
  const [answer, setAnswer] = React.useState<{
    question: string;
    result: AskOut;
  } | null>(null);
  const [askError, setAskError] = React.useState<string | null>(null);

  const projectId = project?.id ?? null;

  React.useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    listDocuments(projectId).then((res) => {
      if (cancelled) return;
      setLoaded({
        projectId,
        rows: res.ok ? res.data : null,
        error: res.ok ? null : res.error,
      });
    });
    return () => {
      cancelled = true;
    };
  }, [projectId, reload]);

  const current = loaded && loaded.projectId === projectId ? loaded : null;
  const docs = current?.rows ?? null;
  const docsError = current?.error ?? null;

  // A new question clears the previous answer rather than leaving it on screen
  // under a new heading — a stale cited answer is worse than none.
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const question = query.trim();
    if (!projectId || question.length < 3 || asking) return;
    setAsking(true);
    setAnswer(null);
    setAskError(null);
    const res = await ask(projectId, question);
    if (res.ok) setAnswer({ question, result: res.data });
    else setAskError(res.error);
    setAsking(false);
  };

  const totalChunks = docs?.reduce((n, d) => n + d.chunks, 0) ?? 0;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Document intelligence"
        lede="Ask anything about this project's drawings, specifications, BOQ and contract. Every answer names the document, revision, page and clause — and if nothing in the set supports it, the agent says “not found” rather than guessing."
        actions={
          projectId ? (
            <UploadButton
              projectId={projectId}
              onUploaded={() => setReload((n) => n + 1)}
            />
          ) : null
        }
      />

      <form
        onSubmit={submit}
        className="surface-card flex items-center gap-2 rounded-2xl p-2"
      >
        <Search className="ml-2 size-4 shrink-0 text-faint" />
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="What is the clear cover for columns?"
          aria-label="Ask about the project documents"
          className="h-10 border-transparent bg-transparent focus-visible:border-transparent"
        />
        <Button
          type="submit"
          size="sm"
          className="shrink-0"
          disabled={!projectId || query.trim().length < 3 || asking}
        >
          {asking ? "Asking…" : "Ask"}
        </Button>
      </form>

      {asking ? (
        <Card className="p-6">
          <p className="text-[0.875rem] text-faint">
            Retrieving from this project&apos;s documents, then checking every
            citation…
          </p>
        </Card>
      ) : null}

      {askError ? (
        <Card className="flex items-start gap-3 p-5">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-rose-400" />
          <p className="text-[0.875rem] leading-relaxed text-dim">
            <span className="text-paper">
              The question could not be answered.
            </span>{" "}
            {askError}
          </p>
        </Card>
      ) : null}

      {answer ? (
        <AnswerCard question={answer.question} result={answer.result} />
      ) : null}

      <div>
        <div className="flex items-center justify-between gap-3 pb-3">
          <h3 className="font-display text-[0.9375rem] font-semibold text-paper">
            Indexed for {project?.name ?? "this project"}
          </h3>
          {docs ? (
            <span className="tabular text-[0.75rem] text-faint">
              {docs.length} {docs.length === 1 ? "document" : "documents"} ·{" "}
              {totalChunks.toLocaleString("en-IN")}{" "}
              {totalChunks === 1 ? "chunk" : "chunks"}
            </span>
          ) : null}
        </div>

        {docsError ? (
          <Card className="p-6">
            <p className="text-[0.875rem] text-dim">
              Could not load the documents: {docsError}
            </p>
          </Card>
        ) : docs === null ? (
          <Card className="p-6">
            <p className="text-[0.875rem] text-faint">Loading documents…</p>
          </Card>
        ) : docs.length === 0 ? (
          <Card className="p-10 text-center">
            <p className="text-[0.875rem] text-dim">
              Nothing indexed yet. Upload a drawing, specification, BOQ or
              contract and it becomes answerable straight away.
            </p>
          </Card>
        ) : (
          <div className="grid gap-2.5 sm:grid-cols-2">
            {docs.map((d) => {
              const k = kind(d.doc_type);
              return (
                <div
                  key={d.id}
                  className="surface-card flex items-start gap-3.5 rounded-2xl p-4 text-left"
                >
                  <span className="grid size-10 shrink-0 place-items-center rounded-xl border border-line-soft bg-ink-900/70">
                    <k.icon className="size-[1.0625rem] text-brass-300" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-2">
                      <Badge tone={k.tone as Tone}>{k.label}</Badge>
                      {d.discipline ? (
                        <span className="text-[0.6875rem] text-faint">
                          {d.discipline}
                        </span>
                      ) : null}
                    </span>
                    <span className="mt-2 block truncate text-[0.875rem] font-medium text-paper">
                      {d.title}
                    </span>
                    <span className="tabular mt-0.5 block text-[0.75rem] text-faint">
                      {d.chunks.toLocaleString("en-IN")}{" "}
                      {d.chunks === 1 ? "chunk" : "chunks"} indexed
                    </span>
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

function AnswerCard({
  question,
  result,
}: {
  question: string;
  result: AskOut;
}) {
  if (!result.found) {
    return (
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="neutral">
              <SearchX />
              Not found
            </Badge>
            <span className="text-[0.6875rem] text-faint">
              nothing in the indexed set supports an answer
            </span>
          </div>
          <CardTitle className="mt-3 text-base">{question}</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-[0.9375rem] leading-relaxed text-dim">
            {result.answer}
          </p>
          <p className="mt-4 border-t border-line-soft pt-4 text-[0.75rem] leading-relaxed text-faint">
            The agent is built to refuse rather than guess. Either the document
            is not uploaded, or it is and the wording did not match — try the
            clause number or the drawing reference.
          </p>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="teal">
            <BadgeCheck />
            Citations verified
          </Badge>
          <span className="text-[0.6875rem] text-faint">
            each cited chunk was checked against the retrieved set
          </span>
        </div>
        <CardTitle className="mt-3 text-base">{question}</CardTitle>
      </CardHeader>

      <CardContent>
        <p className="text-[0.9375rem] leading-relaxed whitespace-pre-line text-dim">
          {result.answer}
        </p>

        {result.citations.length ? (
          <div className="mt-5 space-y-2 border-t border-line-soft pt-4">
            <h4 className="text-[0.6875rem] font-medium tracking-[0.09em] text-faint uppercase">
              Sources
            </h4>
            {result.citations.map((c, i) => (
              <div
                key={`${c.document}-${c.page}-${c.clause}-${i}`}
                className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border border-line-soft bg-ink-900/50 px-3.5 py-2.5"
              >
                <Quote className="size-3.5 shrink-0 text-brass-300" />
                <span className="text-[0.8125rem] text-paper">
                  {c.document}
                </span>
                <span className="tabular text-[0.75rem] text-faint">
                  {[
                    c.revision,
                    c.page !== null ? `page ${c.page}` : null,
                    c.clause ? `cl. ${c.clause}` : null,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </div>
            ))}
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

function UploadButton({
  projectId,
  onUploaded,
}: {
  projectId: string;
  onUploaded: () => void;
}) {
  const [open, setOpen] = React.useState(false);
  const [file, setFile] = React.useState<File | null>(null);
  const [docType, setDocType] = React.useState<string>("spec");
  const [title, setTitle] = React.useState("");
  const [revision, setRevision] = React.useState("");
  const [discipline, setDiscipline] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [note, setNote] = React.useState<{ ok: boolean; text: string } | null>(
    null,
  );

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file || busy) return;
    setBusy(true);
    setNote(null);
    const res = await uploadDocument(projectId, file, {
      doc_type: docType,
      title: title.trim() || undefined,
      revision: revision.trim() || undefined,
      discipline: discipline.trim() || undefined,
    });
    setBusy(false);
    if (res.ok) {
      setNote({ ok: true, text: res.data.message });
      setFile(null);
      setTitle("");
      setRevision("");
      setDiscipline("");
      onUploaded();
    } else {
      setNote({ ok: false, text: res.error });
    }
  };

  if (!open) {
    return (
      <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
        <UploadCloud />
        Upload
      </Button>
    );
  }

  return (
    <form
      onSubmit={send}
      className="surface-card w-full max-w-md space-y-3 rounded-2xl p-4"
    >
      <div className="flex items-center justify-between gap-3">
        <h4 className="font-display text-[0.875rem] font-semibold text-paper">
          Upload a document
        </h4>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => setOpen(false)}
        >
          Close
        </Button>
      </div>

      <div>
        <Label htmlFor="doc-file">File (PDF, XLSX or text)</Label>
        <input
          id="doc-file"
          type="file"
          accept=".pdf,.xlsx,.xlsm,.txt,.md"
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          className="focus-ring mt-1.5 w-full rounded-xl border border-line-soft bg-ink-900/70 p-2 text-[0.8125rem] text-dim file:mr-3 file:rounded-lg file:border-0 file:bg-surface-3 file:px-3 file:py-1.5 file:text-[0.75rem] file:text-paper"
        />
      </div>

      <div>
        <Label htmlFor="doc-type">Type</Label>
        <select
          id="doc-type"
          value={docType}
          onChange={(e) => setDocType(e.target.value)}
          className="focus-ring mt-1.5 h-10 w-full rounded-xl border border-line-soft bg-ink-900/70 px-3 text-sm text-paper"
        >
          {DOC_TYPES.map((t) => (
            <option key={t.id} value={t.id}>
              {t.label}
            </option>
          ))}
        </select>
        <p className="mt-1.5 text-[0.6875rem] leading-relaxed text-faint">
          Specifications, contracts and minutes are split by clause; drawings
          and BOQ sheets by sheet. The type decides how it is chunked, so it
          decides how it can be cited.
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <Label htmlFor="doc-revision">Revision</Label>
          <Input
            id="doc-revision"
            value={revision}
            onChange={(e) => setRevision(e.target.value)}
            placeholder="Rev C"
            className="mt-1.5"
          />
        </div>
        <div>
          <Label htmlFor="doc-discipline">Discipline</Label>
          <Input
            id="doc-discipline"
            value={discipline}
            onChange={(e) => setDiscipline(e.target.value)}
            placeholder="Structural"
            className="mt-1.5"
          />
        </div>
      </div>

      <div>
        <Label htmlFor="doc-title">Title (defaults to the file name)</Label>
        <Input
          id="doc-title"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="Structural specification — Tower B"
          className="mt-1.5"
        />
      </div>

      {note ? (
        <p
          role="status"
          className={cn(
            "text-[0.8125rem] leading-relaxed",
            note.ok ? "text-teal-400" : "text-rose-400",
          )}
        >
          {note.text}
        </p>
      ) : null}

      <Button
        type="submit"
        size="sm"
        disabled={!file || busy}
        className="w-full"
      >
        <UploadCloud />
        {busy ? "Indexing…" : "Upload and index"}
      </Button>
    </form>
  );
}
