"use client";

import * as React from "react";
import { motion } from "motion/react";
import { ArrowRight, Check } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { SectionHeading } from "@/components/ui/section";
import { requestPilot } from "@/lib/api";

const brings = [
  "Your daily progress report template",
  "One project's BOQ and consumption norms",
  "A WhatsApp export from a live site group",
];

export function Pilot() {
  const [sentTo, setSentTo] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields: Record<string, string> = {};
    new FormData(event.currentTarget).forEach((value, key) => {
      fields[key] = String(value);
    });
    setBusy(true);
    setError(null);
    const res = await requestPilot(fields);
    setBusy(false);
    if (res.ok) setSentTo(fields.email);
    else setError(res.error);
  }

  return (
    <section id="pilot" className="relative scroll-mt-24 py-24 sm:py-32">
      <div className="mx-auto max-w-6xl px-5 sm:px-6">
        <motion.div
          initial={{ opacity: 0, y: 24 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, margin: "-80px" }}
          transition={{ duration: 0.75, ease: [0.22, 1, 0.36, 1] }}
          className="surface-card relative overflow-hidden rounded-[2rem] px-6 py-12 sm:px-12 sm:py-16"
        >
          <div
            aria-hidden
            className="absolute -top-40 left-1/2 size-[36rem] -translate-x-1/2 rounded-full bg-[radial-gradient(circle,color-mix(in_oklab,var(--brass-500)_16%,transparent),transparent_65%)] animate-drift"
          />
          <div
            aria-hidden
            className="absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-brass/50 to-transparent"
          />

          <div className="relative grid gap-12 lg:grid-cols-[1fr_0.9fr] lg:items-start">
            <div>
              <SectionHeading
                eyebrow="Pilot cohort"
                title={
                  <>
                    Three contractors. <span className="text-gradient">One project each.</span>
                  </>
                }
                lede="We are taking a small first cohort of mid-size contractors, EPC firms and developers in India. Twelve weeks, one live project, your own documents — and a reconciliation you can put in front of your QS."
              />

              <ul className="mt-8 space-y-3">
                {brings.map((b) => (
                  <li key={b} className="flex items-start gap-3 text-[0.9375rem] text-dim">
                    <span className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full bg-teal/15">
                      <Check className="size-3 text-teal-400" />
                    </span>
                    {b}
                  </li>
                ))}
              </ul>
            </div>

            <div className="rounded-2xl border border-line-soft bg-ink-950/60 p-5 sm:p-6">
              {sentTo ? (
                <div className="flex min-h-56 flex-col items-center justify-center gap-3 text-center">
                  <span className="grid size-11 place-items-center rounded-full bg-teal/15">
                    <Check className="size-5 text-teal-400" />
                  </span>
                  <h3 className="font-display text-base font-semibold text-paper">
                    Request received
                  </h3>
                  <p className="max-w-xs text-[0.875rem] leading-relaxed text-dim">
                    We will look at it and reply to {sentTo}. Once it is approved, sign in with
                    that same email and your own company will be there, with your project in it.
                  </p>
                </div>
              ) : (
                <form onSubmit={onSubmit} className="space-y-4">
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="space-y-1.5">
                      <Label htmlFor="pilot-company">Company</Label>
                      <Input
                        id="pilot-company"
                        name="company_name"
                        placeholder="Shreeji Infra Pvt Ltd"
                        autoComplete="organization"
                        minLength={2}
                        maxLength={200}
                        required
                      />
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="pilot-project">Project name</Label>
                      <Input
                        id="pilot-project"
                        name="project_name"
                        placeholder="Skyline Tower 3"
                        maxLength={200}
                        required
                      />
                    </div>
                  </div>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="space-y-1.5">
                      <Label htmlFor="pilot-name">Your name</Label>
                      <Input
                        id="pilot-name"
                        name="contact_name"
                        autoComplete="name"
                        minLength={2}
                        maxLength={200}
                        required
                      />
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="pilot-role">Your role</Label>
                      <Input
                        id="pilot-role"
                        name="contact_role"
                        placeholder="Project Manager"
                        autoComplete="organization-title"
                        maxLength={100}
                      />
                    </div>
                  </div>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="space-y-1.5">
                      <Label htmlFor="pilot-email">Work email</Label>
                      <Input
                        id="pilot-email"
                        name="email"
                        type="email"
                        placeholder="you@company.in"
                        autoComplete="email"
                        required
                      />
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="pilot-phone">Mobile (optional)</Label>
                      <Input
                        id="pilot-phone"
                        name="phone"
                        type="tel"
                        autoComplete="tel"
                        maxLength={30}
                      />
                    </div>
                  </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="pilot-location">Project location</Label>
                      <Input
                        id="pilot-location"
                        name="location"
                        placeholder="Pune"
                        maxLength={200}
                      />
                    </div>
                  {/* For form-filling bots only: off screen, and skipped by keyboards. */}
                  <div aria-hidden className="absolute left-[-9999px]">
                    <input name="website" tabIndex={-1} autoComplete="off" />
                  </div>
                  {error ? (
                    <p role="alert" className="text-[0.8125rem] text-rose-400">
                      {error}
                    </p>
                  ) : null}
                  <Button type="submit" size="lg" className="mt-2 w-full" disabled={busy}>
                    {busy ? "Sending…" : "Request a pilot slot"}
                    {busy ? null : <ArrowRight />}
                  </Button>
                  <p className="text-center text-[0.75rem] text-faint">
                    We reply within two working days.
                  </p>
                </form>
              )}
            </div>
          </div>
        </motion.div>
      </div>
    </section>
  );
}
