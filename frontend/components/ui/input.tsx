import * as React from "react";
import { cn } from "@/lib/utils";

const base =
  "focus-ring w-full rounded-xl border border-line-soft bg-ink-900/70 px-3.5 text-sm text-paper placeholder:text-faint transition-colors duration-200 hover:border-line focus-visible:border-brass/50";

export function Input({ className, ...props }: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cn(base, "h-10", className)} {...props} />;
}

export function Textarea({ className, ...props }: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={cn(base, "min-h-20 resize-none py-2.5 leading-relaxed", className)} {...props} />;
}

export function Label({ className, ...props }: React.LabelHTMLAttributes<HTMLLabelElement>) {
  return (
    <label
      className={cn("text-[0.6875rem] font-medium tracking-[0.09em] text-faint uppercase", className)}
      {...props}
    />
  );
}
