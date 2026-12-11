"use client";

import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const button = cva(
  "focus-ring relative inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-full font-medium transition-all duration-300 ease-[var(--ease-out-soft)] disabled:pointer-events-none disabled:opacity-45 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        primary:
          "bg-gradient-to-b from-brass-400 to-brass-600 text-primary-foreground shadow-[0_10px_30px_-14px_var(--brass-600)] hover:from-brass-300 hover:to-brass-500 hover:shadow-[0_14px_36px_-12px_var(--brass-500)] active:translate-y-px",
        secondary:
          "border border-line-soft bg-surface-2/70 text-paper hover:border-line hover:bg-surface-3",
        ghost: "text-dim hover:bg-paper/5 hover:text-paper",
        outline:
          "border border-brass/35 bg-brass/5 text-brass-300 hover:border-brass/60 hover:bg-brass/10",
        danger: "bg-rose/15 text-rose-400 hover:bg-rose/25",
      },
      size: {
        sm: "h-8 px-3.5 text-[0.8125rem] [&_svg]:size-3.5",
        md: "h-10 px-5 text-sm [&_svg]:size-4",
        lg: "h-12 px-7 text-[0.9375rem] [&_svg]:size-[1.125rem]",
        icon: "size-9 [&_svg]:size-4",
      },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof button> {}

export function Button({ className, variant, size, ...props }: ButtonProps) {
  return <button className={cn(button({ variant, size }), className)} {...props} />;
}

export { button as buttonVariants };
