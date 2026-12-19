"use client";

import * as React from "react";
import { Building2, Check, Copy, Download, Inbox, Mail, Phone } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import {
  approvePilot,
  declinePilot,
  downloadPilots,
  listPilots,
  type PilotRequest,
} from "@/lib/api";
import { PageHeader } from "./page-header";
import { useSession } from "./session";

const TONE = { new: "brass", approved: "teal", declined: "neutral" } as const;

/** What to send the customer. Written here, sent by a person. */
function welcome(r: PilotRequest) {
  return (
    `Hello ${r.contact_name},\n\n` +
    `Your Infrava pilot for ${r.company_name} is ready.\n\n` +
    `1. Open ${window.location.origin}/login\n` +
    `2. Sign in or sign up with this email: ${r.email}\n` +
    `3. Open "Project setup" to add your documents, plan and team for ${r.project_name}.\n\n` +
    "Reply here if anything does not work."
  );
}

export function Pilots() {
  const { me } = useSession();
  const [rows, setRows] = React.useState<PilotRequest[] | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const owner = Boolean(me?.is_platform_owner);

  React.useEffect(() => {
    if (!owner) return;
    let cancelled = false;
    listPilots().then((res) => {
      if (cancelled) return;
      if (res.ok) setRows(res.data);
      else setError(res.error);
    });
    return () => {
      cancelled = true;
    };
  }, [owner]);

  if (!owner) {
    return <p className="text-sm text-dim">This page is for the people who run Infrava.</p>;
  }

  const replace = (next: PilotRequest) =>
    setRows((old) => old?.map((r) => (r.id === next.id ? next : r)) ?? null);

  return (
    <div>
      <PageHeader
        title="Pilot requests"
        lede="Approving a request creates that company, with its own empty project. The person who asked becomes its admin and gets in by signing in with the same email."
        actions={
          <Button
            variant="secondary"
            size="sm"
            onClick={async () => {
              const res = await downloadPilots();
              if (!res.ok) setError(res.error);
            }}
          >
            <Download />
            Download Excel
          </Button>
        }
      />
      {error ? (
        <p role="alert" className="pb-4 text-sm text-rose-400">
          {error}
        </p>
      ) : null}
      {rows?.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center gap-3 p-10 text-center">
            <Inbox className="size-6 text-faint" />
            <p className="text-sm text-dim">
              No requests yet. They appear here when someone fills in the pilot form on your site.
            </p>
          </CardContent>
        </Card>
      ) : null}
      <div className="space-y-4">
        {rows?.map((r) => (
          <RequestCard key={r.id} request={r} onChange={replace} />
        ))}
      </div>
    </div>
  );
}

function RequestCard({
  request: r,
  onChange,
}: {
  request: PilotRequest;
  onChange: (r: PilotRequest) => void;
}) {
  const [company, setCompany] = React.useState(r.company_name);
  const [project, setProject] = React.useState(r.project_name);
  const [location, setLocation] = React.useState(r.location);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [copied, setCopied] = React.useState(false);
  const id = `pilot-${r.id}`;

  const run = async (action: () => ReturnType<typeof declinePilot>) => {
    setBusy(true);
    setError(null);
    const res = await action();
    setBusy(false);
    if (res.ok) onChange(res.data);
    else setError(res.error);
  };

  return (
    <Card>
      <CardContent className="p-5">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <Building2 className="size-4 text-brass-300" />
          <h3 className="font-display text-[0.9375rem] font-semibold text-paper">
            {r.company_name}
          </h3>
          <Badge tone={TONE[r.status]}>{r.status}</Badge>
          <span className="tabular ml-auto text-[0.75rem] text-faint">
            {new Date(r.created_at).toLocaleString("en-IN", {
              timeZone: "Asia/Kolkata",
              dateStyle: "medium",
              timeStyle: "short",
            })}
          </span>
        </div>
        <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[0.8125rem] text-dim">
          <span>
            {r.contact_name}
            {r.contact_role ? `, ${r.contact_role}` : ""}
          </span>
          <a
            href={`mailto:${r.email}`}
            className="focus-ring inline-flex items-center gap-1.5 rounded hover:text-paper"
          >
            <Mail className="size-3.5" />
            {r.email}
          </a>
          {r.phone ? (
            <span className="inline-flex items-center gap-1.5">
              <Phone className="size-3.5" />
              {r.phone}
            </span>
          ) : null}
        </p>

        {r.status === "approved" ? (
          <div className="mt-4 rounded-xl border border-teal/25 bg-teal/5 p-4">
            <p className="text-[0.8125rem] text-dim">
              Company created with the project {r.project_name}. Nothing has been sent to them. Send
              them this:
            </p>
            <p className="mt-3 text-[0.8125rem] leading-relaxed whitespace-pre-wrap text-paper">
              {welcome(r)}
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button
                size="sm"
                variant="secondary"
                onClick={async () => {
                  await navigator.clipboard.writeText(welcome(r));
                  setCopied(true);
                }}
              >
                {copied ? <Check /> : <Copy />}
                {copied ? "Copied" : "Copy message"}
              </Button>
              <a
                className="focus-ring inline-flex h-8 items-center gap-2 rounded-full px-3.5 text-[0.8125rem] text-dim hover:text-paper"
                href={`mailto:${r.email}?subject=${encodeURIComponent("Your Infrava pilot is ready")}&body=${encodeURIComponent(welcome(r))}`}
              >
                <Mail className="size-3.5" />
                Open in email
              </a>
            </div>
          </div>
        ) : (
          <form
            className="mt-4"
            onSubmit={(e) => {
              e.preventDefault();
              void run(() =>
                approvePilot(r.id, { company_name: company, project_name: project, location }),
              );
            }}
          >
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1.5">
                <Label htmlFor={`${id}-company`}>Company name</Label>
                <Input
                  id={`${id}-company`}
                  value={company}
                  onChange={(e) => setCompany(e.target.value)}
                  minLength={2}
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor={`${id}-project`}>Project name</Label>
                <Input
                  id={`${id}-project`}
                  value={project}
                  onChange={(e) => setProject(e.target.value)}
                  required
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor={`${id}-location`}>Location</Label>
                <Input
                  id={`${id}-location`}
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                />
              </div>
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              <Button type="submit" size="sm" disabled={busy}>
                <Check />
                Approve and create company
              </Button>
              {r.status === "new" ? (
                <Button
                  size="sm"
                  variant="ghost"
                  type="button"
                  disabled={busy}
                  onClick={() => void run(() => declinePilot(r.id))}
                >
                  Decline
                </Button>
              ) : null}
            </div>
          </form>
        )}
        {error ? (
          <p role="alert" className="mt-3 text-[0.8125rem] text-rose-400">
            {error}
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
