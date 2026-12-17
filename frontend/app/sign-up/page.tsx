"use client";

import Link from "next/link";
import { SignUp } from "@clerk/react";
import { ShieldCheck } from "lucide-react";

import { Logo } from "@/components/site/logo";
import { CLERK_ENABLED } from "@/lib/auth-config";

/**
 * Sign up to try Infrava. A visitor gets their own demo company with a sample
 * project already in it (backend app/demo.py); someone their company has
 * already invited lands in that company instead.
 */
export default function SignUpPage() {
  return (
    <main className="relative flex min-h-screen items-center justify-center px-5 py-16">
      <div
        aria-hidden
        className="pointer-events-none fixed inset-0 bg-[radial-gradient(85%_55%_at_75%_-10%,color-mix(in_oklab,var(--indigo-600)_16%,transparent),transparent_60%),radial-gradient(70%_50%_at_10%_105%,color-mix(in_oklab,var(--brass-600)_13%,transparent),transparent_62%)]"
      />
      <div className="relative flex w-full max-w-[25rem] flex-col items-center">
        <Link href="/" className="focus-ring mb-6 flex w-fit rounded-lg">
          <Logo />
        </Link>

        <h1 className="text-center font-display text-xl font-semibold tracking-tight text-paper">
          Try Infrava on a sample project
        </h1>
        <p className="mt-2 mb-6 text-center text-[0.8125rem] leading-relaxed text-dim">
          You get your own copy of a tower project: drawings and specification to ask about,
          daily reports, material wastage and an approval waiting for you. Nobody else sees it.
        </p>

        {CLERK_ENABLED ? (
          <SignUp routing="hash" signInUrl="/login" fallbackRedirectUrl="/app" />
        ) : (
          <p className="text-center text-[0.8125rem] text-faint">
            Sign-up is not set up on this server. Ask the team for a login.
          </p>
        )}

        <p className="mt-6 flex items-start gap-2 text-[0.75rem] leading-relaxed text-faint">
          <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-teal-400" />
          The demo sends no emails, and a company that invites you later gets a clean start.
        </p>
        <p className="mt-4 text-center text-[0.75rem] text-faint">
          Already have an account?{" "}
          <Link href="/login" className="focus-ring rounded text-brass-300 hover:text-paper">
            Sign in
          </Link>
        </p>
      </div>
    </main>
  );
}
