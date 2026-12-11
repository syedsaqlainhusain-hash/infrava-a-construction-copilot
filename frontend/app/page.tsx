import { SiteNav } from "@/components/site/nav";
import { Hero } from "@/components/site/hero";
import { Agents } from "@/components/site/agents";
import { HowItWorks } from "@/components/site/how-it-works";
import { Leakage } from "@/components/site/leakage";
import { Trust } from "@/components/site/trust";
import { Pilot } from "@/components/site/pilot";
import { SiteFooter } from "@/components/site/footer";

export default function Home() {
  return (
    <>
      <SiteNav />
      <main className="flex-1">
        <Hero />
        <Agents />
        <HowItWorks />
        <Leakage />
        <Trust />
        <Pilot />
      </main>
      <SiteFooter />
    </>
  );
}
