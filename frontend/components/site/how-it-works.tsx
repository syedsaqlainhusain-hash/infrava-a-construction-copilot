"use client";

import { motion } from "motion/react";
import { Mic, Workflow, Calculator, UserCheck } from "lucide-react";
import { SectionHeading } from "@/components/ui/section";
import { ColumnView } from "@/components/three/column-view";

const steps = [
  {
    icon: Mic,
    title: "Site speaks",
    body: "A site engineer sends a voice note on WhatsApp: “L7 slab cast ho gaya, 142 cube, 28 cement bags issue kiye.” Photos of challans come with it.",
  },
  {
    icon: Workflow,
    title: "Coordinator routes",
    body: "The message is transcribed and classified. Work done goes to the daily report; the issued quantities go to reconciliation; a drawing question goes to documents.",
  },
  {
    icon: Calculator,
    title: "Python does the maths",
    body: "Theoretical consumption = work done × your consumption norms. Actual = opening + received − closing. The model never invents a number; it only copies what the source says.",
  },
  {
    icon: UserCheck,
    title: "A person approves",
    body: "The draft DPR and any flagged variance land in the approval queue. Nothing is sent, and no budget moves, until your engineer signs it off.",
  },
];

export function HowItWorks() {
  return (
    <section id="how" className="relative scroll-mt-24 overflow-hidden py-24 sm:py-32">
      <div
        aria-hidden
        className="absolute inset-0 grid-blueprint opacity-[0.55] [mask-image:radial-gradient(70%_60%_at_50%_40%,black,transparent)]"
      />

      <div className="relative mx-auto max-w-6xl px-5 sm:px-6">
        <div className="grid gap-14 lg:grid-cols-[1.05fr_0.95fr] lg:items-center">
          <div>
            <SectionHeading
              eyebrow="How it works"
              title={
                <>
                  From a voice note on site to a <span className="text-gradient">number you can defend.</span>
                </>
              }
              lede="Four steps, in the order they happen on a real project day."
            />

            <ol className="mt-12 space-y-0">
              {steps.map((s, i) => (
                <motion.li
                  key={s.title}
                  initial={{ opacity: 0, x: -18 }}
                  whileInView={{ opacity: 1, x: 0 }}
                  viewport={{ once: true, margin: "-60px" }}
                  transition={{ delay: i * 0.08, duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
                  className="relative flex gap-5 pb-9 last:pb-0"
                >
                  {i < steps.length - 1 ? (
                    <span
                      aria-hidden
                      className="absolute top-11 left-[1.3125rem] h-[calc(100%-2.75rem)] w-px bg-gradient-to-b from-line to-transparent"
                    />
                  ) : null}

                  <span className="relative z-10 grid size-11 shrink-0 place-items-center rounded-xl border border-line-soft bg-ink-900 shadow-[0_8px_24px_-12px_rgba(0,0,0,0.9)]">
                    <s.icon className="size-[1.1rem] text-brass-300" />
                  </span>

                  <div className="pt-1">
                    <div className="flex items-baseline gap-2.5">
                      <span className="tabular text-[0.6875rem] text-brass/70">
                        0{i + 1}
                      </span>
                      <h3 className="font-display text-[1.0625rem] font-semibold text-paper">
                        {s.title}
                      </h3>
                    </div>
                    <p className="mt-2 max-w-md text-[0.9375rem] leading-relaxed text-dim">
                      {s.body}
                    </p>
                  </div>
                </motion.li>
              ))}
            </ol>
          </div>

          <div className="relative">
            <div className="surface-card relative aspect-square overflow-hidden rounded-[2rem] sm:aspect-[4/5]">
              <ColumnView className="absolute inset-0" />
              <div className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-ink-950 via-ink-950/70 to-transparent p-6 pt-20">
                <div className="tabular text-[0.6875rem] tracking-[0.14em] text-brass/80 uppercase">
                  C3 · Column 300×300 · M25
                </div>
                <p className="mt-2 text-sm leading-relaxed text-dim">
                  8 bars of 16ø, stirrups at 150 c/c — read from the structural drawing, cited to
                  revision and sheet. The pour is measured, not estimated.
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
