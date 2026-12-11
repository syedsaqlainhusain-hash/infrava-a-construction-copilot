"use client";

import * as React from "react";
import { Check, X, Clock, ShieldCheck, Undo2 } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/input";
import { PageHeader } from "./page-header";
import { DEMO_APPROVALS, type Approval } from "@/lib/demo";
import { cn } from "@/lib/utils";

type Decision = "approved" | "rejected";

const SEVERITY = {
  routine: { tone: "neutral", word: "Routine" },
  attention: { tone: "brass", word: "Needs attention" },
  urgent: { tone: "rose", word: "Urgent" },
} as const;

export function Approvals() {
  const [decisions, setDecisions] = React.useState<Record<string, Decision>>({});
  const [note, setNote] = React.useState<Record<string, string>>({});
  const [open, setOpen] = React.useState<string | null>(DEMO_APPROVALS[0].id);

  const pending = DEMO_APPROVALS.filter((a) => !decisions[a.id]);
  const decided = DEMO_APPROVALS.filter((a) => decisions[a.id]);

  const decide = (id: string, d: Decision) =>
    setDecisions((prev) => ({ ...prev, [id]: d }));

  const undo = (id: string) =>
    setDecisions((prev) => {
      const next = { ...prev };
      delete next[id];
      return next;
    });

  return (
    <div className="space-y-6">
      <PageHeader
        title="Approval queue"
        lede="Agents draft; people send. Nothing here leaves the company, changes a budget or raises an order until someone signs it off — and it never auto-sends on a timeout."
      />

      <div className="flex items-start gap-3 rounded-xl border border-indigo/25 bg-indigo/[0.07] px-4 py-3 text-[0.8125rem] leading-relaxed text-dim">
        <ShieldCheck className="mt-0.5 size-4 shrink-0 text-indigo-400" />
        <p>
          <span className="text-paper">Not wired to the backend yet.</span> Decisions you make here
          stay in this browser tab. The real queue will resume a paused LangGraph run, so an
          approval continues the workflow exactly where it stopped.
        </p>
      </div>

      <div className="flex items-center gap-3">
        <h3 className="font-display text-[0.9375rem] font-semibold text-paper">
          Waiting on you
        </h3>
        <Badge tone={pending.length ? "brass" : "teal"}>{pending.length}</Badge>
      </div>

      {pending.length === 0 ? (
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
              onToggle={() => setOpen(open === a.id ? null : a.id)}
              note={note[a.id] ?? ""}
              onNote={(v) => setNote((p) => ({ ...p, [a.id]: v }))}
              onDecide={(d) => decide(a.id, d)}
            />
          ))}
        </div>
      )}

      {decided.length ? (
        <section className="space-y-3 pt-4">
          <h3 className="font-display text-[0.9375rem] font-semibold text-paper">
            Decided in this session
          </h3>
          {decided.map((a) => {
            const d = decisions[a.id];
            return (
              <Card key={a.id} className="flex flex-wrap items-center gap-3 p-4">
                <span
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[0.6875rem]",
                    d === "approved"
                      ? "border-teal/25 bg-teal/10 text-teal-400"
                      : "border-rose/25 bg-rose/10 text-rose-400",
                  )}
                >
                  {d === "approved" ? <Check className="size-3" /> : <X className="size-3" />}
                  {d === "approved" ? "Approved" : "Sent back"}
                </span>
                <span className="min-w-0 flex-1 truncate text-[0.8125rem] text-dim">{a.title}</span>
                <Button variant="ghost" size="sm" onClick={() => undo(a.id)}>
                  <Undo2 />
                  Undo
                </Button>
              </Card>
            );
          })}
        </section>
      ) : null}
    </div>
  );
}

function ApprovalCard({
  approval,
  expanded,
  onToggle,
  note,
  onNote,
  onDecide,
}: {
  approval: Approval;
  expanded: boolean;
  onToggle: () => void;
  note: string;
  onNote: (v: string) => void;
  onDecide: (d: Decision) => void;
}) {
  const sev = SEVERITY[approval.severity];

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
            <Badge tone={sev.tone}>{approval.kind}</Badge>
            <span className="text-[0.6875rem] text-faint">{sev.word}</span>
          </div>
          <h4 className="mt-2.5 font-display text-[1.0625rem] font-semibold text-paper">
            {approval.title}
          </h4>
          <p className="mt-1.5 text-[0.875rem] leading-relaxed text-dim">{approval.summary}</p>
          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[0.75rem] text-faint">
            <span>raised by {approval.raisedBy}</span>
            <span className="inline-flex items-center gap-1.5">
              <Clock className="size-3" />
              waiting {approval.waitingFor}
            </span>
          </div>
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
            <Button size="sm" onClick={() => onDecide("approved")}>
              <Check />
              Approve and send
            </Button>
            <Button size="sm" variant="danger" onClick={() => onDecide("rejected")}>
              <X />
              Send back for changes
            </Button>
            <span className="ml-auto text-[0.75rem] text-faint">
              Approving resumes the workflow; sending back returns it to the agent with your note.
            </span>
          </div>
        </CardContent>
      ) : null}
    </Card>
  );
}
