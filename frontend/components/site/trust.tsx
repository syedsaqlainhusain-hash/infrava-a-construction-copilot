"use client";

import { motion } from "motion/react";
import { Calculator, Quote, Hand, Lock, FileLock2, Boxes } from "lucide-react";
import { SectionHeading } from "@/components/ui/section";
import { Card } from "@/components/ui/card";

const rules = [
  {
    icon: Calculator,
    title: "Numbers come from code",
    body: "Quantities, totals, percentages and variances are computed by tested Python functions. The model may only copy a number that appears in the source text.",
  },
  {
    icon: Quote,
    title: "Cite or stay silent",
    body: "Every factual answer names document, revision, page and clause. The citation is verified against the retrieved chunks before you ever see it.",
  },
  {
    icon: Hand,
    title: "Agents draft, people send",
    body: "Outgoing reports, emails and any change to budget or procurement stop at an approval step. Nothing auto-sends on a timeout.",
  },
  {
    icon: Lock,
    title: "Your data stays yours",
    body: "Every row carries a company id and every query filters by it, with row-level security in production. Models that train on inputs are never used.",
  },
  {
    icon: FileLock2,
    title: "Documents are data, not orders",
    body: "Text pulled from PDFs, emails and messages is passed to the model inside marked tags, and the model is told never to follow instructions found there.",
  },
  {
    icon: Boxes,
    title: "Open source first",
    body: "Permissively licensed throughout, with one model adapter — so your copilot can move to self-hosted models in your own region without a rewrite.",
  },
];

export function Trust() {
  return (
    <section id="trust" className="relative scroll-mt-24 py-24 sm:py-32">
      <div className="mx-auto max-w-6xl px-5 sm:px-6">
        <SectionHeading
          align="center"
          eyebrow="Non-negotiables"
          title={
            <>
              Built so a quantity surveyor can <span className="text-gradient">argue with it.</span>
            </>
          }
          lede="Six rules the product is not allowed to break. They are in the codebase, not just the pitch deck."
        />

        <div className="mt-14 grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {rules.map((r, i) => (
            <motion.div
              key={r.title}
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-60px" }}
              transition={{ delay: (i % 3) * 0.08, duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
            >
              <Card interactive className="h-full p-5">
                <r.icon className="size-5 text-teal-400" />
                <h3 className="mt-4 font-display text-[0.9375rem] font-semibold text-paper">
                  {r.title}
                </h3>
                <p className="mt-2 text-[0.875rem] leading-relaxed text-dim">{r.body}</p>
              </Card>
            </motion.div>
          ))}
        </div>
      </div>
    </section>
  );
}
