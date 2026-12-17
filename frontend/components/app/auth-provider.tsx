"use client";

import * as React from "react";
import { ClerkProvider, useAuth } from "@clerk/react";

import { CLERK_ENABLED, CLERK_PUBLISHABLE_KEY } from "@/lib/auth-config";

/**
 * Who is signed in with Clerk, for the session to wait on.
 *
 * Clerk loads asynchronously; until it has, nobody can say whether there is a
 * session, so `ready` stays false and the workspace keeps "checking". Tokens
 * themselves are read in lib/api.ts, per request.
 */
type AuthState = {
  ready: boolean;
  signedIn: boolean;
  signOut: () => Promise<void>;
};

const NO_CLERK: AuthState = { ready: true, signedIn: false, signOut: async () => {} };
const AuthCtx = React.createContext<AuthState>(NO_CLERK);

export function useAuthState() {
  return React.useContext(AuthCtx);
}

function ClerkBridge({ children }: { children: React.ReactNode }) {
  const { isLoaded, isSignedIn, signOut } = useAuth();
  const value = React.useMemo<AuthState>(
    () => ({
      ready: isLoaded,
      signedIn: Boolean(isSignedIn),
      signOut: async () => {
        await signOut();
      },
    }),
    [isLoaded, isSignedIn, signOut],
  );
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}

/** Clerk's sign-in and sign-up, styled to the app's dark palette. */
const appearance = {
  variables: {
    colorPrimary: "#c9a24a",
    colorPrimaryForeground: "#070b10",
    colorBackground: "#0d131b",
    colorForeground: "#eef0f3",
    colorMutedForeground: "#9aa3ae",
    colorInput: "#111923",
    colorInputForeground: "#eef0f3",
    colorNeutral: "#eef0f3",
    colorDanger: "#f87171",
    borderRadius: "0.75rem",
    fontFamily: "var(--font-inter), system-ui, sans-serif",
  },
};

export function AuthProvider({ children }: { children: React.ReactNode }) {
  if (!CLERK_ENABLED) return <AuthCtx.Provider value={NO_CLERK}>{children}</AuthCtx.Provider>;
  return (
    <ClerkProvider
      publishableKey={CLERK_PUBLISHABLE_KEY}
      appearance={appearance}
      signInUrl="/login"
      signUpUrl="/sign-up"
      signInFallbackRedirectUrl="/app"
      signUpFallbackRedirectUrl="/app"
    >
      <ClerkBridge>{children}</ClerkBridge>
    </ClerkProvider>
  );
}
