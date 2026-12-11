import * as React from "react";
import { cn } from "@/lib/utils";

export function Eyebrow({ className, ...props }: React.HTMLAttributes<HTMLSpanElement>) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-2.5 text-[0.6875rem] font-semibold tracking-[0.18em] text-brass/90 uppercase",
        className,
      )}
      {...props}
    />
  );
}

export function SectionHeading({
  eyebrow,
  title,
  lede,
  align = "left",
  className,
}: {
  eyebrow?: string;
  title: React.ReactNode;
  lede?: React.ReactNode;
  align?: "left" | "center";
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col gap-4",
        align === "center" && "mx-auto max-w-2xl text-center items-center",
        className,
      )}
    >
      {eyebrow ? (
        <Eyebrow>
          <span className="h-px w-7 bg-gradient-to-r from-transparent to-brass/70" />
          {eyebrow}
        </Eyebrow>
      ) : null}
      <h2 className="text-balance text-3xl font-semibold leading-[1.12] text-paper sm:text-[2.6rem]">
        {title}
      </h2>
      {lede ? <p className="max-w-xl text-[0.9375rem] leading-relaxed text-dim">{lede}</p> : null}
    </div>
  );
}
