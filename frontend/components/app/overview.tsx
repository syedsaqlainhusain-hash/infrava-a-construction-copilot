"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowUpRight, CloudSun, HardHat, TriangleAlert } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { SiteView } from "@/components/three/site-view";
import { getOverview, type Overview as OverviewData, type ReportStatus } from "@/lib/api";
import { cn, formatNum, formatPct } from "@/lib/utils";
import { PageHeader } from "./page-header";
import { ProgressBullets } from "./progress-bullets";
import { useSession } from "./session";
import { StatTile } from "./stat-tile";

const STATUS_LABEL: Record<ReportStatus, string> = {
  none: "No report yet",
  draft: "Draft",
  awaiting_approval: "Waiting for approval",
  approved: "Approved",
  sent: "Sent",
};

const STATUS_BAR: Record<ReportStatus, string> = {
  none: "bg-surface-3",
  draft: "bg-dim/60",
  awaiting_approval: "bg-brass",
  approved: "bg-teal",
  sent: "bg-teal",
};

/** A date from the API (YYYY-MM-DD) as a local day, not midnight UTC. */
function day(iso: string): Date {
  return new Date(`${iso}T00:00:00`);
}

function lastSevenDays(today: string): string[] {
  return Array.from({ length: 7 }, (_, i) => {
    const d = day(today);
    d.setDate(d.getDate() - 6 + i);
    const pad = (n: number) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  });
}

/** Every figure here was counted or computed by the backend. */
export function Overview() {
  const { project, status: sessionStatus } = useSession();
  const projectId = project?.id ?? null;
  const [loaded, setLoaded] = React.useState<{
    projectId: string;
    data: OverviewData | null;
    error: string | null;
  } | null>(null);

  React.useEffect(() => {
    if (!projectId || sessionStatus !== "signed-in") return;
    let cancelled = false;
    getOverview(projectId).then((res) => {
      if (cancelled) return;
      setLoaded({
        projectId,
        data: res.ok ? res.data : null,
        error: res.ok ? null : res.error,
      });
    });
    return () => {
      cancelled = true;
    };
  }, [projectId, sessionStatus]);

  const current = loaded && loaded.projectId === projectId ? loaded : null;
  const o = current?.data ?? null;

  return (
    <div className="space-y-6">
      <PageHeader
        title={project?.name ?? "Overview"}
        lede={
          o
            ? `${day(o.today.report_date).toLocaleDateString("en-IN", {
                weekday: "long",
                day: "numeric",
                month: "long",
              })} · ${
                o.today.report_status === "none"
                  ? "no daily report yet"
                  : `daily report: ${STATUS_LABEL[o.today.report_status].toLowerCase()}`
              }`
            : undefined
        }
        actions={
          <Link href="/app/copilot">
            <Button size="sm">
              Ask the copilot
              <ArrowUpRight />
            </Button>
          </Link>
        }
      />

      {current?.error ? (
        <Card className="flex items-start gap-3 p-5">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-rose-400" />
          <p className="text-[0.875rem] leading-relaxed text-dim">
            Could not load the overview: {current.error}
          </p>
        </Card>
      ) : null}

      {!current ? (
        <Card className="p-10 text-center">
          <p className="text-[0.875rem] text-faint">Loading the project…</p>
        </Card>
      ) : null}

      {o ? <Loaded o={o} /> : null}
    </div>
  );
}

function Loaded({ o }: { o: OverviewData }) {
  const { today } = o;
  const quiet = today.updates === 0;

  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatTile
          label="Site updates today"
          value={today.updates}
          deltaNote={
            quiet
              ? "nothing from site yet"
              : `${today.work_items} work items, ${today.issues} issues`
          }
        />
        <StatTile
          label="Labour on site today"
          value={quiet || !today.labour_total ? "—" : today.labour_total}
          deltaNote={quiet || !today.labour_total ? "not reported yet" : "from today's updates"}
        />
        <StatTile
          label="Material flags"
          value={o.last_reconciliation ? o.last_reconciliation.flagged : "—"}
          deltaNote={
            o.last_reconciliation
              ? `checked ${new Date(o.last_reconciliation.created_at).toLocaleDateString("en-IN", {
                  day: "numeric",
                  month: "short",
                })}`
              : "no reconciliation run yet"
          }
        />
        <StatTile
          label="Waiting on approval"
          value={o.pending_approvals}
          deltaNote={o.pending_approvals ? "nothing is sent until decided" : "all clear"}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-[1.25fr_0.75fr]">
        <div className="space-y-4">
          <Card className="overflow-hidden">
            <div className="relative h-56 sm:h-64">
              <SiteView variant="compact" castFloors={7} className="absolute inset-0" />
              <div className="pointer-events-none absolute inset-x-0 bottom-0 flex items-end justify-between gap-3 bg-gradient-to-t from-ink-950 via-ink-950/70 to-transparent p-5 pt-16">
                <span className="flex items-center gap-2 text-[0.6875rem] tracking-[0.12em] text-faint uppercase">
                  <HardHat className="size-3.5" />
                  Illustration
                </span>
                {today.weather ? (
                  <span className="flex items-center gap-2 text-[0.75rem] text-dim">
                    <CloudSun className="size-4 text-brass-300" />
                    {today.weather}
                  </span>
                ) : null}
              </div>
            </div>
            <CardContent className="pt-5">
              <CardTitle className="pb-4">Today against plan</CardTitle>
              {today.against_plan.length ? (
                <ProgressBullets
                  rows={today.against_plan.map((p) => ({
                    activity: p.activity,
                    unit: p.unit,
                    planned: p.planned,
                    actual: p.achieved,
                  }))}
                />
              ) : (
                <p className="text-[0.8125rem] leading-relaxed text-dim">
                  {quiet
                    ? "Nothing to compare yet: no work has been reported today."
                    : "The work reported today has no planned quantity to compare with."}
                </p>
              )}
            </CardContent>
          </Card>

          <Week o={o} />
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>Latest from site</CardTitle>
            </CardHeader>
            <CardContent>
              <Updates updates={o.recent_updates.slice(0, 6)} />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Material flags</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {o.material_flags.map((f) => (
                <div
                  key={f.material}
                  className="flex items-center gap-3 rounded-xl border border-line-soft bg-ink-900/50 px-3.5 py-2.5"
                >
                  <span className="text-[0.8125rem] text-paper">{f.material}</span>
                  <Badge tone={f.status === "excess" ? "rose" : "brass"}>{f.status}</Badge>
                  <span className="tabular ml-auto text-[0.8125rem] text-dim">
                    {formatPct(f.variance_pct, 2)}
                  </span>
                </div>
              ))}
              {o.material_flags.length === 0 ? (
                <p className="text-[0.8125rem] leading-relaxed text-dim">
                  {o.last_reconciliation
                    ? "Nothing outside tolerance in the last check."
                    : "Ask the copilot about material use to run the first check."}
                </p>
              ) : null}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>On record</CardTitle>
            </CardHeader>
            <CardContent>
              <dl className="grid grid-cols-3 gap-3">
                {(
                  [
                    ["Documents", o.documents],
                    ["Current drawings", o.current_drawings],
                    ["BOQ items", o.boq_items],
                  ] as const
                ).map(([label, n]) => (
                  <div key={label}>
                    <dt className="text-[0.6875rem] text-faint">{label}</dt>
                    <dd className="tabular mt-1 text-[1.125rem] text-paper">{formatNum(n)}</dd>
                  </div>
                ))}
              </dl>
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}

function Week({ o }: { o: OverviewData }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Daily reports, last 7 days</CardTitle>
      </CardHeader>
      <CardContent>
        <ol className="grid grid-cols-7 gap-2">
          {lastSevenDays(o.today.report_date).map((iso) => {
            const status = o.reports_last_7_days[iso] ?? "none";
            const label = `${day(iso).toLocaleDateString("en-IN", {
              day: "numeric",
              month: "long",
            })}: ${STATUS_LABEL[status]}`;
            return (
              <li key={iso}>
                <Link
                  href={`/app/reports?day=${iso}`}
                  title={label}
                  aria-label={label}
                  className="focus-ring block rounded-lg p-1 text-center hover:bg-surface-2"
                >
                  <span className={cn("block h-1.5 rounded-full", STATUS_BAR[status])} />
                  <span className="mt-2 block text-[0.6875rem] text-faint">
                    {day(iso).toLocaleDateString("en-IN", { weekday: "short" })}
                  </span>
                  <span className="tabular block text-[0.8125rem] text-paper">
                    {day(iso).getDate()}
                  </span>
                </Link>
              </li>
            );
          })}
        </ol>
        <p className="pt-3 text-[0.75rem] text-faint">
          Green: approved. Amber: waiting for approval. Grey: draft. Dark: no report.
        </p>
      </CardContent>
    </Card>
  );
}

function Updates({ updates }: { updates: OverviewData["recent_updates"] }) {
  if (!updates.length) {
    return (
      <p className="text-[0.8125rem] leading-relaxed text-dim">
        Nothing from site yet. Updates sent on Telegram or in the copilot appear here.
      </p>
    );
  }
  return (
    <ol className="space-y-4">
      {updates.map((u) => (
        <li key={u.id}>
          <div className="flex items-baseline gap-2">
            <span className="text-[0.8125rem] font-medium text-paper">{u.sender ?? "Site"}</span>
            <span className="tabular text-[0.6875rem] text-faint">
              {new Date(u.received_at).toLocaleString("en-IN", {
                day: "numeric",
                month: "short",
                hour: "numeric",
                minute: "2-digit",
              })}{" "}
              · {u.channel}
            </span>
          </div>
          <p className="mt-0.5 line-clamp-3 text-[0.8125rem] leading-relaxed text-dim">
            {u.text || `(${u.kind})`}
          </p>
        </li>
      ))}
    </ol>
  );
}
