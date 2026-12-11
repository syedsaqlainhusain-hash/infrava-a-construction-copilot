import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badge = cva(
  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[0.6875rem] font-medium tracking-wide uppercase [&_svg]:size-3",
  {
    variants: {
      tone: {
        neutral: "border-line-soft bg-paper/[0.04] text-dim",
        brass: "border-brass/30 bg-brass/10 text-brass-300",
        teal: "border-teal/30 bg-teal/10 text-teal-400",
        indigo: "border-indigo/30 bg-indigo/10 text-indigo-400",
        rose: "border-rose/30 bg-rose/10 text-rose-400",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

export function Badge({
  className,
  tone,
  ...props
}: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badge>) {
  return <span className={cn(badge({ tone }), className)} {...props} />;
}
