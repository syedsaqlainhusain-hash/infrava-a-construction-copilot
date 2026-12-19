"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardList,
  CloudSun,
  Download,
  HardHat,
  Package,
  Send,
  TriangleAlert,
  Truck,
  Quote,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PageHeader } from "./page-header";
import { useSession } from "./session";
import { useRefreshPending } from "./pending-count";
import { SiteUpdates } from "./site-updates";
import {
  downloadReportPdf,
  getReport,
  listSiteUpdates,
  submitReport,
  type DailyReport,
  type PlanRow,
  type ReportStatus,
  type SiteUpdate,
} from "@/lib/api";
import { cn } from "@/lib/utils";

const STATUS: Record<
  ReportStatus,
  { label: string; tone: "neutral" | "brass" | "teal" }
> = {
  none: { label: "Nothing recorded", tone: "neutral" },
  draft: { label: "Draft", tone: "neutral" },
  awaiting_approval: { label: "Waiting for approval", tone: "brass" },
  approved: { label: "Approved", tone: "teal" },
  sent: { label: "Sent", tone: "teal" },
};

const IMPACT_TONE = {
  none: "neutral",
  delay: "brass",
  cost: "brass",
  safety: "rose",
  quality: "rose",
} as const;

/** Numbers are rendered as the backend computed them; only grouping is done here. */
function qty(n: number): string {
  return n.toLocaleString("en-IN", { maximumFractionDigits: 3 });
}

export function Reports() {
  const { project, status: sessionStatus } = useSession();
  const router = useRouter();
  // Absent means today, which the backend decides in site time.
  const asked = useSearchParams().get("day") ?? "";
  const day = /^\d{4}-\d{2}-\d{2}$/.test(asked) ? asked : undefined;
  const refreshPending = useRefreshPending();

  const [loaded, setLoaded] = React.useState<{
    projectId: string;
    day: string | undefined;
    report: DailyReport | null;
    updates: SiteUpdate[];
    error: string | null;
  } | null>(null);
  const [reload, setReload] = React.useState(0);
  const [busy, setBusy] = React.useState(false);
  const [note, setNote] = React.useState<{ ok: boolean; text: string } | null>(
    null,
  );

  const projectId = project?.id ?? null;

  React.useEffect(() => {
    if (!projectId || sessionStatus !== "signed-in") return;
    let cancelled = false;
    getReport(projectId, day).then(async (res) => {
      const sent = res.ok ? await listSiteUpdates(projectId, res.data.report_date) : null;
      if (cancelled) return;
      setLoaded({
        projectId,
        day,
        report: res.ok ? res.data : null,
        updates: sent?.ok ? sent.data : [],
        error: res.ok ? null : res.error,
      });
    });
    return () => {
      cancelled = true;
    };
  }, [projectId, day, sessionStatus, reload]);

  const current =
    loaded && loaded.projectId === projectId && loaded.day === day ? loaded : null;
  const report = current?.report ?? null;
  const error = current?.error ?? null;
  const d = report?.data ?? null;

  const submit = async () => {
    if (!projectId || !report || busy) return;
    setBusy(true);
    setNote(null);
    const res = await submitReport(projectId, report.report_date);
    setBusy(false);
    if (res.ok) {
      setNote({ ok: true, text: res.data.message });
      setReload((n) => n + 1);
      refreshPending();
    } else {
      setNote({ ok: false, text: res.error });
    }
  };

  const download = async () => {
    if (!projectId || !report || busy) return;
    setBusy(true);
    setNote(null);
    const res = await downloadReportPdf(projectId, report.report_date);
    setBusy(false);
    if (!res.ok) setNote({ ok: false, text: `Could not make the PDF: ${res.error}` });
  };

  const empty = d !== null && d.update_count === 0;
  const canSubmit =
    report !== null &&
    !empty &&
    report.status !== "approved" &&
    report.status !== "sent";

  return (
    <div className="space-y-6">
      <PageHeader
        title="Daily reports"
        lede="Built from what site actually sent that day. Every total is computed in the backend and traces back to the message it came from — the agent never adds up a number itself."
        actions={
          <>
            <input
              type="date"
              aria-label="Report date"
              value={report?.report_date ?? day ?? ""}
              onChange={(e) => {
                setNote(null);
                router.replace(
                  e.target.value ? `/app/reports?day=${e.target.value}` : "/app/reports",
                );
              }}
              className="focus-ring tabular h-8 rounded-lg border border-line-soft bg-ink-900/70 px-2.5 text-[0.8125rem] text-paper [color-scheme:dark]"
            />
            {report && report.status !== "none" ? (
              <Button size="sm" variant="secondary" onClick={download} disabled={busy}>
                <Download />
                PDF
              </Button>
            ) : null}
            {canSubmit ? (
              <Button size="sm" onClick={submit} disabled={busy}>
                <Send />
                {report?.status === "awaiting_approval" ? "Re-submit" : "Submit for approval"}
              </Button>
            ) : null}
          </>
        }
      />

      {note ? (
        <div
          role="status"
          className={cn(
            "flex items-start gap-3 rounded-xl border px-4 py-3 text-[0.8125rem] leading-relaxed",
            note.ok
              ? "border-teal/25 bg-teal/[0.07] text-dim"
              : "border-rose/25 bg-rose/[0.07] text-dim",
          )}
        >
          {note.ok ? (
            <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-teal-400" />
          ) : (
            <TriangleAlert className="mt-0.5 size-4 shrink-0 text-rose-400" />
          )}
          <p>{note.text}</p>
        </div>
      ) : null}

      {error ? (
        <Card className="flex items-start gap-3 p-5">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-rose-400" />
          <p className="text-[0.875rem] leading-relaxed text-dim">
            Could not load the report: {error}
          </p>
        </Card>
      ) : null}

      {!current && !error ? (
        <Card className="p-10 text-center">
          <p className="text-[0.875rem] text-faint">
            Building the report…
          </p>
        </Card>
      ) : null}

      {report && d ? (
        <>
          <Card>
            <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle>
                  {new Date(
                    report.report_date + "T00:00:00",
                  ).toLocaleDateString("en-IN", {
                    weekday: "long",
                    day: "numeric",
                    month: "long",
                    year: "numeric",
                  })}
                </CardTitle>
                <p className="mt-1 text-[0.75rem] text-faint">
                  {project?.name} · built from {d.update_count}{" "}
                  {d.update_count === 1 ? "site update" : "site updates"}
                </p>
              </div>
              <div className="flex items-center gap-2">
                {d.weather ? (
                  <span className="inline-flex items-center gap-1.5 text-[0.75rem] text-faint">
                    <CloudSun className="size-4 text-brass-300" />
                    {d.weather}
                  </span>
                ) : null}
                <Badge tone={STATUS[report.status].tone}>
                  {STATUS[report.status].label}
                </Badge>
              </div>
            </CardHeader>

            {empty ? (
              <CardContent>
                <p className="text-[0.875rem] leading-relaxed text-dim">
                  {current?.updates.length
                    ? "What site sent is below, but nothing in it has been read as work, labour or material yet. Send those as a message or voice note, in English, Hindi or Hinglish, and the report builds itself."
                    : "Nothing came in from site for this day. Send an update from the Copilot or Telegram, in English, Hindi or Hinglish, and the report builds itself from it."}
                </p>
              </CardContent>
            ) : null}
          </Card>

          {d.against_plan.length ? (
            <Section icon={ClipboardList} title="Against plan">
              <div className="space-y-2">
                {d.against_plan.map((row) => (
                  <PlanLine key={row.activity} row={row} />
                ))}
              </div>
            </Section>
          ) : null}

          {d.work_done.length ? (
            <Section icon={HardHat} title="Work done">
              <div className="space-y-2">
                {d.work_done.map((w, i) => (
                  <div
                    key={`${w.activity}-${w.location}-${i}`}
                    className="flex flex-wrap items-baseline gap-x-3 gap-y-1 rounded-xl border border-line-soft bg-ink-900/50 px-3.5 py-2.5"
                  >
                    <span className="text-[0.875rem] text-paper">
                      {w.activity}
                    </span>
                    {w.location ? (
                      <span className="text-[0.75rem] text-faint">
                        {w.location}
                      </span>
                    ) : null}
                    <span className="tabular ml-auto text-[0.875rem] text-paper">
                      {w.quantity === null ? (
                        <span className="text-[0.75rem] text-faint">
                          no quantity given
                        </span>
                      ) : (
                        `${qty(w.quantity)} ${w.unit}`.trim()
                      )}
                    </span>
                    <SourceCount n={w.source_ids.length} />
                  </div>
                ))}
              </div>
            </Section>
          ) : null}

          {d.manpower.length ? (
            <Section
              icon={HardHat}
              title={`Labour — ${d.labour_total} on site`}
            >
              <div className="grid gap-2 sm:grid-cols-2">
                {d.manpower.map((m) => (
                  <div
                    key={`${m.trade}-${m.contractor}`}
                    className="flex items-baseline gap-3 rounded-xl border border-line-soft bg-ink-900/50 px-3.5 py-2.5"
                  >
                    <span className="text-[0.875rem] text-paper">
                      {m.trade}
                    </span>
                    {m.contractor ? (
                      <span className="text-[0.75rem] text-faint">
                        {m.contractor}
                      </span>
                    ) : null}
                    <span className="tabular ml-auto text-[0.875rem] text-paper">
                      {m.count}
                    </span>
                  </div>
                ))}
              </div>
            </Section>
          ) : null}

          {d.materials.length ? (
            <Section icon={Package} title="Materials">
              <div className="space-y-2">
                {d.materials.map((m, i) => (
                  <div
                    key={`${m.material}-${m.movement}-${i}`}
                    className="flex flex-wrap items-baseline gap-x-3 gap-y-1 rounded-xl border border-line-soft bg-ink-900/50 px-3.5 py-2.5"
                  >
                    <Badge tone={m.movement === "received" ? "teal" : "brass"}>
                      {m.movement}
                    </Badge>
                    <span className="text-[0.875rem] text-paper">
                      {m.material}
                    </span>
                    {m.challan_no ? (
                      <span className="tabular text-[0.75rem] text-faint">
                        challan {m.challan_no}
                      </span>
                    ) : null}
                    <span className="tabular ml-auto text-[0.875rem] text-paper">
                      {qty(m.quantity)} {m.unit}
                    </span>
                  </div>
                ))}
              </div>
            </Section>
          ) : null}

          {d.equipment.length ? (
            <Section icon={Truck} title="Equipment">
              <div className="grid gap-2 sm:grid-cols-2">
                {d.equipment.map((e) => (
                  <div
                    key={e.name}
                    className="flex items-baseline gap-3 rounded-xl border border-line-soft bg-ink-900/50 px-3.5 py-2.5"
                  >
                    <span className="text-[0.875rem] text-paper">{e.name}</span>
                    <span className="tabular ml-auto text-[0.75rem] text-faint">
                      {[
                        e.count ? `${e.count} nos` : "",
                        e.hours ? `${qty(e.hours)} h` : "",
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </div>
                ))}
              </div>
            </Section>
          ) : null}

          {d.issues.length ? (
            <Section icon={AlertTriangle} title="Issues">
              <div className="space-y-2">
                {d.issues.map((issue, i) => (
                  <div
                    key={i}
                    className="flex flex-wrap items-start gap-x-3 gap-y-2 rounded-xl border border-line-soft bg-ink-900/50 px-3.5 py-3"
                  >
                    <Badge tone={IMPACT_TONE[issue.impact]}>
                      {issue.impact}
                    </Badge>
                    <p className="min-w-0 flex-1 text-[0.875rem] leading-relaxed text-dim">
                      {issue.description}
                    </p>
                    {issue.possible_rfi ? (
                      <span className="text-[0.6875rem] text-indigo-400">
                        possible RFI
                      </span>
                    ) : null}
                  </div>
                ))}
              </div>
            </Section>
          ) : null}

          {d.missing_info.length ? (
            <Section icon={TriangleAlert} title="Information pending">
              <ul className="space-y-2">
                {d.missing_info.map((m, i) => (
                  <li
                    key={i}
                    className="rounded-xl border border-brass/20 bg-brass/[0.06] px-3.5 py-2.5 text-[0.8125rem] leading-relaxed text-dim"
                  >
                    {m}
                  </li>
                ))}
              </ul>
              <p className="pt-3 text-[0.75rem] leading-relaxed text-faint">
                The agent lists what it could not read rather than filling the
                gap with a plausible number.
              </p>
            </Section>
          ) : null}

          {projectId ? (
            <SiteUpdates projectId={projectId} updates={current?.updates ?? []} />
          ) : null}
        </>
      ) : null}
    </div>
  );
}

function Section({
  icon: Icon,
  title,
  children,
}: {
  icon: React.ElementType;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <Card>
      <CardHeader className="flex-row items-center gap-2.5">
        <Icon className="size-4 text-brass-300" />
        <CardTitle className="text-[0.9375rem]">{title}</CardTitle>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function PlanLine({ row }: { row: PlanRow }) {
  // The bar is capped at 100% of its track; the figure beside it is not capped,
  // so work ahead of plan reads as the number it is.
  const pct =
    row.planned > 0 ? Math.min((row.achieved / row.planned) * 100, 100) : 0;
  return (
    <div className="rounded-xl border border-line-soft bg-ink-900/50 px-3.5 py-3">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="text-[0.875rem] text-paper">{row.activity}</span>
        {row.behind ? <Badge tone="rose">Behind plan</Badge> : null}
        <span className="tabular ml-auto text-[0.875rem] text-paper">
          {qty(row.achieved)} of {qty(row.planned)} {row.unit}
        </span>
        <span
          className={cn(
            "tabular w-20 text-right text-[0.8125rem]",
            row.variance_pct < 0 ? "text-rose-400" : "text-teal-400",
          )}
        >
          {row.variance_pct > 0 ? "+" : ""}
          {row.variance_pct.toFixed(2)}%
        </span>
      </div>
      <div className="mt-2.5 h-1.5 overflow-hidden rounded-full bg-surface-3">
        <div
          className={cn(
            "h-full rounded-full",
            row.behind ? "bg-rose" : "bg-teal",
          )}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

function SourceCount({ n }: { n: number }) {
  if (n <= 0) return null;
  return (
    <span
      title={`Reported in ${n} site update${n === 1 ? "" : "s"}`}
      className="inline-flex items-center gap-1 text-[0.6875rem] text-faint"
    >
      <Quote className="size-3" />
      {n}
    </span>
  );
}
