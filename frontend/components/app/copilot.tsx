"use client";

import * as React from "react";
import {
  ArrowUp,
  Mic,
  Paperclip,
  Quote,
  RotateCcw,
  Sparkles,
  TriangleAlert,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/input";
import { PageHeader } from "./page-header";
import { useApiStatus } from "./api-status";
import { useSession } from "./session";
import { useRefreshPending } from "./pending-count";
import { postChat, type Citation } from "@/lib/api";
import { cn } from "@/lib/utils";

type Msg = {
  id: string;
  role: "user" | "agent";
  text: string;
  intent?: string;
  /** false when the reply is a canned demo answer rather than the backend's */
  live?: boolean;
  error?: string;
  citations?: Citation[];
};

const ROLES = [
  { id: "site_engineer", label: "Site engineer" },
  { id: "store_keeper", label: "Store keeper" },
  { id: "project_manager", label: "Project manager" },
];

const PROMPTS = [
  "What is the reinforcement for beam B-412?",
  "L7 slab cast ho gaya, 142 cube daala, 28 bag cement issue kiya",
  "Cement issued is over the BOQ — show me the variance for this month",
  "Draft today's progress report for Tower B",
];

/** Canned replies, used only when the backend is unreachable. */
const DEMO_REPLIES: { match: RegExp; intent: string; reply: string }[] = [
  {
    match: /beam|drawing|spec|clause|reinforce|rebar|b-?412/i,
    intent: "document_question",
    reply:
      "Beam B-412 is 300 × 600 mm: 4 nos 20ø at the bottom, 2 nos 16ø at the top, 8ø two-legged stirrups at 150 c/c closing to 100 c/c over 900 mm at each support.\n\nCited: Structural GA — Tower B, Rev C, page 14 (beam schedule); Structural specification, Rev C, page 86, clause 5.2.",
  },
  {
    match: /cast|cube|daal|issue|bag|progress|slab|plaster/i,
    intent: "site_update",
    reply:
      "Logged against 10 December, Tower B:\n• RCC M25 — L7 slab: 142 m³\n• Cement issued: 28 bags\n\nThis goes into tonight's daily report draft and into the running material reconciliation. Nothing is sent until you approve the report.",
  },
  {
    match: /variance|reconcil|wastage|boq|material/i,
    intent: "material_question",
    reply:
      "For 1–10 December, Tower B: cement actual 1,255 bags against 1,198.2 theoretical — a variance of +56.8 bags, or +4.74%, beyond this project's ±3% tolerance. Sand, aggregate and bricks are inside tolerance.\n\nOpen Materials to see the full reconciliation and the work done it is based on.",
  },
  {
    match: /report|dpr|draft/i,
    intent: "daily_report",
    reply:
      "Draft DPR for 10 December is ready: 142 m³ RCC against 150 planned, 310 m² plaster against 280, brickwork short by 6 m³ on a carpenter shortage. Two issues noted.\n\nIt is in the approval queue — it will not be emailed until an engineer signs it off.",
  },
];

function demoReply(text: string) {
  const hit = DEMO_REPLIES.find((r) => r.match.test(text));
  return (
    hit ?? {
      intent: "unclear",
      reply:
        "I am not sure which workflow this belongs to, so I have not guessed. Ask about a drawing, spec or BOQ; send a site update; or ask for a reconciliation or a daily report.",
    }
  );
}

export function Copilot() {
  const { state } = useApiStatus();
  const { project } = useSession();
  const refreshPending = useRefreshPending();
  const [role, setRole] = React.useState(ROLES[0].id);
  const [input, setInput] = React.useState("");
  const [messages, setMessages] = React.useState<Msg[]>([]);
  const [pending, setPending] = React.useState(false);
  const endRef = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, pending]);

  const send = React.useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (!trimmed || pending) return;

      const userMsg: Msg = {
        id: crypto.randomUUID(),
        role: "user",
        text: trimmed,
      };
      setMessages((m) => [...m, userMsg]);
      setInput("");
      setPending(true);

      // The project comes from the session, not from a literal: the backend
      // wants the real id, and sends the question only to that project's
      // documents.
      const res = await postChat({
        message: trimmed,
        sender_role: role,
        project_id: project?.id,
      });

      setMessages((m) => [
        ...m,
        res.ok
          ? {
              id: crypto.randomUUID(),
              role: "agent",
              text: res.data.reply || "(the graph returned an empty reply)",
              intent: res.data.intent,
              citations: res.data.citations,
              live: true,
            }
          : {
              id: crypto.randomUUID(),
              role: "agent",
              ...demoReply(trimmed),
              text: demoReply(trimmed).reply,
              live: false,
              error: res.error,
            },
      ]);
      setPending(false);
      // A reply may have raised an approval (a drafted report does), so the
      // badge is re-read rather than left behind.
      if (res.ok) refreshPending();
    },
    [pending, role, project, refreshPending],
  );

  return (
    <div className="flex min-h-[calc(100vh-8.5rem)] flex-col">
      <PageHeader
        title="Copilot"
        lede="One doorway for the whole company. The Coordinator classifies what you send and hands it to the right agent — the same way it handles WhatsApp."
        actions={
          messages.length ? (
            <Button variant="ghost" size="sm" onClick={() => setMessages([])}>
              <RotateCcw />
              Clear
            </Button>
          ) : null
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <span className="text-[0.75rem] text-faint">Sending as</span>
        {ROLES.map((r) => (
          <button
            key={r.id}
            onClick={() => setRole(r.id)}
            className={cn(
              "focus-ring rounded-full border px-3 py-1 text-[0.75rem] transition-colors",
              role === r.id
                ? "border-brass/40 bg-brass/10 text-brass-300"
                : "border-line-soft text-dim hover:border-line hover:text-paper",
            )}
          >
            {r.label}
          </button>
        ))}
      </div>

      <div className="surface-card flex flex-1 flex-col overflow-hidden rounded-2xl">
        <div className="flex-1 space-y-5 overflow-y-auto p-5 sm:p-6">
          {messages.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center gap-6 py-10 text-center">
              <span className="grid size-12 place-items-center rounded-2xl border border-line-soft bg-ink-900/70">
                <Sparkles className="size-5 text-brass-300" />
              </span>
              <div className="max-w-md">
                <h3 className="font-display text-base font-semibold text-paper">
                  Ask in English, Hindi or Hinglish
                </h3>
                <p className="mt-2 text-[0.875rem] leading-relaxed text-dim">
                  Site language is fine. Numbers you send are stored as you
                  wrote them and all arithmetic happens in the backend, never in
                  the model.
                </p>
              </div>
              <div className="grid w-full max-w-xl gap-2 sm:grid-cols-2">
                {PROMPTS.map((p) => (
                  <button
                    key={p}
                    onClick={() => send(p)}
                    className="focus-ring rounded-xl border border-line-soft bg-ink-900/50 p-3 text-left text-[0.8125rem] leading-snug text-dim transition-colors hover:border-brass/25 hover:bg-surface-2 hover:text-paper"
                  >
                    {p}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((m) => <Bubble key={m.id} msg={m} />)
          )}

          {pending ? (
            <div className="flex items-center gap-2.5 text-[0.8125rem] text-faint">
              <span className="flex gap-1">
                {[0, 1, 2].map((i) => (
                  <span
                    key={i}
                    className="size-1.5 animate-pulse-soft rounded-full bg-brass"
                    style={{ animationDelay: `${i * 0.18}s` }}
                  />
                ))}
              </span>
              Coordinator is routing this…
            </div>
          ) : null}

          <div ref={endRef} />
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            send(input);
          }}
          className="border-t border-line-soft bg-ink-950/40 p-3 sm:p-4"
        >
          <div className="flex items-end gap-2">
            <Textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  send(input);
                }
              }}
              placeholder={
                state === "live"
                  ? "Ask a question, or send a site update…"
                  : "Backend offline — replies will be demo answers"
              }
              rows={2}
              aria-label="Message the copilot"
              className="min-h-11 flex-1 border-transparent bg-transparent focus-visible:border-transparent"
            />
            <div className="flex items-center gap-1 pb-1">
              <button
                type="button"
                aria-label="Attach a document (not yet wired up)"
                title="Attachments are not wired up yet"
                disabled
                className="grid size-9 place-items-center rounded-lg text-faint opacity-50"
              >
                <Paperclip className="size-4" />
              </button>
              <button
                type="button"
                aria-label="Record a voice note (not yet wired up)"
                title="Voice notes are not wired up yet"
                disabled
                className="grid size-9 place-items-center rounded-lg text-faint opacity-50"
              >
                <Mic className="size-4" />
              </button>
              <Button
                type="submit"
                size="icon"
                disabled={!input.trim() || pending}
              >
                <ArrowUp />
              </Button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}

function Bubble({ msg }: { msg: Msg }) {
  if (msg.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[80%] rounded-2xl rounded-br-md bg-gradient-to-br from-brass-400 to-brass-600 px-4 py-2.5 text-[0.875rem] leading-relaxed text-primary-foreground">
          {msg.text}
        </div>
      </div>
    );
  }

  return (
    <div className="flex gap-3">
      <span className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-xl border border-line-soft bg-ink-900">
        <Sparkles className="size-[0.9375rem] text-brass-300" />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2 pb-2">
          <span className="text-[0.8125rem] font-medium text-paper">
            Infrava
          </span>
          {msg.intent ? (
            <Badge tone="indigo" className="px-1.5 py-0 text-[0.625rem]">
              {msg.intent.replace(/_/g, " ")}
            </Badge>
          ) : null}
          {msg.live === false ? (
            <span
              title={msg.error}
              className="inline-flex items-center gap-1 text-[0.6875rem] text-brass-300"
            >
              <TriangleAlert className="size-3" />
              demo answer
            </span>
          ) : null}
        </div>
        <div className="max-w-[90%] rounded-2xl rounded-tl-md border border-line-soft bg-ink-900/60 px-4 py-3 text-[0.875rem] leading-relaxed whitespace-pre-line text-dim">
          {msg.text}
        </div>
        {msg.citations?.length ? (
          <div className="mt-2 max-w-[90%] space-y-1.5">
            {msg.citations.map((c, i) => (
              <div
                key={`${c.document}-${c.page}-${c.clause}-${i}`}
                className="flex flex-wrap items-center gap-x-2.5 gap-y-1 rounded-lg border border-line-soft bg-ink-900/40 px-3 py-1.5"
              >
                <Quote className="size-3 shrink-0 text-brass-300" />
                <span className="text-[0.75rem] text-paper">{c.document}</span>
                <span className="tabular text-[0.6875rem] text-faint">
                  {[
                    c.revision,
                    c.page !== null ? `page ${c.page}` : null,
                    c.clause ? `cl. ${c.clause}` : null,
                  ]
                    .filter(Boolean)
                    .join(" \u00b7 ")}
                </span>
              </div>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}
