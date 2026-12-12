import Link from "next/link";
import { ArrowUpRight, CloudSun, HardHat } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { StatTile } from "@/components/app/stat-tile";
import { ProgressBullets } from "@/components/app/progress-bullets";
import { ActivityFeed } from "@/components/app/feed";
import { PageHeader } from "@/components/app/page-header";
import { DemoNotice } from "@/components/app/api-status";
import { SiteView } from "@/components/three/site-view";
import { DEMO_APPROVALS, DEMO_DPR } from "@/lib/demo";

// This page renders inside the workspace session gate (components/app/session.tsx),
// which must ask the API who the signed-in user is before it shows anything. That
// check cannot be prefetched, so instant navigation is not achievable here and
// validating for it would only report a fact we already know.
export const instant = false;

export default function OverviewPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Riverside — Tower B"
        lede="10 December 2026 · day 214 of 420 · 7 of 14 floors cast"
        actions={
          <Link href="/app/copilot">
            <Button size="sm">
              Ask the copilot
              <ArrowUpRight />
            </Button>
          </Link>
        }
      />

      <DemoNotice />

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatTile
          label="Floors cast"
          value="7 of 14"
          delta={1}
          deltaNote="floor this week"
          trend={[2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7]}
          accent="var(--viz-2)"
        />
        <StatTile
          label="Progress against plan"
          value="94.7"
          unit="%"
          delta={-1.8}
          deltaNote="vs last week"
          upIsGood
          trend={[97, 98, 96, 96, 95, 97, 96, 95, 95, 96, 95, 94.7]}
          accent="var(--viz-3)"
        />
        <StatTile
          label="Open variance flags"
          value={1}
          deltaNote="cement, +4.74%"
          upIsGood={false}
          accent="var(--viz-4)"
        />
        <StatTile
          label="Waiting on approval"
          value={DEMO_APPROVALS.length}
          deltaNote="oldest 1 d 4 h"
          upIsGood={false}
          accent="var(--viz-1)"
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-[1.25fr_0.75fr]">
        <Card className="overflow-hidden">
          <div className="relative h-72 sm:h-80">
            <SiteView
              variant="compact"
              castFloors={7}
              className="absolute inset-0"
            />
            <div className="pointer-events-none absolute inset-x-0 bottom-0 flex flex-wrap items-end justify-between gap-3 bg-gradient-to-t from-ink-950 via-ink-950/70 to-transparent p-5 pt-16">
              <div>
                <div className="flex items-center gap-2 text-[0.6875rem] tracking-[0.12em] text-brass/80 uppercase">
                  <HardHat className="size-3.5" />
                  Live site model
                </div>
                <p className="mt-1.5 max-w-sm text-[0.8125rem] leading-relaxed text-dim">
                  Cast slabs up to L7, shuttering at L8–L9, rebar above. The
                  model reflects the daily reports your team has approved.
                </p>
              </div>
              <div className="flex items-center gap-2 text-[0.75rem] text-faint">
                <CloudSun className="size-4 text-brass-300" />
                {DEMO_DPR.weather}
              </div>
            </div>
          </div>

          <CardContent className="pt-5">
            <div className="flex items-baseline justify-between gap-3 pb-4">
              <CardTitle>Today against plan</CardTitle>
              <span className="text-[0.75rem] text-faint">
                from the 10 Dec daily report
              </span>
            </div>
            <ProgressBullets rows={DEMO_DPR.progress} />
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader className="flex-row items-center justify-between">
              <CardTitle>What the agents did</CardTitle>
              <Badge tone="neutral">today</Badge>
            </CardHeader>
            <CardContent>
              <ActivityFeed />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Waiting on you</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2.5">
              {DEMO_APPROVALS.slice(0, 3).map((a) => (
                <Link
                  key={a.id}
                  href="/app/approvals"
                  className="focus-ring block rounded-xl border border-line-soft bg-ink-900/50 p-3 transition-colors hover:border-brass/25 hover:bg-surface-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[0.6875rem] tracking-wide text-faint uppercase">
                      {a.kind}
                    </span>
                    <span className="tabular text-[0.6875rem] text-faint">
                      {a.waitingFor}
                    </span>
                  </div>
                  <p className="mt-1 truncate text-[0.8125rem] text-paper">
                    {a.title}
                  </p>
                </Link>
              ))}
              <Link href="/app/approvals" className="block pt-1">
                <Button variant="secondary" size="sm" className="w-full">
                  Open the approval queue
                </Button>
              </Link>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
