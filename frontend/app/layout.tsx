import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import "./globals.css";
import { AuthProvider } from "@/components/app/auth-provider";

/* Self-hosted variable fonts (SIL Open Font License) — the build must not
   depend on a font CDN, and no third party sees a visitor request. */
const inter = localFont({
  src: "./fonts/inter-var.woff2",
  variable: "--font-inter",
  weight: "100 900",
  display: "swap",
});

const sora = localFont({
  src: "./fonts/sora-var.woff2",
  variable: "--font-sora",
  weight: "100 800",
  display: "swap",
});

const mono = localFont({
  src: "./fonts/jetbrains-mono-var.woff2",
  variable: "--font-mono-jb",
  weight: "100 800",
  display: "swap",
});

export const metadata: Metadata = {
  title: {
    default: "Infrava — Every site, under control.",
    template: "%s · Infrava",
  },
  description:
    "An agentic AI copilot for construction companies: cited answers from your drawings and BOQ, daily site reports from WhatsApp, and material reconciliation that catches leakage before it eats your margin.",
  applicationName: "Infrava",
  keywords: [
    "construction AI",
    "material reconciliation",
    "daily progress report",
    "BOQ",
    "EPC",
    "site management",
  ],
};

export const viewport: Viewport = {
  themeColor: "#070b10",
  colorScheme: "dark",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${inter.variable} ${sora.variable} ${mono.variable} h-full antialiased`}
    >
      <body className="flex min-h-full flex-col bg-ink-950">
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
