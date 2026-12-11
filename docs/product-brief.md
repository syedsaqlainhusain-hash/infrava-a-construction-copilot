# Construction Copilot: project brief

Dec 11, 2026 · Infrava team

## Summary

Construction Copilot is a team of AI agents that handles the paperwork and follow-up of running a construction project, while the people on the project approve every decision that matters. It reads a company's drawings, specs, contracts, schedules, site photos, emails and chat messages. It then drafts, checks, chases and reports: RFIs, submittals, daily progress reports, procurement follow-ups, contractor bills, safety observations and schedule risk.

- **What we sell:** finished work on specific workflows (a daily report written, an RFI drafted and routed, a bill checked against the contract), not a chatbot.
- **Who it is for:** mid-size general contractors, EPC firms, developers and project management consultants that run many sites without a large digital team.
- **How it works:** a coordinator agent hands each job to a specialist agent; agents use the company's own documents and systems; a person approves anything that commits money, time, quality or safety.
- **Where it fits:** on top of the tools companies already use (Excel, email, WhatsApp, the ERP, MS Project or Primavera, Procore or Autodesk where present), so nobody has to switch systems on day one.
- **First release:** three agents (document Q&A, daily progress report, RFI and submittal tracking) piloted with 2 to 3 contractors over about 12 weeks.

## The problem

Construction companies lose much of their margin to information that arrives late or wrong. A superseded drawing gets built, an RFI waits a week, a cost slip surfaces only at the monthly review. Meanwhile project engineers spend their evenings on reports and follow-ups instead of the work.

| Pain point | What it looks like on a project |
| --- | --- |
| Rework | Work built to an old drawing revision or a missed spec clause, then broken out and redone |
| Delays and cost overruns | Approvals, materials and subcontractor work slip; management finds out weeks later |
| Slow RFIs and submittals | Questions and approvals sit in inboxes and nobody owns the follow-up |
| Reporting overhead | Site engineers write daily progress reports and labour and material registers by hand |
| Scattered information | Drawings in one folder, decisions in WhatsApp groups, costs in Excel and the ERP |
| Contract and billing disputes | Notice periods and variations missed; subcontractor bills checked line by line by hand |

What the numbers say:

- Rework typically costs 5 to 10% of total project cost, and up to 20% on poorly controlled projects ([PlanRadar](https://planradar.com/us/cost-of-rework-construction/)).
- Autodesk and FMI trace 48% of rework on US jobsites to miscommunication and poor project data ([Autodesk](https://www.autodesk.com/blogs/construction/reduce-construction-rework/)).
- The 1,862 central infrastructure projects that India's MoSPI tracks carried a cumulative cost overrun of about ₹3.28 trillion in its October 2026 report ([Business Standard](https://business-standard.com/india-news/infra-projects-see-cost-overrun-of-3-28-trillion-in-october-mospi-126112600997_1.html)).
- Many Indian sites still run on paper registers, WhatsApp groups and separate spreadsheets ([Analytics India Magazine](https://analyticsindiamag.com/ai-startups/building-an-ai-operating-system-for-indias-construction-sector)).

These are information and coordination failures. That is exactly the kind of work AI agents can take on.

## Who it serves

The first buyers are mid-size contractors and EPC firms that run several sites at once with a small head office. They feel the pain most and cannot afford an in-house digital team.

| Customer segment | Why they need it | What they would buy first |
| --- | --- | --- |
| Mid-size general contractors and EPC firms | Many sites, thin margins, engineers overloaded with paperwork | Daily progress reports, RFI and submittal tracking, bill checks |
| Real estate developers | Manage several contractors and need early warning on cost and schedule | Progress and cost summaries, contractor bill verification |
| Project management consultants | Review documents, drawings and bills on behalf of owners | Document review, submittal checks, client reports |
| Specialty subcontractors (MEP, interiors, facade) | Heavy submittal and material paperwork, very small teams | Submittals, quotations, material follow-up |
| Large EPC and infrastructure companies (later) | Need agents wired into SAP, Primavera and their own processes | Custom agents and integrations |

The people who use it every day:

| User | What the Copilot does for them |
| --- | --- |
| Site engineer or supervisor | Turns a voice note or photos (in English, Hindi or a regional language) into the daily report; answers questions about drawings and specs |
| Project manager | Tracks every RFI and submittal, drafts letters and replies, flags what is overdue |
| Planning, QS and billing engineers | Checks measurements and bills against the contract and BOQ; updates the schedule |
| Procurement team | Raises material requests, follows up purchase orders and deliveries, compares vendor quotes |
| Safety and quality officers | Logs observations from site photos, tracks open issues until closed |
| Management and owners | Get a weekly summary across all projects, with risks ranked by money and days at stake |

## The solution: a team of specialist agents

The Copilot is a set of specialist agents, each owning one construction workflow from start to finish. Each agent reads the right documents, does the work, and stops for a person's approval before anything is sent, paid or changed.

| Agent | What it does | Works from | What a person approves |
| --- | --- | --- | --- |
| Project knowledge | Answers any question about the project with the exact drawing, page and revision; warns when someone is using a superseded drawing | Drawings, specs, contracts, BOQ, minutes of meetings | Nothing; answers only |
| Daily progress report | Turns voice notes, photos and chat updates into the daily report; compares the day's work with the plan | Site voice notes, photos, WhatsApp, labour and material counts | The engineer confirms the report before it goes out |
| RFI | Drafts RFIs with drawing references, routes them to the right consultant, chases replies, logs the answer | Site queries, drawings, specs, RFI log | Sending the RFI; accepting the answer |
| Submittal review | Checks material and shop drawing submittals against the spec, flags deviations, tracks approval status | Submittals, specs, approved makes list | Approve, reject or return with comments |
| Schedule and progress | Compares actual progress with the baseline, predicts which activities will slip, suggests recovery options | MS Project or Primavera schedule, daily reports | Any change to the schedule |
| Procurement and materials | Raises material requests from the schedule and BOQ, compares quotes, follows up purchase orders and deliveries | BOQ, schedule, vendor quotes, POs, stock registers | Placing or changing an order |
| Billing and cost | Checks subcontractor and RA bills against contract rates and measured quantities; forecasts cost to complete | Contracts, BOQ, measurement sheets, ERP | Certifying any bill or payment |
| Contracts and compliance | Pulls out obligations, notice periods and variation clauses; drafts notices and claims on time; tracks permits | Contracts, letters, permits | Sending any notice or claim |
| Safety and quality | Spots missing PPE and hazards in site photos, raises and tracks NCRs and snags until closed | Site photos, checklists, NCR log | Closing an issue |
| Tender and estimation | Reads tender documents, extracts quantities, lists pre-bid queries, prices from past project costs | Tender documents, drawings, past BOQs and rates | The final bid |
| Management reporting | Writes the weekly summary across all projects, ranking risks by money and days at stake | Outputs of all the other agents | Nothing; reports only |

## How it works

Every request lands with a coordinator agent, which hands the job to the right specialist and tracks it until it is closed. All agents share one project memory, one set of connectors and one set of guardrails, so a decision recorded by one agent is known to all of them.

```mermaid
flowchart TD
  S[Site: voice notes, photos, WhatsApp] --> C
  O[Office: drawings, specs, email] --> C
  Y[Systems: ERP, schedule] --> C
  C[Coordinator agent] --> AG
  subgraph AG[Specialist agents]
    K[Project knowledge] --- D[Daily report] --- R[RFI] --- SU[Submittal review]
    SC[Schedule] --- P[Procurement] --- B[Billing and cost] --- CT[Contracts]
    SQ[Safety and quality] --- T[Tendering] --- MR[Management reports] --- CU[Custom agents]
  end
  AG --- F[(Shared foundation: project memory, connectors, guardrails)]
  AG --> H{A person approves anything that commits money, time, quality or safety}
  H --> OUT[Reports, RFIs and notices, certified bills, early-warning alerts]
```

Nothing that commits money, time, quality or safety leaves the system without a person's approval, and every step is logged.

| Layer | What it does | Suggested build |
| --- | --- | --- |
| Channels | Where people talk to the Copilot | WhatsApp Business API, web app, mobile app, a shared email inbox |
| Coordinator and workflows | Routes jobs, keeps their state, retries, waits for approvals | An agent framework such as LangGraph on a durable workflow engine such as Temporal |
| AI models | Reading, reasoning and drafting | Leading LLMs through their APIs, chosen per task for accuracy and cost; speech-to-text for regional languages |
| Project memory | Finds the right page, drawing and revision | Document parsing and OCR, vector search, and a structured database of drawings, revisions, BOQ items and rates |
| Connectors | Reads from and writes to customer systems | MCP servers or APIs for email, WhatsApp, Excel, Tally, SAP, MS Project, Primavera, Procore and Autodesk |
| Guardrails | Keeps it safe and accountable | Role-based permissions, an approval queue, source citations on every answer, a full audit log |

## Example workflows

In each workflow below, agents do the searching, drafting and chasing, and a person makes one decision at the end.

**1. A site query becomes an answered RFI**

1. A site engineer sends a voice note: the rebar in column C4 clashes with the beam shown on the structural drawing.
2. The project knowledge agent finds the drawings and spec clauses involved and checks whether a newer revision already fixes it.
3. The RFI agent drafts the RFI with the drawing references and a proposed solution.
4. The project manager reviews it and sends it with one tap.
5. The agent chases the consultant until a reply comes, logs it, tells the site, and passes any cost or time impact to the contracts agent.

**2. The daily progress report writes itself**

1. Through the day, supervisors send photos and voice notes from site.
2. In the evening the agent compiles labour, materials, work done, issues and photos into the company's own report format.
3. It compares the day's quantities with the plan and flags any shortfall.
4. The engineer corrects and confirms the draft.
5. The report goes to the project manager and client, and the progress data feeds the schedule agent.

**3. A subcontractor bill is checked before payment**

1. The subcontractor uploads a running bill.
2. The billing agent matches every line to the contract rate, the BOQ and the quantities recorded in daily reports.
3. It flags over-claimed quantities, wrong rates and missing deductions such as retention, advances and material recovery.
4. The QS reviews only the flagged lines and certifies the bill.
5. The certified bill goes to accounts or the ERP.

## Value for construction companies

The Copilot pays for itself by protecting margin: less rework, fewer missed claims, and bills checked before money leaves. Every outcome below gets a baseline at the start of a pilot and is measured again at the end.

| Outcome | How the Copilot delivers it | What we measure in the pilot |
| --- | --- | --- |
| Less rework | Everyone works from the current revision; submittals are checked against the spec before material arrives | Rework incidents and NCRs per month |
| Faster decisions | RFIs and submittals are drafted, routed and chased automatically | Average RFI and submittal turnaround in days |
| Engineers back on site | Reports, letters and logs are drafted for them | Hours per week each engineer spends on paperwork |
| No surprise overruns | Schedule slips and cost variances are flagged as they start | Days between a slip starting and management seeing it |
| Cash protected | Bills are checked line by line; notices and claims go out before deadlines | Value of over-claims caught; notice deadlines missed |
| Safer sites | Hazards are spotted in photos and issues are tracked to closure | Open safety observations and average closure time |
| More bids out the door | Tender documents are read and priced faster | Estimator hours per bid; bids submitted per month |

A simple illustration: on a ₹100 crore project, rework at 5% of cost is ₹5 crore. Cutting even a fifth of that saves ₹1 crore, far more than the software would cost.

## Market and competition

Agentic AI for construction is real and moving fast in 2026, but the leading products sit inside large platforms that most mid-size contractors do not use. That gap is our opening.

| Player | What they offer | Where they leave room |
| --- | --- | --- |
| [Procore](https://www.procore.com/press/procore-introduces-digital-coworker-packages-expands-ai-agent-library-and-previews-skills-to-help-construction-teams-put-ai-to-work) | Digital Coworker packages (July 2026): a Starter Pack of five agents (Deep Search, Submittal Review, RFI, Daily Log, Contract Review), 20 agents in Pro, and custom agents in Enterprise | Works only for companies already running projects in Procore |
| [Autodesk](https://itwire.com/business-it-news/data/autodesks-real-bet-at-au-2026-isnt-a-product-its-an-assistant-that-knows-the-project) | Construction agents for document search, submittal review and bid processing; Assistant Builder to plug in a company's own agents; next-gen Assistant timing due in 2027 | Tied to the Autodesk ecosystem and its subscriptions |
| [Document Crunch](https://finance.yahoo.com/sectors/technology/articles/trimble-acquire-document-crunch-latest-094900632.html) (Trimble, acquired April 2026) | Contract review for risk clauses, payment disputes, spec non-compliance and missed notices | Covers one workflow: contracts |
| [Powerplay](https://www.nbmcw.com/news/powerplay-launches-indias-first-ai-workforce-for-construction.html) (India) | Five AI agents (March 2026) for estimation, procurement, compliance and working capital, aimed at Indian contractors and developers | Closest local competitor; its agents centre on estimation, procurement and finance |
| [OpenSpace and Buildots](https://www.unite.ai/?p=321534) | Progress tracking from 360-degree site capture | Capture-led; progress only |

How Construction Copilot stands apart:

- **Works with what companies already have.** Excel, email, WhatsApp, Tally or SAP, MS Project or Primavera, plus Procore or Autodesk where they exist. No platform switch on day one.
- **Built for the site, not only the office.** Voice notes in regional languages, photos, and patchy connectivity.
- **Speaks local contracts and billing.** Running account bills, CPWD and FIDIC-style contracts, GST, retention and material recovery.
- **Learns each company's way of working.** Its report formats, approval rules, rates and standard procedures.
- **Owns the workflow end to end.** Draft, route, chase, record, with a person approving at the decision point and a full audit trail.
- **Priced for mid-size firms.** Per project or per site, not enterprise licences.

## Roadmap

We start narrow: three agents proven on live sites with paying pilot customers, then widen the agent team once the numbers hold.

```mermaid
flowchart LR
  P1[1. Build the MVP - months 1-3] -->|Gate: agents work on real customer documents| P2[2. Pilot - months 4-6]
  P2 -->|Gate: time saved is measured and pilots will pay| P3[3. Expand - months 7-12]
  P3 -->|Gate: customers renew and refer others| P4[4. Scale - year 2]
```

Each phase starts only when the gate before it is met. Month counts run from the project start and are a first estimate.

## Business model, risks and open questions

We charge a monthly subscription per active project, tiered by how many agents a company switches on. A paid 12-week pilot comes first and is credited to the subscription. Integrations and custom agents for large EPC firms are sold as services.

| Risk | How we handle it |
| --- | --- |
| Wrong answers or invented references | Every answer cites its source page and revision; agents say so when the source is missing; people approve every commitment |
| Site staff do not adopt it | Voice and WhatsApp input first, so site staff need no new app in the first phase |
| Poor scans and messy drawings | A document reading pipeline for scans and drawings; unreadable files are flagged, not guessed |
| Data security and confidentiality | Each company's data kept separate, role-based access, audit logs, and hosting in India where customers require it |
| ERP and scheduling integrations take too long | Start from Excel and email exports; build connectors only for the systems pilot customers actually use |
| Procore, Autodesk or Powerplay ship the same features | Focus on companies outside those platforms and on local contracts, billing and languages |
| Liability for decisions | Agents recommend; qualified people approve; every step is recorded |

Open questions to settle before the pilot:

- [ ] Which market goes first: Indian mid-size contractors, or a wider region?
- [ ] Which three workflows does the pilot cover?
- [ ] Which 2 to 3 pilot customers, and who champions it inside each?
- [ ] Site input through the WhatsApp Business API or our own mobile app?
- [ ] Which AI models and hosting set-up (cloud region, private deployment option)?
- [ ] Pricing per project, per site or per user?
