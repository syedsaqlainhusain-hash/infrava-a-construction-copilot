"use client";

import * as React from "react";
import Link from "next/link";
import {
  AlertTriangle,
  CheckCircle2,
  CircleDashed,
  Loader2,
  RefreshCw,
  TrendingDown,
} from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { VarianceMeter } from "@/components/ui/meter";
import {
  getReconciliation,
  listReconciliations,
  runReconciliation,
  type MaterialLine,
  type ReconciliationRun,
} from "@/lib/api";
import { cn, formatNum, formatPct } from "@/lib/utils";
import { PageHeader } from "./page-header";
import { useSession } from "./session";

/** Status is never colour alone: each state ships with an icon and a word. */
const STATUS = {
  ok: {
    icon: CheckCircle2,
    word: "Within tolerance",
    text: "text-teal-400",
    bg: "bg-teal/10 border-teal/25",
  },
  excess: {
    icon: AlertTriangle,
    word: "Possible wastage",
    text: "text-rose-400",
    bg: "bg-rose/10 border-rose/25",
  },
  shortfall: {
    icon: TrendingDown,
    word: "Check measurement",
    text: "text-brass-300",
    bg: "bg-brass/10 border-brass/25",
  },
  no_norm: {
    icon: CircleDashed,
    word: "No norm on record",
    text: "text-dim",
    bg: "bg-paper/5 border-line-soft",
  },
  no_actual: {
    icon: CircleDashed,
    word: "No issue or count recorded",
    text: "text-dim",
    bg: "bg-paper/5 border-line-soft",
  },
} as const;

function day(iso: string) {
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

/** Today in site time, as the date inputs want it. */
function siteToday() {
  return new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
}

export function Materials() {
  const { project } = useSession();
  const projectId = project?.id ?? null;
  // Remembers which project it is for, so switching project reads as loading.
  const [loaded, setLoaded] = React.useState<{
    projectId: string;
    run: ReconciliationRun | null;
    error: string | null;
  } | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [from, setFrom] = React.useState(() => `${siteToday().slice(0, 8)}01`);
  const [to, setTo] = React.useState(siteToday);

  React.useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    listReconciliations(projectId).then(async (list) => {
      const latest = list.ok && list.data[0] ? list.data[0].id : null;
      const res = latest ? await getReconciliation(projectId, latest) : null;
      if (cancelled) return;
      setLoaded({
        projectId,
        run: res?.ok ? res.data : null,
        error: !list.ok ? list.error : res && !res.ok ? res.error : null,
      });
    });
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  const current = loaded && loaded.projectId === projectId ? loaded : null;
  const result = current?.run?.result ?? null;
  const problem = error ?? current?.error ?? null;

  const check = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!projectId) return;
    setBusy(true);
    setError(null);
    const res = await runReconciliation(projectId, from, to);
    setBusy(false);
    if (res.ok) setLoaded({ projectId, run: res.data, error: null });
    else setError(res.error);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Material reconciliation"
        lede="What the work done should have used, against what the store issued. It is worked out from your daily reports, stock entries and norms, and the model takes no part in the arithmetic."
      />

      <form onSubmit={check} className="flex flex-wrap items-end gap-3">
        <div className="space-y-1.5">
          <Label htmlFor="rec-from">From</Label>
          <Input
            id="rec-from"
            type="date"
            value={from}
            max={to}
            onChange={(e) => setFrom(e.target.value)}
            required
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="rec-to">To</Label>
          <Input
            id="rec-to"
            type="date"
            value={to}
            min={from}
            max={siteToday()}
            onChange={(e) => setTo(e.target.value)}
            required
          />
        </div>
        <Button type="submit" disabled={busy || !projectId}>
          {busy ? <Loader2 className="animate-spin" /> : <RefreshCw />}
          Check this period
        </Button>
      </form>

      {problem ? (
        <p role="alert" className="text-[0.875rem] text-rose-400">
          {problem}
        </p>
      ) : null}

      {projectId && !current ? <div className="h-40 animate-pulse rounded-2xl bg-surface-2" /> : null}

      {current && !result && !problem ? (
        <Card>
          <CardContent className="p-5 text-[0.875rem] leading-relaxed text-dim">
            No check has been run for this project. It needs three things: work done in the daily
            reports, material issued or counted, and{" "}
            <Link
              href="/app/setup"
              className="focus-ring rounded text-brass-300 hover:text-paper"
            >
              material norms
            </Link>
            .
          </CardContent>
        </Card>
      ) : null}

      {result ? (
        <Card>
          <CardHeader>
            <div className="flex items-start justify-between gap-4">
              <CardTitle>
                {day(result.period_from)} to {day(result.period_to)}
              </CardTitle>
              <Badge tone={result.flagged ? "brass" : "teal"}>
                {result.flagged} {result.flagged === 1 ? "flag" : "flags"}
              </Badge>
            </div>
            <CardDescription>
              Should have used = work done × norm. Flagged beyond ±{formatNum(result.tolerance_pct)}
              %.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-5">
            {result.lines.length ? (
              result.lines.map((line) => (
                <Line
                  key={`${line.material}-${line.unit}`}
                  line={line}
                  tolerance={result.tolerance_pct}
                />
              ))
            ) : (
              <p className="text-[0.875rem] text-dim">
                No work or material was recorded in this period.
              </p>
            )}
            <Gaps
              title="Work that could not be matched to a norm"
              items={result.unmatched_work.map(
                (w) => `${w.activity}, ${formatNum(w.quantity)} ${w.unit}: ${w.reason}`,
              )}
            />
            <Gaps title="Notes" items={result.notes} />
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}

function Line({ line, tolerance }: { line: MaterialLine; tolerance: number }) {
  const s = STATUS[line.status];
  const amount = (n: number | null) => (n === null ? "not known" : `${formatNum(n)} ${line.unit}`);
  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="text-[0.875rem] font-medium text-paper">{line.material}</span>
        {line.variance_pct !== null ? (
          <span className={cn("tabular text-[0.875rem]", s.text)}>
            {formatPct(line.variance_pct, 2)}
          </span>
        ) : null}
      </div>
      {line.variance_pct !== null ? (
        <VarianceMeter pct={line.variance_pct} tolerance={tolerance} />
      ) : null}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[0.75rem]">
        <span className="tabular text-faint">
          should have used {amount(line.theoretical)} · used {amount(line.actual)}
          {line.variance !== null
            ? ` · difference ${line.variance > 0 ? "+" : ""}${amount(line.variance)}`
            : ""}
        </span>
        <span
          className={cn(
            "inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5",
            s.bg,
            s.text,
          )}
        >
          <s.icon className="size-3" />
          {s.word}
        </span>
      </div>
    </div>
  );
}

function Gaps({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <div className="border-t border-line-soft pt-4">
      <h4 className="text-[0.8125rem] font-medium text-paper">{title}</h4>
      <ul className="mt-2 space-y-1.5 text-[0.8125rem] leading-relaxed text-dim">
        {items.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </ul>
    </div>
  );
}
