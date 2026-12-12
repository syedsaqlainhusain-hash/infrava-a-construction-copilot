import type { Metadata } from "next";
import Link from "next/link";
import { Mic, Image as ImageIcon, MessageSquare, Send } from "lucide-react";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  CardDescription,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ProgressBullets } from "@/components/app/progress-bullets";
import { PageHeader } from "@/components/app/page-header";
import { DEMO_DPR } from "@/lib/demo";

// This page renders inside the workspace session gate (components/app/session.tsx),
// which must ask the API who the signed-in user is before it shows anything. That
// check cannot be prefetched, so instant navigation is not achievable here and
// validating for it would only report a fact we already know.
export const instant = false;

export const metadata: Metadata = { title: "Daily reports" };

const SOURCE_ICON = [Mic, ImageIcon, MessageSquare];

export default function ReportsPage() {
  const totalPlanned = DEMO_DPR.manpower.reduce((n, m) => n + m.planned, 0);
  const totalActual = DEMO_DPR.manpower.reduce((n, m) => n + m.actual, 0);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Daily progress report"
        lede="Drafted from what site actually sent — voice notes, photos and messages — in your own report format, compared with plan. It is a draft until an engineer approves it."
        actions={
          <Link href="/app/approvals">
            <Button size="sm">
              <Send />
              Review and send
            </Button>
          </Link>
        }
      />

      <div className="grid gap-4 lg:grid-cols-[1.3fr_0.7fr]">
        <div className="space-y-4">
          <Card>
            <CardHeader className="flex-row items-start justify-between">
              <div>
                <CardTitle>
                  {DEMO_DPR.project} · {DEMO_DPR.date}
                </CardTitle>
                <CardDescription className="mt-1">
                  {DEMO_DPR.weather}
                </CardDescription>
              </div>
              <Badge tone="brass">Draft</Badge>
            </CardHeader>

            <CardContent>
              <h4 className="pb-4 text-[0.6875rem] font-medium tracking-[0.09em] text-faint uppercase">
                Progress against plan
              </h4>
              <ProgressBullets rows={DEMO_DPR.progress} />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Manpower</CardTitle>
              <CardDescription>
                {totalActual} on site against {totalPlanned} planned
              </CardDescription>
            </CardHeader>
            <CardContent>
              <table className="w-full text-left text-[0.8125rem]">
                <thead>
                  <tr className="border-b border-line-soft text-[0.6875rem] tracking-wide text-faint uppercase">
                    <th className="pb-2 font-medium">Trade</th>
                    <th className="pb-2 text-right font-medium">Planned</th>
                    <th className="pb-2 text-right font-medium">On site</th>
                    <th className="pb-2 text-right font-medium">Short</th>
                  </tr>
                </thead>
                <tbody>
                  {DEMO_DPR.manpower.map((m) => {
                    const short = m.planned - m.actual;
                    return (
                      <tr
                        key={m.trade}
                        className="border-b border-line-soft/50 last:border-0"
                      >
                        <td className="py-2.5 text-paper">{m.trade}</td>
                        <td className="tabular py-2.5 text-right text-dim">
                          {m.planned}
                        </td>
                        <td className="tabular py-2.5 text-right text-paper">
                          {m.actual}
                        </td>
                        <td
                          className={`tabular py-2.5 text-right ${short > 0 ? "text-brass-300" : "text-faint"}`}
                        >
                          {short > 0 ? `−${short}` : "—"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Issues and delays</CardTitle>
            </CardHeader>
            <CardContent>
              <ul className="space-y-3">
                {DEMO_DPR.issues.map((issue) => (
                  <li
                    key={issue}
                    className="flex gap-3 text-[0.875rem] leading-relaxed text-dim"
                  >
                    <span className="mt-[0.4375rem] size-1.5 shrink-0 rounded-full bg-brass" />
                    {issue}
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </div>

        <Card className="h-fit">
          <CardHeader>
            <CardTitle>Where this came from</CardTitle>
            <CardDescription>
              Every line in the draft traces back to something site sent.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {DEMO_DPR.sources.map((s, i) => {
              const Icon = SOURCE_ICON[i % SOURCE_ICON.length];
              return (
                <div
                  key={s.at}
                  className="rounded-xl border border-line-soft bg-ink-900/50 p-3.5"
                >
                  <div className="flex items-center gap-2 text-[0.6875rem] text-faint">
                    <Icon className="size-3.5 text-indigo-400" />
                    <span className="tabular">{s.at}</span>
                    <span className="truncate">· {s.from}</span>
                  </div>
                  <p className="mt-2 text-[0.8125rem] leading-relaxed text-dim">
                    “{s.text}”
                  </p>
                </div>
              );
            })}
            <p className="pt-1 text-[0.75rem] leading-relaxed text-faint">
              Quantities are stored exactly as site stated them. Totals and
              comparisons with plan are computed in the backend.
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
