# Infrava — web app

Next.js app for the Infrava copilot: a marketing site and the workspace where
people read what the agents produced and approve anything that leaves the
company.

```bash
npm install
cp .env.local.example .env.local   # point NEXT_PUBLIC_API_URL at the backend
npm run dev                        # http://localhost:3000
```

The app runs without the backend. Every page that would show computed figures
falls back to fixtures in `lib/demo.ts` and says so, in the top bar and inline —
nobody should ever mistake a fixture for a project's real numbers.

## Routes

| Route | What it is |
| --- | --- |
| `/` | Marketing site: hero, the four agents, how it works, material leakage, the rules, pilot form |
| `/app` | Overview: KPIs, the live site model, today against plan, what the agents did |
| `/app/copilot` | Chat with the Coordinator (`POST /chat`) |
| `/app/documents` | Cited answers from drawings, specs, BOQ and contract |
| `/app/reports` | The daily progress report draft and the site messages behind it |
| `/app/materials` | Material reconciliation (`POST /materials/reconcile`) |
| `/app/approvals` | The approval queue |

## Layout

```
app/                 routes; app/app/* is the workspace, app/fonts/* self-hosted woff2
components/three/    the 3D site — see below
components/site/     marketing sections
components/app/      workspace shell, chat, charts, approvals
components/ui/       button, card, badge, input, variance meter, section heading
lib/api.ts           backend client; never throws, degrades to demo mode
lib/demo.ts          fixtures, with the figures that produced them
```

## The 3D

Everything is built from three.js primitives at runtime — no downloaded models,
no CDN. `components/three/struts.tsx` draws any number of steel members as a
single instanced mesh, and the crane mast, jib, scaffolding and rebar cages are
all generated as lists of line segments from that one primitive.

Scenes stop rendering when scrolled out of view or when the tab is hidden, and
render a single still frame for anyone whose OS asks for reduced motion.

## Rules this app follows

- **No arithmetic on quantities in the browser.** The reconciliation page posts
  to the backend; editing an input marks the result stale rather than
  recomputing it here. Totals, variances and percentages come from Python.
- **Live or demo is always visible.** `components/app/api-status.tsx` health-checks
  the API once and every page says which it is showing.
- **Agents draft, people send.** The approval queue never auto-approves.

## Design tokens

All in `app/globals.css`. Note that chart marks use their own `--viz-1..4`
steps, darker than the UI accent colours: accents are tuned for text and sit
outside the lightness band a fill needs on a dark surface. That set was checked
for lightness band, chroma floor, colour-vision separation and contrast.

## Checks

```bash
npm run build     # type-checks and prerenders every route
npx eslint .
```
