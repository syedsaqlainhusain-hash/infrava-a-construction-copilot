"use client";

import * as React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  CircleDashed,
  Loader2,
  RefreshCw,
  TrendingDown,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { VarianceMeter } from "@/components/ui/meter";
import { PageHeader } from "./page-header";
import { DemoNotice, useApiStatus } from "./api-status";
import { postReconcile, type ReconciliationRow, type WorkDone } from "@/lib/api";
import {
  ACTIVITY_LABELS,
  DEMO_RECONCILIATION,
  DEMO_STOCK,
  DEMO_WORK,
  MATERIAL_LABELS,
} from "@/lib/demo";
import { cn, formatNum, formatPct } from "@/lib/utils";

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
} as const;

export function Materials() {
  const { state } = useApiStatus();
  const [work, setWork] = React.useState<WorkDone[]>(DEMO_WORK);
  const [tolerance, setTolerance] = React.useState(3);
  const [rows, setRows] = React.useState<ReconciliationRow[]>(DEMO_RECONCILIATION);
  const [live, setLive] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [stale, setStale] = React.useState(false);

  const apply = React.useCallback((res: Awaited<ReturnType<typeof postReconcile>>) => {
    if (res.ok) {
      setRows(res.data);
      setLive(true);
      setStale(false);
      setError(null);
    } else {
      setError(res.error);
      setLive(false);
    }
  }, []);

  const run = React.useCallback(async () => {
    setBusy(true);
    setError(null);
    apply(await postReconcile({ work, stock: DEMO_STOCK, tolerance_pct: tolerance }));
    setBusy(false);
  }, [apply, work, tolerance]);

  // Once the health check says the API is up, replace the fixtures with figures
  // the backend computed. State is only set after the request resolves.
  React.useEffect(() => {
    if (state !== "live") return;
    let cancelled = false;
    void postReconcile({ work: DEMO_WORK, stock: DEMO_STOCK, tolerance_pct: 3 }).then((res) => {
      if (!cancelled) apply(res);
    });
    return () => {
      cancelled = true;
    };
  }, [state, apply]);

  const flags = rows.filter((r) => r.status === "excess" || r.status === "shortfall").length;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Material reconciliation"
        lede="What the work done should have consumed, against what the store actually issued. Every figure on this page is computed by the backend — the model is not involved in the arithmetic."
        actions={
          <Button size="sm" onClick={run} disabled={busy}>
            {busy ? <Loader2 className="animate-spin" /> : <RefreshCw />}
            Recompute
          </Button>
        }
      />

      <DemoNotice />

      {error ? (
        <div className="flex items-start gap-3 rounded-xl border border-rose/25 bg-rose/[0.07] px-4 py-3 text-[0.8125rem] text-dim">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-rose-400" />
          <p>
            <span className="text-paper">Could not recompute.</span> {error}. The figures below are
            the last ones the backend returned, or demo fixtures.
          </p>
        </div>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-[0.8fr_1.2fr]">
        <Card>
          <CardHeader>
            <CardTitle>Work done</CardTitle>
            <CardDescription>
              Taken from approved daily reports for 1–10 December. Edit a quantity and recompute to
              see the effect.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {work.map((w, i) => (
              <div key={w.activity} className="space-y-1.5">
                <Label htmlFor={w.activity}>{ACTIVITY_LABELS[w.activity] ?? w.activity}</Label>
                <Input
                  id={w.activity}
                  type="number"
                  step="0.01"
                  min={0}
                  value={w.quantity}
                  onChange={(e) => {
                    const q = Number(e.target.value);
                    setWork((prev) =>
                      prev.map((p, j) => (j === i ? { ...p, quantity: Number.isFinite(q) ? q : 0 } : p)),
                    );
                    setStale(true);
                  }}
                  className="tabular"
                />
              </div>
            ))}

            <div className="space-y-1.5 border-t border-line-soft pt-4">
              <Label htmlFor="tolerance">Tolerance (± %)</Label>
              <Input
                id="tolerance"
                type="number"
                step="0.5"
                min={0}
                max={25}
                value={tolerance}
                onChange={(e) => {
                  setTolerance(Number(e.target.value) || 0);
                  setStale(true);
                }}
                className="tabular"
              />
              <p className="pt-1 text-[0.75rem] leading-relaxed text-faint">
                Consumption norms come from this project&apos;s mix designs. The demo uses the
                placeholder norms in <code className="tabular text-dim">EXAMPLE_NORMS</code>.
              </p>
            </div>

            {stale ? (
              <div className="rounded-xl border border-brass/25 bg-brass/[0.07] px-3.5 py-2.5 text-[0.75rem] leading-relaxed text-dim">
                Inputs changed. The table below still shows the previous result — press{" "}
                <span className="text-paper">Recompute</span> to get figures for these quantities.
                The web app deliberately does no arithmetic of its own.
              </div>
            ) : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-start justify-between gap-4">
              <CardTitle>Reconciliation · 1–10 December</CardTitle>
              <div className="flex shrink-0 flex-col items-end gap-1.5">
                <Badge tone={flags ? "brass" : "teal"}>
                  {flags} {flags === 1 ? "flag" : "flags"}
                </Badge>
                <span className="text-[0.625rem] tracking-wide text-faint uppercase">
                  {live ? "computed by backend" : "demo fixture"}
                </span>
              </div>
            </div>
            <CardDescription className="mt-1 max-w-md">
              Theoretical = work done × norm. Actual = opening + received − closing, or issued.
            </CardDescription>
          </CardHeader>

          <CardContent className="space-y-5">
            {rows.map((r) => {
              const meta = MATERIAL_LABELS[r.material] ?? { label: r.material, unit: "" };
              const s = STATUS[r.status];
              return (
                <div key={r.material} className="space-y-2.5">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <span className="text-[0.875rem] font-medium text-paper">
                      {meta.label}{" "}
                      {meta.unit ? <span className="text-faint">({meta.unit})</span> : null}
                    </span>
                    <span className={cn("tabular text-[0.875rem]", s.text)}>
                      {formatPct(r.variance_pct, 2)}
                    </span>
                  </div>

                  <VarianceMeter pct={r.variance_pct} tolerance={tolerance} />

                  <div className="flex flex-wrap items-center justify-between gap-2 text-[0.75rem]">
                    <span className="tabular text-faint">
                      theoretical {formatNum(r.theoretical)} · actual {formatNum(r.actual)} ·
                      variance {r.variance > 0 ? "+" : ""}
                      {formatNum(r.variance)}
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
            })}

            <div className="border-t border-line-soft pt-4 text-[0.75rem] leading-relaxed text-faint">
              A positive variance means more was consumed than the work done justifies — check
              wastage, theft or an unrecorded pour. A negative variance usually means the work
              measurement is behind the material issue.
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
