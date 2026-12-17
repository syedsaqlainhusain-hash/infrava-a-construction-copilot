"use client";

import Link from "next/link";
import { FlaskConical } from "lucide-react";
import { useSession } from "./session";

/** Says plainly that this is a sample company, on every page of a demo. */
export function DemoBanner() {
  const { me } = useSession();
  if (!me?.is_demo) return null;
  return (
    <div className="flex items-center gap-2 border-b border-brass/20 bg-brass/[0.07] px-4 py-2 text-[0.75rem] text-brass-200 sm:px-6">
      <FlaskConical className="size-3.5 shrink-0" />
      <span>
        Demo company with sample data. Try anything: nothing here is emailed or sent anywhere.
      </span>
      <Link href="/#pilot" className="focus-ring ml-auto shrink-0 rounded underline hover:text-paper">
        Book a pilot
      </Link>
    </div>
  );
}
