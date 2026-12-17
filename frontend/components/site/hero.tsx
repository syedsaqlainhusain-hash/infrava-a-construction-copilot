"use client";

import Link from "next/link";
import { motion } from "motion/react";
import { ArrowRight, MessageSquare, Play, ShieldCheck } from "lucide-react";
import { SiteView } from "@/components/three/site-view";
import { Button } from "@/components/ui/button";
import { Eyebrow } from "@/components/ui/section";
import { Badge } from "@/components/ui/badge";

const rise = {
  hidden: { opacity: 0, y: 18 },
  show: (i: number) => ({
    opacity: 1,
    y: 0,
    transition: { delay: 0.08 * i, duration: 0.7, ease: [0.22, 1, 0.36, 1] as const },
  }),
};

const tiles = [
  {
    label: "Slab cast · Tower B L7",
    value: "142.4 m³",
    note: "from site voice note, 06:42",
    tone: "teal" as const,
    className: "right-[6%] top-[17%]",
  },
  {
    label: "Cement variance",
    value: "+4.8%",
    note: "beyond ±3% — flagged for review",
    tone: "rose" as const,
    className: "right-[17%] top-[43%]",
  },
  {
    label: "Answer cited",
    value: "Rev C · pg 14 · cl. 5.2",
    note: "Structural spec — beam B-412",
    tone: "indigo" as const,
    className: "right-[7%] bottom-[15%]",
  },
];

export function Hero() {
  return (
    <section className="relative isolate min-h-[100svh] overflow-hidden">
      <SiteView className="absolute inset-0 -z-10 h-full w-full" />

      {/* left scrim so the type stays readable over the site */}
      <div
        aria-hidden
        className="absolute inset-0 -z-10 bg-[linear-gradient(100deg,var(--ink-950)_0%,color-mix(in_oklab,var(--ink-950)_92%,transparent)_34%,color-mix(in_oklab,var(--ink-950)_45%,transparent)_52%,transparent_70%)]"
      />
      <div
        aria-hidden
        className="absolute inset-x-0 bottom-0 -z-10 h-56 bg-gradient-to-t from-ink-950 via-ink-950/80 to-transparent"
      />

      <div className="mx-auto flex min-h-[100svh] max-w-6xl flex-col justify-center px-5 pt-28 pb-20 sm:px-6">
        <div className="max-w-2xl">
          <motion.div variants={rise} initial="hidden" animate="show" custom={0}>
            <Eyebrow>
              <span className="relative flex size-1.5">
                <span className="absolute inset-0 animate-ping rounded-full bg-brass/70" />
                <span className="relative size-1.5 rounded-full bg-brass" />
              </span>
              Pilot cohort open · India
            </Eyebrow>
          </motion.div>

          <motion.h1
            variants={rise}
            initial="hidden"
            animate="show"
            custom={1}
            className="mt-6 text-[2.6rem] leading-[1.04] font-semibold tracking-[-0.03em] text-paper sm:text-6xl lg:text-[4.25rem]"
          >
            Every site,
            <br />
            <span className="text-gradient">under control.</span>
          </motion.h1>

          <motion.p
            variants={rise}
            initial="hidden"
            animate="show"
            custom={2}
            className="mt-6 max-w-xl text-[1.0625rem] leading-relaxed text-dim"
          >
            Infrava is an agentic copilot for construction companies. It reads your drawings, specs
            and BOQ, turns the site&apos;s WhatsApp chatter into the daily progress report, and
            catches material leakage before it eats your margin — with your engineers approving
            everything that matters.
          </motion.p>

          <motion.div
            variants={rise}
            initial="hidden"
            animate="show"
            custom={3}
            className="mt-9 flex flex-wrap items-center gap-3"
          >
            <Link href="/sign-up">
              <Button size="lg">
                Try the demo
                <ArrowRight />
              </Button>
            </Link>
            <a href="#how">
              <Button size="lg" variant="secondary">
                <Play />
                See how it works
              </Button>
            </a>
          </motion.div>

          <motion.ul
            variants={rise}
            initial="hidden"
            animate="show"
            custom={4}
            className="mt-10 flex flex-wrap items-center gap-x-6 gap-y-3 text-[0.8125rem] text-faint"
          >
            <li className="flex items-center gap-2">
              <ShieldCheck className="size-4 text-teal" />
              Numbers computed in code, never guessed
            </li>
            <li className="flex items-center gap-2">
              <MessageSquare className="size-4 text-indigo-400" />
              Works where your site already talks: WhatsApp
            </li>
          </motion.ul>
        </div>
      </div>

      {/* telemetry tiles floating over the 3D site */}
      <div aria-hidden className="pointer-events-none absolute inset-0 hidden lg:block">
        {tiles.map((t, i) => (
          <motion.div
            key={t.label}
            initial={{ opacity: 0, y: 14, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            transition={{ delay: 1 + i * 0.22, duration: 0.8, ease: [0.22, 1, 0.36, 1] }}
            className={`absolute ${t.className} w-60`}
          >
            <div className="glass rounded-2xl p-3.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[0.6875rem] tracking-wide text-faint uppercase">
                  {t.label}
                </span>
                <Badge tone={t.tone} className="px-1.5 py-0 text-[0.625rem]">
                  live
                </Badge>
              </div>
              <div className="tabular mt-2 text-lg font-medium text-paper">{t.value}</div>
              <div className="mt-1 text-[0.75rem] leading-snug text-faint">{t.note}</div>
            </div>
          </motion.div>
        ))}
      </div>

      <div
        aria-hidden
        className="absolute bottom-6 left-1/2 hidden -translate-x-1/2 flex-col items-center gap-2 md:flex"
      >
        <span className="text-[0.625rem] tracking-[0.2em] text-faint uppercase">Scroll</span>
        <span className="h-10 w-px bg-gradient-to-b from-brass/60 to-transparent" />
      </div>
    </section>
  );
}
