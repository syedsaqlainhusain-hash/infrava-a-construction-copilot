"use client";

import * as React from "react";
import { Camera } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { getUpdateFile, type SiteUpdate } from "@/lib/api";

/** Everything site sent for the day, photos included, as it was sent. */
export function SiteUpdates({ projectId, updates }: { projectId: string; updates: SiteUpdate[] }) {
  if (!updates.length) return null;
  return (
    <Card>
      <CardHeader className="flex-row items-center gap-2.5">
        <Camera className="size-4 text-brass-300" />
        <CardTitle className="text-[0.9375rem]">From site</CardTitle>
      </CardHeader>
      <CardContent>
        <ul className="space-y-2">
          {updates.map((u) => (
            <li
              key={u.id}
              className="rounded-xl border border-line-soft bg-ink-900/50 px-3.5 py-3"
            >
              <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1">
                <span className="text-[0.8125rem] font-medium text-paper">
                  {u.sender ?? "Site"}
                </span>
                <span className="tabular text-[0.6875rem] text-faint">
                  {new Date(u.received_at).toLocaleTimeString("en-IN", {
                    timeZone: "Asia/Kolkata",
                    hour: "numeric",
                    minute: "2-digit",
                  })}{" "}
                  · {u.channel}
                </span>
                {u.excluded ? <Badge tone="neutral">Left out of the report</Badge> : null}
              </div>
              {u.text ? (
                <p className="mt-1.5 text-[0.875rem] leading-relaxed text-dim">{u.text}</p>
              ) : null}
              {u.kind === "photo" && u.file_url ? (
                <SitePhoto projectId={projectId} update={u} />
              ) : null}
            </li>
          ))}
        </ul>
        {updates.some((u) => u.kind === "photo" && !u.text) ? (
          <p className="pt-3 text-[0.75rem] leading-relaxed text-faint">
            Photos are kept with the day but not read yet. Work, labour and material reach the
            report from messages and voice notes.
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}

function SitePhoto({ projectId, update }: { projectId: string; update: SiteUpdate }) {
  const [src, setSrc] = React.useState<string | null>(null);
  const [failed, setFailed] = React.useState(false);

  React.useEffect(() => {
    let cancelled = false;
    let url: string | null = null;
    getUpdateFile(projectId, update.id).then((res) => {
      if (cancelled) return;
      if (!res.ok) return setFailed(true);
      url = URL.createObjectURL(res.data);
      setSrc(url);
    });
    return () => {
      cancelled = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [projectId, update.id]);

  if (failed) {
    return <p className="mt-2 text-[0.75rem] text-rose-400">This photo could not be loaded.</p>;
  }
  if (!src) return <div className="mt-2.5 h-40 w-56 animate-pulse rounded-lg bg-surface-3" />;
  return (
    <a
      href={src}
      target="_blank"
      rel="noreferrer"
      className="focus-ring mt-2.5 inline-block rounded-lg"
    >
      {/* A blob from our own API: next/image cannot fetch it, having no session token. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={src}
        alt={update.text || `Photo from ${update.sender ?? "site"}`}
        className="max-h-72 max-w-full rounded-lg border border-line-soft"
      />
    </a>
  );
}
