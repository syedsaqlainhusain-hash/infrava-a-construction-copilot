"use client";

import * as React from "react";
import { motion } from "motion/react";
import { ArrowRight, Check } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { SectionHeading } from "@/components/ui/section";

const brings = [
  "Your daily progress report template",
  "One project's BOQ and consumption norms",
  "A WhatsApp export from a live site group",
];

export function Pilot() {
  const [sent, setSent] = React.useState(false);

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
              {sent ? (
                <div className="flex min-h-56 flex-col items-center justify-center gap-3 text-center">
                  <span className="grid size-11 place-items-center rounded-full bg-teal/15">
                    <Check className="size-5 text-teal-400" />
                  </span>
                  <h3 className="font-display text-base font-semibold text-paper">
                    Noted, thank you.
                  </h3>
                  <p className="max-w-xs text-[0.875rem] leading-relaxed text-dim">
                    Nothing was sent anywhere — this form is still a mock-up while the backend
                    pilot endpoint is built.
                  </p>
                </div>
              ) : (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    setSent(true);
                  }}
                  className="space-y-4"
                >
                  <div className="space-y-1.5">
                    <Label htmlFor="company">Company</Label>
                    <Input id="company" name="company" placeholder="Shreeji Infra Pvt Ltd" required />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="name">Your name and role</Label>
                    <Input id="name" name="name" placeholder="Project Manager" required />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="email">Work email</Label>
                    <Input id="email" name="email" type="email" placeholder="you@company.in" required />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="project">Live project to pilot on</Label>
                    <Input id="project" name="project" placeholder="Residential tower, 14 floors, Pune" />
                  </div>
                  <Button type="submit" size="lg" className="mt-2 w-full">
                    Request a pilot slot
                    <ArrowRight />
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
