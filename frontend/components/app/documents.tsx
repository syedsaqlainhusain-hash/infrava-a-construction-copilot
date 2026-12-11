"use client";

import * as React from "react";
import {
  FileText,
  Ruler,
  Table,
  FileSignature,
  Quote,
  Search,
  UploadCloud,
  BadgeCheck,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PageHeader } from "./page-header";
import { DEMO_ANSWER, DEMO_DOCS, type Doc } from "@/lib/demo";
import { cn } from "@/lib/utils";

const KIND_ICON = {
  Drawing: Ruler,
  Specification: FileText,
  BOQ: Table,
  Contract: FileSignature,
} as const;

const KIND_TONE = {
  Drawing: "indigo",
  Specification: "teal",
  BOQ: "brass",
  Contract: "neutral",
} as const;

export function Documents() {
  const [query, setQuery] = React.useState("");
  const [asked, setAsked] = React.useState(true);
  const [selected, setSelected] = React.useState<Doc | null>(null);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Document intelligence"
        lede="Ask anything about this project's drawings, specifications, BOQ and contract. Every answer names the document, revision, page and clause — and if nothing in the set supports it, the agent says “not found” rather than guessing."
        actions={
          <Button size="sm" variant="secondary" disabled title="Uploads are not wired up yet">
            <UploadCloud />
            Upload
          </Button>
        }
      />

      <form
        onSubmit={(e) => {
          e.preventDefault();
          setAsked(true);
        }}
        className="surface-card flex items-center gap-2 rounded-2xl p-2"
      >
        <Search className="ml-2 size-4 shrink-0 text-faint" />
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={DEMO_ANSWER.question}
          aria-label="Ask about the project documents"
          className="h-10 border-transparent bg-transparent focus-visible:border-transparent"
        />
        <Button type="submit" size="sm" className="shrink-0">
          Ask
        </Button>
      </form>

      {asked ? (
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="teal">
                <BadgeCheck />
                Citations verified
              </Badge>
              <span className="text-[0.6875rem] text-faint">
                each cited chunk was checked against the retrieved set
              </span>
            </div>
            <CardTitle className="mt-3 text-base">{DEMO_ANSWER.question}</CardTitle>
          </CardHeader>

          <CardContent>
            <p className="text-[0.9375rem] leading-relaxed text-dim">{DEMO_ANSWER.answer}</p>

            <div className="mt-5 space-y-2 border-t border-line-soft pt-4">
              <h4 className="text-[0.6875rem] font-medium tracking-[0.09em] text-faint uppercase">
                Sources
              </h4>
              {DEMO_ANSWER.citations.map((c) => (
                <div
                  key={`${c.doc}-${c.page}`}
                  className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border border-line-soft bg-ink-900/50 px-3.5 py-2.5"
                >
                  <Quote className="size-3.5 shrink-0 text-brass-300" />
                  <span className="text-[0.8125rem] text-paper">{c.doc}</span>
                  <span className="tabular text-[0.75rem] text-faint">
                    {c.revision} · page {c.page}
                    {c.clause ? ` · ${c.clause}` : ""}
                  </span>
                </div>
              ))}
              <p className="pt-2 text-[0.75rem] leading-relaxed text-faint">
                This answer is a demo fixture. The retrieval and citation-check endpoints are the
                next piece of the backend.
              </p>
            </div>
          </CardContent>
        </Card>
      ) : null}

      <div>
        <div className="flex items-center justify-between gap-3 pb-3">
          <h3 className="font-display text-[0.9375rem] font-semibold text-paper">
            Indexed for Tower B
          </h3>
          <span className="tabular text-[0.75rem] text-faint">
            {DEMO_DOCS.reduce((n, d) => n + d.pages, 0)} pages · 5 documents
          </span>
        </div>

        <div className="grid gap-2.5 sm:grid-cols-2">
          {DEMO_DOCS.map((d) => {
            const Icon = KIND_ICON[d.kind];
            const active = selected?.id === d.id;
            return (
              <button
                key={d.id}
                onClick={() => setSelected(active ? null : d)}
                className={cn(
                  "focus-ring surface-card flex items-start gap-3.5 rounded-2xl p-4 text-left transition-all duration-300",
                  active ? "border-brass/30" : "hover:border-line",
                )}
              >
                <span className="grid size-10 shrink-0 place-items-center rounded-xl border border-line-soft bg-ink-900/70">
                  <Icon className="size-[1.0625rem] text-brass-300" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-2">
                    <Badge tone={KIND_TONE[d.kind]}>{d.kind}</Badge>
                    <span className="tabular text-[0.6875rem] text-faint">{d.revision}</span>
                  </span>
                  <span className="mt-2 block truncate text-[0.875rem] font-medium text-paper">
                    {d.name}
                  </span>
                  <span className="tabular mt-0.5 block text-[0.75rem] text-faint">
                    {d.pages} pages · indexed {d.indexed}
                  </span>
                </span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
