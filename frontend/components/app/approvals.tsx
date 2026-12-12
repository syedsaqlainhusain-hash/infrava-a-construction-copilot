"use client";

import * as React from "react";
import {
  Check,
  X,
  Clock,
  ShieldCheck,
  RefreshCw,
  TriangleAlert,
} from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/input";
import { PageHeader } from "./page-header";
import { useSession } from "./session";
import { useRefreshPending } from "./pending-count";
import { decideApproval, listApprovals, type ApprovalRow } from "@/lib/api";
import { cn } from "@/lib/utils";

/** How the item_type reads, and which tone it wears. Unknown types fall through. */
const KIND = {
  daily_report: { label: "Daily report", tone: "brass" },
  material_variance: { label: "Material variance", tone: "rose" },
  purchase_order: { label: "Purchase order", tone: "rose" },
  letter: { label: "Outgoing letter", tone: "indigo" },
} as const;

function kindOf(itemType: string) {
  return (
    KIND[itemType as keyof typeof KIND] ?? {
      label: itemType.replace(/_/g, " "),
      tone: "neutral" as const,
    }
  );
}

/** "waiting 3 hours" — computed here from the row's timestamp, not guessed. */
function waitingFor(createdAt: string | null): string | null {
  if (!createdAt) return null;
  const then = Date.parse(createdAt);
  if (Number.isNaN(then)) return null;
  const mins = Math.max(0, Math.round((Date.now() - then) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} ${mins === 1 ? "minute" : "minutes"}`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours} ${hours === 1 ? "hour" : "hours"}`;
  const days = Math.round(hours / 24);
  return `${days} ${days === 1 ? "day" : "days"}`;
}

export function Approvals() {
  const { status: sessionStatus } = useSession();
  const refreshPending = useRefreshPending();

  const [rows, setRows] = React.useState<ApprovalRow[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [reload, setReload] = React.useState(0);
  const [open, setOpen] = React.useState<string | null>(null);
  const [note, setNote] = React.useState<Record<string, string>>({});
  const [busy, setBusy] = React.useState<string | null>(null);
  const [decided, setDecided] = React.useState<ApprovalRow[]>([]);

  React.useEffect(() => {
    if (sessionStatus !== "signed-in") return;
    let cancelled = false;
    listApprovals("pending").then((res) => {
      if (cancelled) return;
      if (res.ok) {
        setRows(res.data);
        setError(null);
      } else {
        setError(res.error);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [sessionStatus, reload]);

  // The decision is the backend's to make: the row is removed only once the
  // API has confirmed it, because that same call is what resumes the paused
  // workflow. There is no optimistic update and no undo — a sent report
  // cannot be unsent.
  const decide = async (row: ApprovalRow, approved: boolean) => {
    if (busy) return;
    setBusy(row.id);
    setError(null);
    const res = await decideApproval(row.id, approved, note[row.id]);
    setBusy(null);
    if (!res.ok) {
      setError(res.error);
      return;
    }
    setRows((prev) => (prev ?? []).filter((r) => r.id !== row.id));
    setDecided((prev) => [res.data, ...prev]);
    setNote((prev) => ({ ...prev, [row.id]: "" }));
    setOpen(null);
    refreshPending();
  };

  const pending = rows ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Approval queue"
        lede="Agents draft; people send. Nothing here leaves the company, changes a budget or raises an order until someone signs it off — and it never auto-sends on a timeout."
        actions={
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setReload((n) => n + 1)}
          >
            <RefreshCw />
            Refresh
          </Button>
        }
      />

      <div className="flex items-start gap-3 rounded-xl border border-indigo/25 bg-indigo/[0.07] px-4 py-3 text-[0.8125rem] leading-relaxed text-dim">
        <ShieldCheck className="mt-0.5 size-4 shrink-0 text-indigo-400" />
        <p>
          <span className="text-paper">
            Each decision resumes a paused workflow.
          </span>{" "}
          Approving or sending back continues the LangGraph run from exactly
          where it stopped, under your name. A decision cannot be taken twice.
        </p>
      </div>

      {error ? (
        <div className="flex items-start gap-3 rounded-xl border border-rose/25 bg-rose/[0.07] px-4 py-3 text-[0.8125rem] leading-relaxed text-dim">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-rose-400" />
          <p>{error}</p>
        </div>
      ) : null}

      <div className="flex items-center gap-3">
        <h3 className="font-display text-[0.9375rem] font-semibold text-paper">
          Waiting on you
        </h3>
        {rows ? (
          <Badge tone={pending.length ? "brass" : "teal"}>
            {pending.length}
          </Badge>
        ) : null}
      </div>

      {rows === null ? (
        <Card className="p-10 text-center">
          <p className="text-[0.875rem] text-faint">Loading the queue…</p>
        </Card>
      ) : pending.length === 0 ? (
        <Card className="p-10 text-center">
          <p className="text-[0.875rem] text-dim">The queue is clear.</p>
        </Card>
      ) : (
        <div className="space-y-3">
          {pending.map((a) => (
            <ApprovalCard
              key={a.id}
              approval={a}
              expanded={open === a.id}
              busy={busy === a.id}
              onToggle={() => setOpen(open === a.id ? null : a.id)}
              note={note[a.id] ?? ""}
              onNote={(v) => setNote((p) => ({ ...p, [a.id]: v }))}
              onDecide={(approved) => decide(a, approved)}
            />
          ))}
        </div>
      )}

      {decided.length ? (
        <section className="space-y-3 pt-4">
          <h3 className="font-display text-[0.9375rem] font-semibold text-paper">
            Decided in this session
          </h3>
          {decided.map((a) => (
            <Card key={a.id} className="flex flex-wrap items-center gap-3 p-4">
              <span
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[0.6875rem]",
                  a.status === "approved"
                    ? "border-teal/25 bg-teal/10 text-teal-400"
                    : "border-rose/25 bg-rose/10 text-rose-400",
                )}
              >
                {a.status === "approved" ? (
                  <Check className="size-3" />
                ) : (
                  <X className="size-3" />
                )}
                {a.status === "approved" ? "Approved" : "Sent back"}
              </span>
              <span className="min-w-0 flex-1 truncate text-[0.8125rem] text-dim">
                {a.title}
              </span>
              {a.comment ? (
                <span className="text-[0.75rem] text-faint">“{a.comment}”</span>
              ) : null}
            </Card>
          ))}
        </section>
      ) : null}
    </div>
  );
}

function ApprovalCard({
  approval,
  expanded,
  busy,
  onToggle,
  note,
  onNote,
  onDecide,
}: {
  approval: ApprovalRow;
  expanded: boolean;
  busy: boolean;
  onToggle: () => void;
  note: string;
  onNote: (v: string) => void;
  onDecide: (approved: boolean) => void;
}) {
  const k = kindOf(approval.item_type);
  const waiting = waitingFor(approval.created_at);

  return (
    <Card
      className={cn(
        "transition-colors duration-300",
        expanded ? "border-brass/25" : "hover:border-line",
      )}
    >
      <button
        onClick={onToggle}
        aria-expanded={expanded}
        className="focus-ring flex w-full items-start gap-4 p-5 text-left"
      >
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={k.tone}>{k.label}</Badge>
          </div>
          <h4 className="mt-2.5 font-display text-[1.0625rem] font-semibold text-paper">
            {approval.title}
          </h4>
          <p className="mt-1.5 text-[0.875rem] leading-relaxed whitespace-pre-line text-dim">
            {approval.detail}
          </p>
          {waiting ? (
            <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[0.75rem] text-faint">
              <span className="inline-flex items-center gap-1.5">
                <Clock className="size-3" />
                waiting {waiting}
              </span>
            </div>
          ) : null}
        </div>
      </button>

      {expanded ? (
        <CardContent className="border-t border-line-soft pt-4">
          <label
            htmlFor={`note-${approval.id}`}
            className="text-[0.6875rem] font-medium tracking-[0.09em] text-faint uppercase"
          >
            Note for the agent (optional)
          </label>
          <Textarea
            id={`note-${approval.id}`}
            value={note}
            onChange={(e) => onNote(e.target.value)}
            placeholder="e.g. brickwork figure is wrong — supervisor measured 28 m³, not 24"
            className="mt-2"
          />
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <Button size="sm" disabled={busy} onClick={() => onDecide(true)}>
              <Check />
              {busy ? "Sending…" : "Approve and send"}
            </Button>
            <Button
              size="sm"
              variant="danger"
              disabled={busy}
              onClick={() => onDecide(false)}
            >
              <X />
              Send back for changes
            </Button>
            <span className="ml-auto text-[0.75rem] text-faint">
              Approving resumes the workflow; sending back returns it to the
              agent with your note.
            </span>
          </div>
        </CardContent>
      ) : null}
    </Card>
  );
}
