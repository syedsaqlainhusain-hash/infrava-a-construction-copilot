"use client";

import { motion } from "motion/react";
import { VarianceMeter } from "@/components/ui/meter";
import { SectionHeading } from "@/components/ui/section";
import { Badge } from "@/components/ui/badge";

const rows = [
  { material: "Cement (bags)", theoretical: 1_136, actual: 1_191, pct: 4.8, status: "excess" },
  { material: "Sand (m³)", theoretical: 59.64, actual: 60.2, pct: 0.9, status: "ok" },
  { material: "Aggregate (m³)", theoretical: 119.28, actual: 115.1, pct: -3.5, status: "shortfall" },
  { material: "Steel (MT)", theoretical: 14.2, actual: 14.33, pct: 0.9, status: "ok" },
];

const label = { ok: "within tolerance", excess: "possible wastage", shortfall: "check measurement" };

export function Leakage() {
  return (
    <section className="relative py-24 sm:py-32">
      <div className="mx-auto max-w-6xl px-5 sm:px-6">
        <div className="grid gap-12 lg:grid-cols-[0.95fr_1.05fr] lg:items-center">
          <div>
            <SectionHeading
              eyebrow="The wedge"
              title={
                <>
                  We stop material leakage,
                  <br />
                  <span className="text-gradient">proven against your own BOQ.</span>
                </>
              }
              lede="Not a benchmark, not an industry average. Your mix designs, your consumption norms, your issue registers — reconciled every single day instead of at the end of the project."
            />

            <dl className="mt-10 grid grid-cols-2 gap-x-6 gap-y-7 sm:max-w-md">
              {[
                ["±3%", "default tolerance before a flag is raised"],
                ["Daily", "reconciliation, not a post-mortem at handover"],
                ["Every line", "traced back to work done and a challan"],
                ["0", "numbers produced by the language model"],
              ].map(([k, v]) => (
                <div key={v}>
                  <dt className="tabular font-display text-2xl font-semibold text-brass-300">{k}</dt>
                  <dd className="mt-1.5 text-[0.8125rem] leading-snug text-faint">{v}</dd>
                </div>
              ))}
            </dl>
          </div>

          <motion.div
            initial={{ opacity: 0, y: 26 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, margin: "-70px" }}
            transition={{ duration: 0.75, ease: [0.22, 1, 0.36, 1] }}
            className="surface-card rounded-[1.75rem] p-1.5"
          >
            <div className="rounded-[1.4rem] bg-ink-950/60 p-5 sm:p-6">
              <header className="flex flex-wrap items-center justify-between gap-3 pb-5">
                <div>
                  <h3 className="font-display text-[0.9375rem] font-semibold text-paper">
                    Reconciliation · Tower B
                  </h3>
                  <p className="mt-0.5 text-[0.75rem] text-faint">
                    1–30 Nov · work done from 28 daily reports
                  </p>
                </div>
                <Badge tone="brass">1 flag</Badge>
              </header>

              <div className="space-y-5 border-t border-line-soft pt-5">
                {rows.map((r, i) => (
                  <motion.div
                    key={r.material}
                    initial={{ opacity: 0 }}
                    whileInView={{ opacity: 1 }}
                    viewport={{ once: true }}
                    transition={{ delay: 0.15 + i * 0.1, duration: 0.5 }}
                  >
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="text-[0.875rem] font-medium text-paper">{r.material}</span>
                      <span
                        className={`tabular text-[0.875rem] ${
                          r.status === "ok"
                            ? "text-teal-400"
                            : r.status === "excess"
                              ? "text-rose-400"
                              : "text-brass-300"
                        }`}
                      >
                        {r.pct > 0 ? "+" : ""}
                        {r.pct.toFixed(1)}%
                      </span>
                    </div>
                    <VarianceMeter pct={r.pct} className="mt-2.5" />
                    <div className="mt-2 flex items-center justify-between text-[0.75rem] text-faint">
                      <span className="tabular">
                        theoretical {r.theoretical.toLocaleString("en-IN")} · actual{" "}
                        {r.actual.toLocaleString("en-IN")}
                      </span>
                      <span className={r.status === "ok" ? "" : "text-dim"}>
                        {label[r.status as keyof typeof label]}
                      </span>
                    </div>
                  </motion.div>
                ))}
              </div>

              <footer className="mt-6 flex items-center gap-2.5 rounded-xl border border-brass/20 bg-brass/[0.07] p-3.5">
                <span className="mt-0.5 size-1.5 shrink-0 rounded-full bg-brass" />
                <p className="text-[0.8125rem] leading-relaxed text-dim">
                  Cement is{" "}
                  <span className="tabular text-paper">55 bags</span> over what 142 m³ of M25 and
                  310 m² of plaster justify. Check wastage at the batching point and the L7 pour
                  record.
                </p>
              </footer>
            </div>
          </motion.div>
        </div>
      </div>
    </section>
  );
}
