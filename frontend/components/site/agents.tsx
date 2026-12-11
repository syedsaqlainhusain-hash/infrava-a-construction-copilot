"use client";

import { motion } from "motion/react";
import { FileSearch, ClipboardList, Scale, Route } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { SectionHeading } from "@/components/ui/section";

const agents = [
  {
    icon: Route,
    name: "Coordinator",
    tone: "indigo" as const,
    tag: "Router",
    blurb:
      "Reads every incoming message — typed, forwarded or spoken — classifies the intent and hands it to the right specialist. One doorway for the whole company.",
    points: ["Hindi / Hinglish site language", "WhatsApp and web", "Escalates when unsure"],
  },
  {
    icon: FileSearch,
    name: "Document Intelligence",
    tone: "teal" as const,
    tag: "Agent 01",
    blurb:
      "Answers questions from drawings, specs, BOQs and contracts, and cites document, revision, page and clause. If nothing supports the answer, it says “not found”.",
    points: ["Citation checked in code", "Latest revision aware", "BOQ quantities, not guesses"],
  },
  {
    icon: ClipboardList,
    name: "Daily Site Report",
    tone: "brass" as const,
    tag: "Agent 02",
    blurb:
      "Turns voice notes, photos and messages from site into your own DPR format, compared against plan — drafted by 7pm, sent only after an engineer approves.",
    points: ["Voice note → structured work done", "Plan vs actual", "Your report template"],
  },
  {
    icon: Scale,
    name: "Material Reconciliation",
    tone: "rose" as const,
    tag: "Agent 03",
    blurb:
      "Compares material issued against what the work done should have consumed, using your mix designs and norms, and flags wastage beyond tolerance.",
    points: ["Theoretical vs actual", "±3% default tolerance", "Proven against your BOQ"],
  },
];

export function Agents() {
  return (
    <section id="agents" className="relative scroll-mt-24 py-24 sm:py-32">
      <div className="mx-auto max-w-6xl px-5 sm:px-6">
        <SectionHeading
          eyebrow="The team you hire"
          title={
            <>
              Four agents. One <span className="text-gradient">chain of command.</span>
            </>
          }
          lede="Each agent owns a narrow job and knows its limits. Calculations happen in Python, documents are treated as data, and anything that leaves the company waits for a person."
        />

        <div className="mt-14 grid gap-4 sm:grid-cols-2">
          {agents.map((a, i) => (
            <motion.div
              key={a.name}
              initial={{ opacity: 0, y: 22 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-80px" }}
              transition={{ delay: i * 0.07, duration: 0.65, ease: [0.22, 1, 0.36, 1] }}
            >
              <Card interactive className="h-full p-6">
                <div
                  aria-hidden
                  className="absolute -top-20 -right-16 size-48 rounded-full bg-[radial-gradient(circle,color-mix(in_oklab,var(--brass-500)_14%,transparent),transparent_70%)] opacity-0 transition-opacity duration-700 group-hover:opacity-100"
                />
                <div className="flex items-start justify-between gap-4">
                  <span className="grid size-11 place-items-center rounded-xl border border-line-soft bg-ink-900/70">
                    <a.icon className="size-5 text-brass-300" />
                  </span>
                  <Badge tone={a.tone}>{a.tag}</Badge>
                </div>

                <h3 className="mt-5 font-display text-xl font-semibold text-paper">{a.name}</h3>
                <p className="mt-2.5 text-[0.9375rem] leading-relaxed text-dim">{a.blurb}</p>

                <ul className="mt-5 flex flex-wrap gap-2">
                  {a.points.map((p) => (
                    <li
                      key={p}
                      className="rounded-full border border-line-soft bg-paper/[0.03] px-2.5 py-1 text-[0.75rem] text-faint"
                    >
                      {p}
                    </li>
                  ))}
                </ul>
              </Card>
            </motion.div>
          ))}
        </div>
      </div>
    </section>
  );
}
