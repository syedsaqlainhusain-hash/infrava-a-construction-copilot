"use client";

import * as React from "react";
import Link from "next/link";
import {
  CalendarRange,
  Check,
  Circle,
  FileSearch,
  HardHat,
  Mail,
  Plus,
  Scale,
  Trash2,
  Users,
  type LucideIcon,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import {
  addPerson,
  createProject,
  getProjectSettings,
  getSetupCounts,
  importSheet,
  listMembers,
  listPeople,
  removeMember,
  setMember,
  setPersonPhone,
  updateProject,
  type Member,
  type Person,
  type ProjectSettings,
} from "@/lib/api";
import { PageHeader } from "./page-header";
import { useSession } from "./session";

const ROLES = [
  { id: "site_engineer", label: "Site engineer" },
  { id: "project_manager", label: "Project manager" },
  { id: "qs", label: "Quantity surveyor" },
  { id: "store_keeper", label: "Store keeper" },
  { id: "admin", label: "Project admin" },
];

const selectClass =
  "focus-ring h-10 rounded-xl border border-line-soft bg-ink-900/70 px-3 text-sm text-paper";

type Loaded = {
  projectId: string;
  settings: ProjectSettings;
  members: Member[];
  people: Person[];
  counts: { documents: number; boq: number; plan: number; norms: number } | null;
};

export function Setup() {
  const { me, project, projects } = useSession();
  const [loaded, setLoaded] = React.useState<Loaded | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [nonce, setNonce] = React.useState(0);
  const projectId = project?.id ?? null;
  const reload = React.useCallback(() => setNonce((n) => n + 1), []);

  React.useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    Promise.all([
      getProjectSettings(projectId),
      listMembers(projectId),
      listPeople(),
      getSetupCounts(projectId),
    ]).then(([settings, members, people, counts]) => {
      if (cancelled) return;
      if (!settings.ok) return setError(settings.error);
      setError(null);
      setLoaded({
        projectId,
        settings: settings.data,
        members: members.ok ? members.data : [],
        people: people.ok ? people.data : [],
        counts,
      });
    });
    return () => {
      cancelled = true;
    };
  }, [projectId, nonce]);

  const data = loaded && loaded.projectId === projectId ? loaded : null;
  const counts = data?.counts;

  return (
    <div>
      <PageHeader
        title="Project setup"
        lede={`${me?.company ? `${me.company}. ` : ""}What Infrava needs to know about your project. Do it in any order, and change it whenever you like.`}
      />
      {error ? (
        <p role="alert" className="pb-4 text-sm text-rose-400">
          {error}
        </p>
      ) : null}

      <div className="space-y-5">
        {data && projectId ? (
          <>
            <Checklist
              steps={[
                { label: "Documents", done: Boolean(counts?.documents) },
                { label: "BOQ", done: Boolean(counts?.boq) },
                { label: "Work plan", done: Boolean(counts?.plan) },
                { label: "Material norms", done: Boolean(counts?.norms) },
                { label: "Team", done: data.members.length > 0 },
                { label: "Report emails", done: data.settings.report_recipients.length > 0 },
              ]}
            />
            <Details key={`details-${projectId}`} settings={data.settings} onSaved={reload} />
            <Section icon={FileSearch} title="Documents and BOQ">
              <p className="text-[0.875rem] leading-relaxed text-dim">
                {counts
                  ? `${counts.documents} documents and ${counts.boq} BOQ items so far. `
                  : ""}
                Upload drawings, specifications, the contract and the BOQ. Questions are answered
                from these and nothing else.
              </p>
              <Link
                href="/app/documents"
                className="focus-ring mt-3 inline-block rounded text-[0.875rem] text-brass-300 hover:text-paper"
              >
                Go to Documents
              </Link>
            </Section>
            <SheetImport
              key={`plan-${projectId}`}
              icon={CalendarRange}
              title="Work plan"
              kind="plan"
              projectId={projectId}
              count={counts?.plan ?? 0}
              unit="planned quantities"
              why="The daily report compares work done with this."
              columns={["Date", "Activity", "Quantity", "Unit"]}
              onSaved={reload}
            />
            <SheetImport
              key={`norms-${projectId}`}
              icon={Scale}
              title="Material norms"
              kind="norms"
              projectId={projectId}
              count={counts?.norms ?? 0}
              unit="norms"
              why="How much material one unit of work should use, from your mix design or rate analysis. Wastage is measured against this."
              columns={["Activity", "Material", "Norm", "Unit", "Work unit"]}
              onSaved={reload}
            />
            <Team
              key={`team-${projectId}`}
              projectId={projectId}
              members={data.members}
              people={data.people}
              isAdmin={Boolean(me?.is_admin)}
              isDemo={Boolean(me?.is_demo)}
              onChanged={reload}
            />
            <Recipients
              key={`recipients-${projectId}`}
              settings={data.settings}
              onSaved={reload}
            />
          </>
        ) : projectId && !error ? (
          <div className="h-40 animate-pulse rounded-2xl bg-surface-2" />
        ) : null}
        {me?.is_admin ? <NewProject first={projects.length === 0} /> : null}
      </div>
    </div>
  );
}

function Section({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <Card>
      <CardHeader className="flex-row items-center gap-2.5">
        <Icon className="size-4 text-brass-300" />
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function Checklist({ steps }: { steps: { label: string; done: boolean }[] }) {
  return (
    <Card>
      <CardContent className="p-5">
        <ul className="flex flex-wrap gap-x-6 gap-y-2.5">
          {steps.map((s) => (
            <li
              key={s.label}
              className={`flex items-center gap-2 text-[0.8125rem] ${s.done ? "text-paper" : "text-faint"}`}
            >
              {s.done ? (
                <Check className="size-4 text-teal-400" aria-hidden />
              ) : (
                <Circle className="size-4" aria-hidden />
              )}
              {s.label}
              <span className="sr-only">{s.done ? "done" : "not done"}</span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

type Note = { ok: boolean; text: string } | null;

function NoteLine({ note }: { note: Note }) {
  if (!note) return null;
  return (
    <p
      role={note.ok ? "status" : "alert"}
      className={`mt-3 text-[0.8125rem] ${note.ok ? "text-teal-400" : "text-rose-400"}`}
    >
      {note.text}
    </p>
  );
}

function Details({ settings, onSaved }: { settings: ProjectSettings; onSaved: () => void }) {
  const { refresh } = useSession();
  const [name, setName] = React.useState(settings.name);
  const [location, setLocation] = React.useState(settings.location ?? "");
  const [client, setClient] = React.useState(settings.client ?? "");
  const [note, setNote] = React.useState<Note>(null);
  const [busy, setBusy] = React.useState(false);

  return (
    <Section icon={HardHat} title="Project">
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          const res = await updateProject(settings.id, { name: name.trim(), location, client });
          setBusy(false);
          setNote(res.ok ? { ok: true, text: "Saved." } : { ok: false, text: res.error });
          if (!res.ok) return;
          if (res.data.name !== settings.name) refresh(); // the sidebar shows the name
          else onSaved();
        }}
      >
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="space-y-1.5">
            <Label htmlFor="setup-name">Name</Label>
            <Input
              id="setup-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={200}
              required
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="setup-location">Location</Label>
            <Input
              id="setup-location"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="setup-client">Client</Label>
            <Input id="setup-client" value={client} onChange={(e) => setClient(e.target.value)} />
          </div>
        </div>
        <Button type="submit" size="sm" variant="secondary" className="mt-4" disabled={busy}>
          Save
        </Button>
        <NoteLine note={note} />
      </form>
    </Section>
  );
}

function SheetImport({
  icon,
  title,
  kind,
  projectId,
  count,
  unit,
  why,
  columns,
  onSaved,
}: {
  icon: LucideIcon;
  title: string;
  kind: "plan" | "norms";
  projectId: string;
  count: number;
  unit: string;
  why: string;
  columns: string[];
  onSaved: () => void;
}) {
  const [note, setNote] = React.useState<Note>(null);
  const [busy, setBusy] = React.useState(false);
  const input = React.useRef<HTMLInputElement>(null);

  // Headings only: an example row would be imported as a real figure.
  const template = () => {
    const url = URL.createObjectURL(new Blob([`${columns.join(",")}\r\n`], { type: "text/csv" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `${kind}-template.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <Section icon={icon} title={title}>
      <p className="text-[0.875rem] leading-relaxed text-dim">
        {count ? `${count} ${unit} so far. ` : ""}
        {why}
      </p>
      <p className="mt-2 text-[0.8125rem] text-faint">
        Excel or CSV with these columns: {columns.join(", ")}.
      </p>
      <div className="mt-4 flex flex-wrap gap-2">
        <input
          ref={input}
          type="file"
          accept=".xlsx,.xlsm,.csv"
          className="sr-only"
          tabIndex={-1}
          aria-label={`${title} file`}
          onChange={async (e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (!file) return;
            setBusy(true);
            setNote(null);
            const res = await importSheet(projectId, kind, file);
            setBusy(false);
            setNote(
              res.ok
                ? { ok: true, text: `Read ${res.data.saved} rows from ${file.name}.` }
                : { ok: false, text: res.error },
            );
            if (res.ok) onSaved();
          }}
        />
        <Button size="sm" variant="secondary" disabled={busy} onClick={() => input.current?.click()}>
          {busy ? "Reading…" : "Upload file"}
        </Button>
        <Button size="sm" variant="ghost" onClick={template}>
          Download a blank template
        </Button>
      </div>
      <NoteLine note={note} />
    </Section>
  );
}

function Team({
  projectId,
  members,
  people,
  isAdmin,
  isDemo,
  onChanged,
}: {
  projectId: string;
  members: Member[];
  people: Person[];
  isAdmin: boolean;
  isDemo: boolean;
  onChanged: () => void;
}) {
  const [note, setNote] = React.useState<Note>(null);
  const [busy, setBusy] = React.useState(false);
  const [existing, setExisting] = React.useState("");
  const others = people.filter((p) => !members.some((m) => m.user_id === p.id));

  const run = async (
    action: () => Promise<{ ok: true } | { ok: false; error: string }>,
    done: string,
  ) => {
    setBusy(true);
    const res = await action();
    setBusy(false);
    setNote(res.ok ? { ok: true, text: done } : { ok: false, text: res.error });
    onChanged();
    return res.ok;
  };

  return (
    <Section icon={Users} title="Team">
      {isDemo ? (
        <p className="pb-3 text-[0.8125rem] text-brass-200">
          The demo is for one person. With a pilot you can add your whole team.
        </p>
      ) : null}
      {members.length ? (
        <ul className="space-y-2">
          {members.map((m) => (
            <li
              key={m.user_id}
              className="flex flex-wrap items-center gap-3 rounded-xl border border-line-soft bg-ink-900/50 px-3.5 py-2.5"
            >
              <span className="min-w-40 flex-1">
                <span className="block text-[0.875rem] text-paper">{m.name}</span>
                <span className="block text-[0.75rem] text-faint">{m.email}</span>
              </span>
              <PhoneField
                key={m.phone ?? ""}
                member={m}
                canEdit={isAdmin && !isDemo}
                onSave={(phone) =>
                  run(() => setPersonPhone(m.user_id, phone), `Saved ${m.name}'s mobile number.`)
                }
              />
              <select
                aria-label={`Role of ${m.name}`}
                className={selectClass}
                value={m.role}
                disabled={busy}
                onChange={(e) =>
                  void run(
                    () => setMember(projectId, m.user_id, e.target.value),
                    `${m.name}'s role was changed.`,
                  )
                }
              >
                {ROLES.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.label}
                  </option>
                ))}
              </select>
              <Button
                size="icon"
                variant="ghost"
                disabled={busy}
                aria-label={`Take ${m.name} off this project`}
                title="Take off this project"
                onClick={() =>
                  void run(
                    () => removeMember(projectId, m.user_id),
                    `${m.name} is off this project.`,
                  )
                }
              >
                <Trash2 />
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-[0.875rem] text-dim">Nobody has been added to this project yet.</p>
      )}

      {others.length ? (
        <form
          className="mt-4 flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const role = String(new FormData(e.currentTarget).get("role"));
            void run(() => setMember(projectId, existing, role), "Added to the project.").then(
              (ok) => ok && setExisting(""),
            );
          }}
        >
          <select
            aria-label="Someone already in your company"
            className={selectClass}
            value={existing}
            onChange={(e) => setExisting(e.target.value)}
            required
          >
            <option value="">Someone already in your company</option>
            {others.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          <RoleSelect />
          <Button type="submit" size="sm" variant="secondary" disabled={busy || !existing}>
            Add to project
          </Button>
        </form>
      ) : null}

      {isAdmin && !isDemo ? (
        <form
          className="mt-5 border-t border-line-soft pt-4"
          onSubmit={async (e) => {
            e.preventDefault();
            const form = e.currentTarget;
            const f = new FormData(form);
            const name = String(f.get("name")).trim();
            const ok = await run(async () => {
              const person = await addPerson({
                name,
                email: String(f.get("email")).trim(),
                phone: String(f.get("phone")).trim() || undefined,
              });
              if (!person.ok) return person;
              return setMember(projectId, person.data.id, String(f.get("role")));
            }, `${name} was added. They get in by signing in with that email.`);
            if (ok) form.reset();
          }}
        >
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="space-y-1.5">
              <Label htmlFor="team-name">Name</Label>
              <Input id="team-name" name="name" maxLength={200} required />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="team-email">Email</Label>
              <Input id="team-email" name="email" type="email" required />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="team-phone">Mobile for Telegram</Label>
              <Input id="team-phone" name="phone" type="tel" placeholder="98765 43210" />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="team-role">Role</Label>
              <RoleSelect id="team-role" />
            </div>
          </div>
          <Button type="submit" size="sm" className="mt-4" disabled={busy}>
            <Plus />
            Add person
          </Button>
        </form>
      ) : null}
      <NoteLine note={note} />
      <p className="mt-4 text-[0.75rem] leading-relaxed text-faint">
        To send updates from site, a person opens the Infrava bot in Telegram and shares their own
        number. It has to match the mobile number here.
      </p>
    </Section>
  );
}

function RoleSelect({ id }: { id?: string }) {
  return (
    <select
      id={id}
      name="role"
      className={id ? `${selectClass} w-full` : selectClass}
      defaultValue="site_engineer"
      aria-label={id ? undefined : "Role"}
    >
      {ROLES.map((r) => (
        <option key={r.id} value={r.id}>
          {r.label}
        </option>
      ))}
    </select>
  );
}

function PhoneField({
  member,
  canEdit,
  onSave,
}: {
  member: Member;
  canEdit: boolean;
  onSave: (phone: string) => Promise<boolean>;
}) {
  const [value, setValue] = React.useState(member.phone ?? "");
  if (!canEdit) {
    return (
      <span className="tabular text-[0.8125rem] text-dim">
        {member.phone || "No mobile number"}
      </span>
    );
  }
  return (
    <form
      className="flex items-center gap-1.5"
      onSubmit={(e) => {
        e.preventDefault();
        void onSave(value.trim());
      }}
    >
      <Input
        aria-label={`Mobile number of ${member.name}`}
        className="w-40"
        type="tel"
        placeholder="Mobile number"
        value={value}
        onChange={(e) => setValue(e.target.value)}
      />
      {value.trim() !== (member.phone ?? "") ? (
        <Button type="submit" size="sm" variant="secondary">
          Save
        </Button>
      ) : null}
    </form>
  );
}

function Recipients({ settings, onSaved }: { settings: ProjectSettings; onSaved: () => void }) {
  const [emails, setEmails] = React.useState(settings.report_recipients.join(", "));
  const [reminders, setReminders] = React.useState(settings.reminders);
  const [note, setNote] = React.useState<Note>(null);
  const [busy, setBusy] = React.useState(false);

  return (
    <Section icon={Mail} title="Daily report">
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          const res = await updateProject(settings.id, {
            report_recipients: emails.split(/[\s,;]+/).filter(Boolean),
            reminders,
          });
          setBusy(false);
          setNote(
            res.ok
              ? { ok: true, text: "Saved." }
              : {
                  ok: false,
                  text: res.error.startsWith("422")
                    ? "One of those is not a valid email address."
                    : res.error,
                },
          );
          if (res.ok) onSaved();
        }}
      >
        <Label htmlFor="setup-recipients">Email the approved report to</Label>
        <Input
          id="setup-recipients"
          className="mt-1.5"
          value={emails}
          onChange={(e) => setEmails(e.target.value)}
          placeholder="client@company.in, consultant@company.in"
        />
        <p className="mt-2 text-[0.75rem] text-faint">
          Separate addresses with commas. Nothing is sent until someone on your team approves the
          report.
        </p>
        <label className="mt-4 flex items-center gap-2.5 text-[0.875rem] text-dim">
          <input
            type="checkbox"
            className="focus-ring size-4 accent-brass"
            checked={reminders}
            onChange={(e) => setReminders(e.target.checked)}
          />
          Remind the team on Telegram when a day&apos;s update or approval is missing
        </label>
        <Button type="submit" size="sm" variant="secondary" className="mt-4" disabled={busy}>
          Save
        </Button>
        <NoteLine note={note} />
      </form>
    </Section>
  );
}

function NewProject({ first }: { first: boolean }) {
  const { refresh, selectProject } = useSession();
  const [note, setNote] = React.useState<Note>(null);
  const [busy, setBusy] = React.useState(false);
  return (
    <Section icon={Plus} title={first ? "Your first project" : "Add another project"}>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget);
          setBusy(true);
          const res = await createProject({
            name: String(f.get("name")).trim(),
            location: String(f.get("location")).trim() || undefined,
          });
          setBusy(false);
          if (!res.ok) return setNote({ ok: false, text: res.error });
          selectProject(res.data.id);
          refresh();
        }}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="new-project-name">Name</Label>
            <Input id="new-project-name" name="name" maxLength={200} required />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="new-project-location">Location</Label>
            <Input id="new-project-location" name="location" />
          </div>
        </div>
        <Button type="submit" size="sm" variant="secondary" className="mt-4" disabled={busy}>
          Create project
        </Button>
        <NoteLine note={note} />
      </form>
    </Section>
  );
}
