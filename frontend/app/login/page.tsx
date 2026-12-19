"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { ArrowRight, Loader2, ShieldCheck } from "lucide-react";

import { Logo } from "@/components/site/logo";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { API_URL, login } from "@/lib/api";
import { SignIn } from "@clerk/react";
import { CLERK_ENABLED } from "@/lib/auth-config";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  // With Clerk on, the password form is the secondary way in (team and
  // development logins), folded away under the Clerk sign-in.
  const [showPassword, setShowPassword] = React.useState(!CLERK_ENABLED);

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const result = await login(email, password);
    if (!result.ok) {
      // The API answers a wrong password and an unknown address identically,
      // and so does this: the form must not reveal which accounts exist.
      setError(result.error);
      setBusy(false);
      return;
    }
    // A full navigation, so the workspace mounts with a fresh session.
    router.replace("/app");
  }

  return (
    <main className="relative flex min-h-screen items-center justify-center px-5 py-16">
      <div
        aria-hidden
        className="pointer-events-none fixed inset-0 bg-[radial-gradient(85%_55%_at_75%_-10%,color-mix(in_oklab,var(--indigo-600)_16%,transparent),transparent_60%),radial-gradient(70%_50%_at_10%_105%,color-mix(in_oklab,var(--brass-600)_13%,transparent),transparent_62%)]"
      />
      <div className="relative w-full max-w-[25rem]">
        <Link href="/" className="focus-ring mx-auto mb-8 flex w-fit rounded-lg">
          <Logo />
        </Link>

        {CLERK_ENABLED && (
          <div className="mb-5 flex flex-col items-center">
            <SignIn routing="hash" signUpUrl="/sign-up" fallbackRedirectUrl="/app" />
            <p className="mt-4 text-center text-[0.8125rem] text-dim">
              New here?{" "}
              <Link href="/sign-up" className="focus-ring rounded text-brass-300 hover:text-paper">
                Sign up and try the demo
              </Link>
            </p>
            {!showPassword && process.env.NODE_ENV === "development" && (
              <button
                onClick={() => setShowPassword(true)}
                className="focus-ring mt-3 rounded text-[0.75rem] text-faint hover:text-dim"
              >
                Sign in with an Infrava password instead
              </button>
            )}
          </div>
        )}

        {showPassword && (
        <Card>
          <CardContent className="p-6 sm:p-7">
            <h1 className="font-display text-xl font-semibold tracking-tight text-paper">
              Sign in
            </h1>
            <p className="mt-1.5 text-[0.8125rem] leading-relaxed text-dim">
              Your projects, documents and approvals.
            </p>

            <form onSubmit={onSubmit} className="mt-6 space-y-4">
              <div className="space-y-1.5">
                <Label htmlFor="email">Email</Label>
                <Input
                  id="email"
                  name="email"
                  type="email"
                  autoComplete="username"
                  placeholder="you@company.in"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="password">Password</Label>
                <Input
                  id="password"
                  name="password"
                  type="password"
                  autoComplete="current-password"
                  placeholder="••••••••"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </div>

              {error && (
                <p
                  role="alert"
                  className="rounded-lg border border-rose/25 bg-rose/[0.08] px-3 py-2 text-[0.8125rem] text-rose-300"
                >
                  {error}
                </p>
              )}

              <Button type="submit" className="w-full" disabled={busy}>
                {busy ? (
                  <>
                    <Loader2 className="size-4 animate-spin" /> Signing in…
                  </>
                ) : (
                  <>
                    Sign in <ArrowRight className="size-4" />
                  </>
                )}
              </Button>
            </form>

            {!API_URL && (
              <p className="mt-5 text-[0.75rem] leading-relaxed text-faint">
                <code className="tabular text-brass-300">NEXT_PUBLIC_API_URL</code> is not set, so
                there is no backend to sign in to.
              </p>
            )}

            <p className="mt-5 flex items-start gap-2 text-[0.75rem] leading-relaxed text-faint">
              <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-teal-400" />
              Every request is scoped to your company by the server. Your projects are never
              visible to another contractor.
            </p>
          </CardContent>
        </Card>
        )}

        <p className="mt-6 text-center text-[0.75rem] text-faint">
          <Link href="/" className="focus-ring rounded transition-colors hover:text-dim">
            Back to the site
          </Link>
        </p>
      </div>
    </main>
  );
}
