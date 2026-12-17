/**
 * Whether sign-in goes through Clerk. Read at build time from the public
 * publishable key, so server and client components agree without a hook.
 * Without the key the app falls back to Infrava's own password sign-in.
 */
export const CLERK_PUBLISHABLE_KEY = process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY ?? "";
export const CLERK_ENABLED = CLERK_PUBLISHABLE_KEY.startsWith("pk_");
