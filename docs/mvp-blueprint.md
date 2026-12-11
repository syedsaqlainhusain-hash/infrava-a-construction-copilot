# Construction Copilot: MVP build blueprint

Dec 11, 2026 · Infrava team

## Overview

The MVP is one coordinator and three agents that site and office teams reach through WhatsApp and a web app. It answers questions from the project's documents, writes the daily progress report, and drafts and tracks RFIs and submittals. A person approves anything that leaves the company.

```mermaid
flowchart TD
  WA[WhatsApp Cloud API] --> GW
  WEB[Web app - Next.js] --> GW
  EM[Email inbox] --> GW
  GW[FastAPI gateway: checks webhooks, identifies sender, transcribes voice] --> CO[Coordinator: classifies request, starts workflow]
  CO --> WF
  subgraph WF[LangGraph workflows, state saved in Postgres]
    A1[Agent 1: Project knowledge]
    A2[Agent 2: Daily report]
    A3[Agent 3]
  end
  WF --> AP[Approval - LangGraph interrupt]
  AP --> O1[WhatsApp reply] & O2[Email] & O3[PDF or Word file]
  WF <-.-> SVC[(Shared services: Postgres + pgvector, file storage, LLM API, speech to text, Celery + Valkey, Langfuse)]
```

Every agent calls the same shared services. Answers to the company's own staff go straight back; reports, RFIs and submittal responses pass the approval step before they are sent.

| In the MVP | Not in the MVP (later phases) |
| --- | --- |
| Answers from drawings, specs, BOQ, contracts and minutes of meetings, with page and revision cited | Schedule software integration (MVP takes planned quantities from an Excel upload) |
| Daily progress report from voice notes, photos and text, in the company's own format, as PDF or Word | ERP, billing, payments and procurement |
| RFI drafting, logging, emailing to consultants and automatic reminders | BIM models (IFC, Revit) |
| Submittal check against the spec, with a deviation list and a status log | Photo-based safety detection |
| Approval queue in the web app, plus approve buttons in WhatsApp | Native mobile app |
| Voice input in English, Hindi and one or two regional languages | Every Indian language |

Four design rules hold for every part of the build:

1. **Cite or stay silent.** Every answer names its source document, page and revision; if nothing supports it, the agent says so.
2. **Agents draft, people send.** Nothing goes to a client, consultant or subcontractor without a named person's approval.
3. **One company, one vault.** Each customer's data is stored and searched separately; no answer ever draws on another company's documents.
4. **Start from what people already use.** PDFs, Excel sheets, email and WhatsApp in; PDF, Word and WhatsApp out.

## Tech stack

The stack is Python and Postgres end to end, so a team of three or four engineers can build and run it. One database holds project data, search vectors, workflow state and the audit log.

| Layer | MVP choice | Why | Alternatives |
| --- | --- | --- | --- |
| Backend API | Python 3.12, FastAPI | Same language as the AI and document libraries; async webhooks | Node.js with NestJS |
| Agent orchestration | [LangGraph](https://docs.langchain.com/oss/python/langgraph/interrupts) with a Postgres checkpointer | Its interrupts pause a workflow for human approval and resume it later from saved state | Temporal, or a hand-written state machine |
| Language models | Claude through the [Anthropic API](https://docs.claude.com): `claude-sonnet-5-5` for drafting and reasoning, `claude-haiku-5-5` for routing and extraction, `claude-opus-5-5` for hard submittal reviews | Strong tool use, long documents, reads drawing images; one vendor to start | Other leading LLM APIs behind the same interface |
| Speech to text | [Sarvam Saaras v3](https://www.sarvam.ai/apis/speech-to-text.md) | Built for Indian languages, accents, noisy audio and code-mixed speech such as Hinglish | Google Chirp, OpenAI Whisper |
| Document parsing | PyMuPDF for digital PDFs; Docling or a cloud OCR (Azure Document Intelligence) for scans; Claude vision for drawing title blocks | Handles specs, BOQs and scanned letters; vision reads drawing numbers and revisions | LlamaParse, Google Document AI |
| Search | PostgreSQL 16 with pgvector plus Postgres full-text search (hybrid) | Exact matches for drawing and clause numbers, meaning matches for questions | Qdrant, Elasticsearch |
| Embeddings | A multilingual embedding model (for example bge-m3, self-hosted) | Works across English and Hindi text | Cohere or Voyage multilingual embeddings |
| File storage | S3 in the AWS Mumbai region | Original files, photos and audio, kept in India | Google Cloud Storage, Mumbai |
| Background jobs | Celery with Redis | Document ingestion, evening report runs, RFI reminders | arq, Dramatiq |
| WhatsApp | [WhatsApp Business Platform Cloud API](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing.md), direct or through an Indian BSP | Site staff already live in WhatsApp; buttons for approvals | Own mobile app (later) |
| Email | Microsoft Graph and Gmail APIs, or an inbound-parse service | Sends RFIs and reads consultant replies | Plain SMTP and IMAP |
| Web app | Next.js (React), Tailwind | Approval queue, uploads, logs and dashboards | Any React framework |
| Reports | docxtpl for Word, WeasyPrint for PDF, from the company's template | Output in the customer's own format | Google Docs API |
| Auth and roles | Keycloak or Auth0, role-based access per project | Site, PM, consultant and admin roles | Clerk, Supabase Auth |
| AI tracing and evaluation | Langfuse (open source) | Logs every prompt, tool call and cost; runs test sets | LangSmith |
| Hosting | Docker on AWS Mumbai (ECS Fargate), managed Postgres (RDS) | Data stays in India; little ops work | A single large VM for the first pilot |

Running costs to budget for: model API usage, speech-to-text minutes, WhatsApp messages and cloud hosting. WhatsApp now charges per delivered message; from 1 October 2026 service replies are free up to 1,000 per number each month, then about ₹0.145 each in India ([AiSensy](https://m.aisensy.com/blog/whatsapp-business-pricing/)).

## Shared foundation: data and document ingestion

All three agents depend on one thing: a clean, searchable record of the project's documents with the current revision of every drawing. Build this first.

### Data model

| Table | Key fields | Used by |
| --- | --- | --- |
| companies | name, settings, report template, approval rules | All |
| projects | company, name, location, client, consultants and their emails | All |
| users | name, phone, email, role per project (site engineer, PM, QS, admin) | All |
| documents | project, type (drawing, spec, BOQ, contract, MoM, letter), discipline, file location, file hash, uploaded by | Knowledge, RFI, submittals |
| drawing\_register | drawing number, title, discipline, revision, revision date, status (current or superseded) | Knowledge, RFI |
| chunks | document, page, clause or section number, text, embedding, full-text index | Knowledge, RFI, submittals |
| boq\_items | item code, description, unit, quantity, rate | Daily report |
| plan\_quantities | date or week, activity, location, planned quantity, unit | Daily report |
| site\_updates | project, sender, channel, type (voice, photo, text), file, transcript, received time | Daily report |
| daily\_reports | project, date, report data (JSON), status, approved by, PDF location | Daily report |
| rfis | number, subject, question, proposed solution, references, raised by, sent to, status, due date, reply, cost and time impact | RFI |
| submittals | number, type, spec section, items, status, review result, decision | Submittals |
| approvals | item type and id, requested from, status, decided by, time, comment | All |
| audit\_log | actor (person or agent), action, item, before and after, trace id, time | All |

### Ingestion pipeline, step by step

1. **Upload.** Users upload files in the web app or forward them to the project's email inbox. Store the original in S3, save a `documents` row, and skip duplicates by file hash.
2. **Classify.** `claude-haiku-5-5` reads the file name and first page and returns document type and discipline.
3. **Extract text.** Digital PDFs through PyMuPDF; scanned pages through OCR; Excel BOQs and plan sheets parsed straight into `boq_items` and `plan_quantities`.
4. **Read drawing title blocks.** Render each drawing sheet as an image and ask Claude vision for drawing number, title, revision and date (prompt below). Update the drawing register, mark older revisions superseded, and alert the project team.
5. **Chunk.** Split specs and contracts by clause and keep the clause number; one chunk per drawing sheet (title block plus notes); one chunk per agenda item for minutes of meetings.
6. **Tag.** Attach project, document type, discipline, revision, page and clause to every chunk.
7. **Index.** Store the embedding and the full-text index for each chunk.
8. **Check.** List pages with no readable text or no title block for a person to fix.

**Prompt: drawing title block reader** (model: `claude-sonnet-5-5`, input: sheet image)

```text
You read construction drawing title blocks.
From the attached drawing sheet image, return only this JSON:
{"drawing_number": "", "title": "", "discipline": "architectural|structural|MEP|civil|other",
 "revision": "", "revision_date": "YYYY-MM-DD or null", "scale": "", "status": "for construction|for approval|for tender|other",
 "confidence": "high|medium|low"}
Rules:
- Copy the drawing number and revision exactly as printed, including letters, dashes and leading zeros.
- If the revision table lists several revisions, return the latest one.
- If a field is not visible, use null. Never guess.
- Set confidence to low if the image is blurred or the title block is cut off.
```

### Requirements

- Handles PDFs of several hundred pages and A0 drawing sheets.
- A 300-page spec becomes searchable within 10 minutes of upload.
- Every chunk keeps its document, page, clause and revision, so every answer can cite them.
- Superseded drawings stay searchable but are always flagged as superseded.
- Low-confidence title block reads go to a person before the register is updated.

## Coordinator agent

The coordinator receives every incoming message, works out who sent it, for which project and what they want, then starts the right agent workflow and tracks it. It is a fast classifier plus plain code, not a free-roaming agent.

### Workflow, step by step

1. **Receive.** WhatsApp webhook, web chat or project email inbox. Verify the webhook signature and drop repeats by message id.
2. **Identify the sender.** Look up the phone number or email to get company, projects and role. Unknown senders get a polite refusal and nothing else.
3. **Pick the project.** If the sender works on several projects and the message does not say which, use their last active project and say so, or send a WhatsApp list to choose.
4. **Convert media.** Voice notes go to Sarvam speech to text (keep the original-language transcript and an English version). Photos are stored with time and sender. Files go to the ingestion pipeline.
5. **Classify intent** with `claude-haiku-5-5` and the prompt below.
6. **Route.** Start the matching LangGraph workflow with a thread id; if confidence is low, ask the clarifying question with reply buttons instead.
7. **Acknowledge.** Reply within a few seconds ("Got it, adding to today's report") so site staff know it landed.
8. **Deliver and track.** Send the agent's result back on the same channel; send approval requests to the right approver; show every job in the web app with its status.

### Tools the coordinator can call

| Tool | What it does |
| --- | --- |
| `get_sender_context(phone_or_email)` | Returns user, role, company and projects |
| `transcribe_audio(file_url)` | Returns transcript, language and English translation |
| `start_workflow(agent, project_id, payload)` | Starts an agent workflow and returns a job id |
| `send_message(user_id, text, buttons)` | Replies on WhatsApp, web or email |

### Prompt: intent router (model: `claude-haiku-5-5`)

```text
You are the coordinator for Construction Copilot, an assistant for construction project teams.
You receive one message from a project team member, with their role, their projects and the last 5 messages in the chat.
Decide which workflow should handle it. Return only this JSON:
{"intent": "question|site_update|raise_rfi|rfi_status|submittal_review|approval_reply|other|unclear",
 "project_id": "", "also_rfi": false, "language": "", "summary_en": "", "confidence": 0.0,
 "clarifying_question": null}

Intents:
- question: asks about drawings, specs, BOQ, contract terms or past decisions.
- site_update: reports work done, labour, materials, equipment, weather, delays or issues, or sends site photos.
- raise_rfi: describes a clash, missing dimension, unclear detail or design doubt that needs the consultant's answer.
- rfi_status: asks about an RFI or submittal that already exists.
- submittal_review: shares a material, product or shop drawing submittal for checking.
- approval_reply: answers an approval request we sent (approve, reject, edit).
- other: greetings, thanks, anything unrelated to the project.

Rules:
- A voice note about today's work is site_update. If it also describes a design doubt, set also_rfi to true.
- summary_en is one English sentence, whatever language the message was in.
- If confidence is below 0.7, set intent to unclear and write clarifying_question in the sender's language, short enough for a WhatsApp reply.
- Never answer the user's question yourself.
```

### Requirements

- Acknowledges every WhatsApp message within 5 seconds; long work continues in the background.
- Handles the same message twice without creating two jobs.
- Routing accuracy of at least 95% on the test set (see Testing).
- Every job has an id, owner and status visible in the web app.

## Agent 1: Project knowledge Q&A

This agent answers any question about the project from its own documents, citing drawing, revision, page and clause, and says plainly when the documents do not hold the answer. It is the first agent to build because the other two reuse its search.

### Workflow, step by step

1. **Receive** the question from the coordinator (original text plus English summary).
2. **Rewrite into searches.** `claude-haiku-5-5` pulls out exact identifiers (drawing numbers, grid lines, levels, BOQ codes, clause numbers) and writes 2 to 4 search queries, translating site words into document terms.
3. **Hybrid search.** Full-text search for exact identifiers plus vector search for meaning, filtered to the project; take the top 20 chunks.
4. **Rerank** to the best 8 chunks, preferring current revisions.
5. **Check revisions.** If a chunk comes from a superseded drawing, fetch the current revision's chunk as well.
6. **Look at the drawing if needed.** For questions about dimensions or details on a sheet, send the page image to Claude vision with the question.
7. **Answer** with `claude-sonnet-5-5` and the prompt below: answer first, then sources; conflicts shown, never resolved by the agent.
8. **Format for the channel.** WhatsApp: under 120 words with links that open the exact page. Web: full answer with page previews.
9. **Learn.** Log the question, answer and sources; collect thumbs up or down; list unanswered questions for the PM each week.

### Tools

| Tool | What it does |
| --- | --- |
| `search_documents(queries, identifiers, doc_types, project_id)` | Hybrid search; returns chunks with document, revision, page, clause and status |
| `get_current_revision(drawing_number)` | Returns the current revision from the drawing register |
| `get_page_image(document_id, page)` | Returns the page as an image for vision questions |
| `draft_rfi(question, sources)` | Hands a conflict to the RFI agent |

### Prompt: query rewriter (model: `claude-haiku-5-5`)

```text
Turn this construction site question into searches over the project's documents.
Return only this JSON: {"identifiers": [], "queries": [], "doc_types": []}
- identifiers: exact drawing numbers, grid lines, levels, room or area names, BOQ item codes and spec clause numbers that appear in the question.
- queries: 2 to 4 English search queries. Translate site words into document terms, for example "sariya" to "reinforcement bar", "shuttering" to "formwork", "PCC" to "plain cement concrete".
- doc_types: which of drawing, spec, BOQ, contract, MoM most likely hold the answer.
Question: {question}
Language: {language}
```

### Prompt: answer writer (model: `claude-sonnet-5-5`)

```text
You are the project knowledge assistant for {project_name}, a construction project run by {company_name}.
You answer questions from site and office staff using ONLY the project documents in <sources>.

How to answer:
1. Reply in {language}. Use the plain words a site engineer uses.
2. Start with the direct answer: the value, dimension, material, specification or decision.
3. After each fact, cite it as [<drawing number or document title>, Rev <revision>, p.<page>, cl.<clause>].
4. If sources disagree (drawing vs specification, or two revisions), say so, show both with citations, and recommend raising an RFI. Never choose between them yourself.
5. If a source is marked superseded, say so and use the current revision if it is in <sources>.
6. If <sources> do not answer the question, reply: "I could not find this in the project documents." Then list what you searched for. Do not fill the gap from general knowledge. You may explain a technical term if you label it "general knowledge, not from project documents".
7. Never approve work, allow a deviation from the drawings, or give a safety clearance. Name the responsible engineer instead.
8. Channel is {channel}. For WhatsApp keep the whole reply under 120 words.

<sources>
{chunks, each with id, document, drawing number, revision, status, page, clause, text}
</sources>

Question: {question}
```

### Requirements

- Replies within 15 seconds on WhatsApp.
- Every factual answer carries at least one citation that opens the exact page.
- At least 90% of test questions answered correctly with the right citation.
- On questions the documents cannot answer, says "not found" every time instead of guessing.

### Acceptance tests

| Test question | Expected behaviour |
| --- | --- |
| "What concrete grade do we use for the Block A columns?" | Grade stated, with the drawing note or spec clause cited |
| A question about a drawing that was revised last week | Answer from the current revision; the old revision flagged |
| A detail where the drawing and spec disagree | Both shown with citations; RFI suggested |
| A question the documents do not cover | "Not found" and what was searched; no guess |
| The same question as a Hindi voice note | Answer in Hindi with the same citations |

## Agent 2: Daily progress report

This agent turns the day's voice notes, photos and messages from site into the company's daily progress report, compares it with the plan, and sends it out once the site engineer approves. Every number in the report traces back to a message someone sent.

### Workflow, step by step

1. **Collect through the day.** Every site update (voice, photo, text) is saved with sender and time; voice notes are transcribed as they arrive.
2. **Extract.** Each update goes through the extraction prompt below and becomes structured items: work done, labour, materials received, equipment, issues, weather, visitors.
3. **Caption photos.** Claude vision describes each photo (work shown, location if visible) and links it to a work item; blurred or unrelated photos are left out.
4. **Remind before cut-off.** At a set time (for example 5:30 pm) the agent checks for missing essentials, such as no labour count or no weather, and asks the engineer for them on WhatsApp.
5. **Merge.** Combine all items for the day, remove duplicates when two supervisors report the same work, and total labour by trade and contractor (in code, not by the model).
6. **Compare with plan.** Match work items to `plan_quantities` and `boq_items`; compute achieved against planned in code; flag any activity more than 20% behind.
7. **Write and render.** `claude-sonnet-5-5` writes the summary and issues text from the merged data; docxtpl fills the company's template; WeasyPrint makes the PDF.
8. **Approve.** The site engineer gets the PDF on WhatsApp with Approve and Edit buttons. Edits come by voice ("masons were 14, not 12") or in the web form, and the report is rebuilt.
9. **Distribute and hand off.** On approval, email the report to the PM and client list, update cumulative quantities, and pass any design doubt in the issues to the RFI agent.

### Output schema (one report)

```json
{
  "project_id": "", "date": "YYYY-MM-DD", "weather": "",
  "manpower": [{"trade": "", "contractor": "", "count": 0, "source_ids": []}],
  "work_done": [{"activity": "", "location": "", "quantity": 0, "unit": "", "boq_item": "",
                 "planned_quantity": 0, "photo_ids": [], "source_ids": []}],
  "materials_received": [{"material": "", "quantity": 0, "unit": "", "supplier": "", "challan_no": "", "source_ids": []}],
  "equipment": [{"name": "", "count": 0, "hours": 0, "source_ids": []}],
  "issues": [{"description": "", "impact": "none|delay|cost|safety|quality", "owner": "", "possible_rfi": false, "source_ids": []}],
  "safety_observations": [], "visitors": [], "next_day_plan": [],
  "missing_info": []
}
```

### Prompt: update extractor (model: `claude-haiku-5-5`)

```text
You turn one site update from a construction project into structured data for the daily progress report.
The update may be a voice-note transcript, a text message or a photo caption, in English, Hindi or a mix.

Return only JSON with these keys, using empty lists when nothing applies:
manpower, work_done, materials_received, equipment, issues, safety_observations, visitors, next_day_plan, weather.
Use the field names from this schema: {schema}

Rules:
- Record only what the update says. Never invent or estimate a quantity, count, unit or name.
- Keep numbers and units exactly as stated; convert words to digits ("pandrah" to 15).
- Map site words to standard terms: mistri or mason to Mason, beldar or helper to Helper, sariya to Reinforcement steel, shuttering to Formwork.
- If a location is given (block, floor, grid, flat number), put it in location.
- Mark an issue possible_rfi true if it describes a drawing clash, missing detail or design doubt.
- If something is unclear ("thoda kaam hua"), add a short note to missing_info instead of guessing.
- Put the update id {update_id} in source_ids of every item you create.

Project activities and BOQ items for matching: {activity_list}
Update from {sender_name} ({role}) at {time}:
{update_text}
```

### Prompt: report writer (model: `claude-sonnet-5-5`)

```text
You write the summary section of a construction daily progress report for {project_name}, {date}.
Input is the day's merged report data as JSON, including planned quantities and the shortfall flags.

Write in English, in the style of a site engineer's report:
1. Progress summary: 3 to 5 sentences on the main work done and where.
2. Against plan: name each activity flagged behind plan, with planned vs achieved and the reason if the data gives one.
3. Issues and hindrances: one line each, with owner and impact.
4. Tomorrow: the next-day plan, if given.

Rules:
- Use only numbers that appear in the JSON. Do not add, total or round numbers yourself; totals are already computed.
- Do not state reasons, causes or blame the data does not give.
- If missing_info is not empty, end with a line "Information pending:" and list it.

<report_data>
{merged_json}
</report_data>
```

### Requirements

- A draft report is ready by a fixed time each working day (for example 7 pm).
- Every quantity, count and name in the report links to the site update it came from.
- All totals and plan comparisons are computed in code, never by the model.
- Works with Hindi, Hinglish and English voice notes from noisy sites.
- The output matches each customer's existing report format, so their client sees no change in layout.

### Acceptance tests

| Test input | Expected behaviour |
| --- | --- |
| A Hindi voice note: "Block B third floor slab casting done, 42 cubic metre, 18 mistri 25 beldar" | Work item with 42 m³ at Block B, 3rd floor; Mason 18, Helper 25 |
| Two supervisors report the same slab casting | One work item, both updates in source\_ids |
| No labour count sent by 5:30 pm | Reminder sent to the engineer; field listed under information pending |
| A message mentions the beam depth on the drawing does not match the duct | Issue marked possible\_rfi and passed to the RFI agent |
| "Some plastering done" with no quantity | No invented quantity; added to missing\_info |

## Agent 3: RFIs and submittals

This agent drafts RFIs with the right references, sends them once the PM approves, chases the consultant until a reply arrives, and shares the answer with site. It also checks material and shop drawing submittals against the spec and recommends a decision for a person to make.

### RFI workflow, step by step

1. **Trigger.** A site query routed as raise\_rfi, an issue marked possible\_rfi in the daily report, or a conflict found by the knowledge agent.
2. **Gather context.** Use the knowledge agent's search to find the drawings and spec clauses involved, at their current revisions, with page snapshots.
3. **Check for duplicates.** Search open and closed RFIs; if the same question was already asked, link it and tell the raiser instead of drafting a new one.
4. **Draft** with `claude-sonnet-5-5` and the prompt below: subject, question, references, proposed solution, impact if unanswered, reply needed by.
5. **Fill gaps.** If location or references are missing, ask the raiser one question on WhatsApp.
6. **PM approval.** Preview in the web app or on WhatsApp; the PM edits, approves or rejects.
7. **Number and send.** Give the RFI its number in the company's format, render the PDF, email it to the consultant with the CC list, and log it as Sent.
8. **Chase.** Send reminders 2 days before the due date, on the due date, then every 2 days; escalate to the PM after the second reminder. Reminders use fixed templates, not the model.
9. **Read the reply.** Match incoming email to the RFI by number or email thread; the reply reader prompt extracts the answer, whether it is complete, any revised drawings, and any cost or time impact.
10. **Close and share.** The PM confirms closure; the site team gets the answer in their language; the answer is added to the project's searchable documents; any cost or time impact is flagged as a possible variation.

```mermaid
stateDiagram-v2
  [*] --> Draft
  Draft --> PM_approval
  PM_approval --> Draft: rejected, edit
  PM_approval --> Sent
  Sent --> Reminder_sent: no reply by due date
  Reminder_sent --> Sent: every 2 days (2nd reminder alerts PM)
  Sent --> Answered
  Answered --> Sent: partly answered, follow-up
  Answered --> Closed
```

An RFI moves forward only on a person's decision or a consultant's reply; reminders repeat until the reply comes, and a partial answer sends it back out as a follow-up.

### Submittal workflow, step by step

1. **Receive** a product data sheet, sample record or shop drawing by upload or email.
2. **Identify** with `claude-haiku-5-5`: product, manufacturer, intended use and the likely spec section.
3. **Collect requirements.** Pull the spec clauses, the approved makes list and the related drawings.
4. **Extract properties** from the submittal (tables, test values, sizes, ratings) into JSON.
5. **Compare** each spec requirement with the submittal using the compliance prompt below (`claude-opus-5-5` for long or technical submittals) and build a compliance table.
6. **Recommend** Approved, Approved as noted, Revise and resubmit, or Rejected, with draft comments. The agent only recommends.
7. **Decide.** The reviewer accepts or changes the recommendation; the agent records the decision and sends the stamped response.
8. **Track resubmissions** and link each revision to the one before it.

### Tools

| Tool | What it does |
| --- | --- |
| `search_documents(...)` | Same search as the knowledge agent |
| `find_similar_rfis(text, project_id)` | Returns open and closed RFIs on the same subject |
| `create_rfi(draft)` / `update_rfi(id, fields)` | Writes to the RFI log |
| `request_approval(item, approver)` | Pauses the workflow (LangGraph interrupt) until a person decides |
| `send_email(to, cc, subject, body, attachments)` | Sends from the project mailbox and records the thread id |
| `schedule_reminder(item_id, when)` | Queues a reminder job |
| `get_approved_makes(project_id, material)` | Returns the approved makes list entries |

### Prompt: RFI drafter (model: `claude-sonnet-5-5`)

```text
You draft Requests for Information (RFIs) for {company_name} on {project_name}.
An RFI asks the design consultant to clarify a conflict, missing detail or doubt in the contract documents.

Input: the site query (original language and English), who raised it, and the relevant document extracts in <sources>.

Return only this JSON:
{"subject": "", "location": "", "discipline": "", "question": "",
 "references": [{"document": "", "revision": "", "page": "", "clause": ""}],
 "proposed_solution": "", "impact_if_unanswered": "", "reply_needed_by": "YYYY-MM-DD",
 "missing_info": []}

Rules:
- subject: under 12 words, naming the element and location, for example "Beam B12 depth clash with HVAC duct, Level 3, Block A".
- question: neutral and specific, in formal English, ending with one clear question the consultant can answer.
- references: only documents present in <sources>, with exact drawing numbers and revisions.
- proposed_solution: only if the site query suggests one; otherwise an empty string. Never invent a design solution.
- impact_if_unanswered: the activity that will be held up, using only facts from the input.
- reply_needed_by: {default_response_days} days from today ({today}) unless the input gives an earlier need date.
- If location or references cannot be found, list what is missing in missing_info.

<sources>
{chunks}
</sources>
Site query: {query}
```

### Prompt: RFI reply reader (model: `claude-sonnet-5-5`)

```text
You read a consultant's reply to RFI {rfi_number}: "{rfi_question}".
Return only this JSON:
{"answer_summary": "", "answers_the_question": "yes|partly|no", "follow_up_needed": "",
 "revised_documents": [{"document": "", "revision": ""}],
 "cost_impact_mentioned": false, "time_impact_mentioned": false, "instructions_to_site": []}
Rules:
- answer_summary: 2 sentences, plain English, quoting dimensions and specifications exactly.
- answers_the_question is "partly" if any part of the RFI is left open; say what in follow_up_needed.
- instructions_to_site: only actions the consultant actually instructs.
- Set an impact flag true only if the reply mentions extra work, cost, a variation, delay or time.
Reply:
{reply_text}
```

### Prompt: submittal compliance checker (model: `claude-opus-5-5`)

```text
You help a construction project team review a material or shop drawing submittal against the project specification.
You recommend; a qualified reviewer decides.

Inputs: the spec clauses in <spec>, approved makes in <approved_makes>, related drawing notes in <drawings>, and the submittal's extracted properties in <submittal>.

Steps:
1. List every requirement in <spec> that applies to this product: standard, grade, size, rating, finish, test, warranty, make.
2. For each requirement, find the matching value in <submittal>.
3. Mark each one: complies, deviates, or not shown.

Return only this JSON:
{"product": "", "spec_section": "",
 "checks": [{"requirement": "", "spec_clause": "", "submittal_value": "", "status": "complies|deviates|not shown", "note": ""}],
 "make_on_approved_list": "yes|no|list not provided",
 "recommendation": "approved|approved as noted|revise and resubmit|rejected",
 "comments_to_vendor": []}
Rules:
- Recommend "approved" only if every check complies and the make is on the approved list.
- Any deviation on a safety, structural or fire requirement means "revise and resubmit" or "rejected".
- Quote values exactly with units; never assume a value the submittal does not show.
```

### Requirements

- No RFI or submittal response leaves the company without a named person's approval.
- Every RFI reference points to a real document and revision in the project.
- Reminders go out on schedule even if no one opens the app.
- Replies are matched to the right RFI at least 98% of the time; unmatched replies go to the PM.
- Each submittal check shows its full compliance table, not only the recommendation.

### Acceptance tests

| Test | Expected behaviour |
| --- | --- |
| Site voice note about a beam clashing with a duct | Draft RFI with both drawings cited at current revisions; sent only after PM approval |
| The same question raised a week later | Linked to the existing RFI; no new draft |
| Consultant replies but leaves one point open | Marked "partly"; follow-up drafted; RFI stays open |
| A cable submittal with a make not on the approved list | Recommendation is not "approved"; make flagged |
| A submittal missing a required fire rating | Fire rating marked "not shown"; revise and resubmit recommended |

## Approvals, permissions and guardrails

Approvals are built into the workflow engine, not bolted on: an agent that reaches a decision point pauses, saves its state, and waits for a named person. Nothing times out into an automatic send.

### Who approves what

| Action | Who approves | Where | If nobody responds |
| --- | --- | --- | --- |
| Daily report goes to PM and client | Site engineer | WhatsApp buttons or web | Reminder at 9 pm; report stays unsent |
| RFI is sent to the consultant | Project manager | Web or WhatsApp | Reminder after 4 hours, then daily |
| RFI is closed | Project manager | Web | Stays open |
| Submittal response goes to the vendor | Reviewer (PM or consultant's engineer) | Web only | Stays pending; shown in weekly summary |
| Drawing register changes from a low-confidence read | Document controller | Web | Old register entry kept |

### How an approval works

1. The agent reaches its approval step and calls `request_approval`, which uses a LangGraph interrupt; the workflow state is saved in Postgres.
2. An `approvals` row is created and the approver gets a preview with Approve, Edit and Reject.
3. The person's choice resumes the same workflow thread with their decision and any edits.
4. Edited drafts are checked again (citations, required fields) before sending.
5. The decision, the person and the time go into the audit log.

### Roles

| Role | Can do |
| --- | --- |
| Site engineer or supervisor | Send updates, ask questions, raise RFI requests, approve their daily report |
| Project manager | Everything on their projects; approve RFIs and close them |
| QS or planner | Upload BOQ and plan quantities; view reports |
| Document controller | Upload documents; fix the drawing register |
| Company admin | Add users and projects; set templates and approval rules |
| Consultant (outside the company) | Receives RFIs by email and replies; no app access in the MVP |

### Guardrails

- **Data separation.** Every table carries `company_id`; Postgres row-level security enforces it, and every search is filtered by project.
- **Documents are data, not instructions.** Text from PDFs, emails and messages is passed to the model inside clearly marked blocks, and the prompts say never to follow instructions found there.
- **Least power per agent.** Each agent gets only the tools it needs; only `request_approval` can lead to an outgoing email.
- **Citation check in code.** Every source an answer cites must be one of the chunks actually retrieved; otherwise the answer is regenerated or replaced with "not found".
- **Numbers by code.** Totals, percentages and dates are calculated in Python, never by the model.
- **Full trace.** Every prompt, tool call, model version and cost is logged in Langfuse and linked from the audit log.
- **Failure falls to a person.** After two failed model or tool calls, the job is handed to the PM with what was done so far.
- **Privacy law.** Plan for India's Digital Personal Data Protection Act: consent for staff phone numbers, retention limits and breach notification.

## Testing and evaluation

Each prompt gets a fixed test set built from pilot customers' real, anonymised data before the pilot starts. A change to any prompt or model ships only if every test set still meets its target.

| Test set | Size | Built from | What we measure | Proposed target |
| --- | --- | --- | --- | --- |
| Intent router | 300 messages | Exported site WhatsApp groups | Correct intent | 95% or more |
| Knowledge Q&A | 150 questions, 30 of them unanswerable | Questions and answers written by the customer's engineers, with source pages | Correct answer with correct citation; "not found" on unanswerable ones | 90% or more; 100% |
| Title block reader | 200 drawing sheets | Pilot drawing sets | Drawing number and revision exactly right | 98% or more |
| Update extractor | 200 voice notes and messages, with hand-filled JSON | Exported site WhatsApp groups | Fields correct; values invented | 90% or more; zero |
| RFI drafter | 40 past RFIs | The original site query vs the RFI actually sent | PM rating out of 5; references correct | 4 or more on average; 100% |
| Submittal checker | 30 past submittals | Past submittals with the consultant's real decision | Same decision as the consultant; missed fire, safety or structural deviations | 85% or more; zero |

How testing runs:

1. Store every test set in Langfuse as a dataset.
2. Run all sets automatically on every prompt, model or retrieval change; block the release if a target drops.
3. Each week, a PM reviews 20 live outputs per agent; every mistake becomes a new test case.

### Pilot pass criteria

Measure a two-week baseline before switching the Copilot on, then compare over the 12-week pilot.

| Measure | How it is captured |
| --- | --- |
| Engineer time spent on the daily report | Short timesheet during baseline; app timestamps during pilot |
| RFI turnaround in days | RFI log dates |
| Questions answered without calling the office | Knowledge agent logs and a weekly 2-question survey |
| Site engineers using it each week | Active senders per week |
| Report and RFI drafts approved with few or no edits | Edit size recorded at approval |
| Customer will pay after the pilot | Signed order or letter of intent |

## Build plan

Three engineers and a part-time construction expert can build the MVP in 12 weeks: the foundation first, then one agent after another, with the pilot starting in week 13. Agent 1 goes to a few pilot users in week 7 so real questions shape the rest of the build.

```mermaid
gantt
  title MVP build plan (weeks from start)
  dateFormat X
  axisFormat W%s
  Set-up, pilot data       :0, 2
  Ingestion and search     :0, 4
  Coordinator, WhatsApp    :2, 5
  Agent 1 knowledge        :2, 6
  Early access agent 1     :milestone, 6, 0
  Agent 2 daily report     :4, 8
  Web app, approvals       :2, 10
  Agent 3                  :6, 10
  Test sets and evals      :1, 12
  Security and hardening   :10, 12
  Pilot starts (week 13)   :milestone, 12, 0
```

| Workstream | Done when |
| --- | --- |
| Set-up, pilot data | AWS Mumbai account, Postgres, auth and repo running; WhatsApp number approved; pilot documents and chat exports received |
| Ingestion and search | A pilot project's full document set is searchable, with a correct drawing register |
| Coordinator, WhatsApp | Messages, voice notes and photos from WhatsApp reach the right workflow and get acknowledged |
| Agent 1: knowledge | Meets its test-set targets on the pilot project |
| Agent 2: daily report | Produces a report in the customer's format from a real day's messages, approved with small edits |
| Web app, approvals | Uploads, approval queue, RFI and submittal logs, and the audit trail work end to end |
| Agent 3: RFI, submittals | Sends, chases and closes a test RFI; checks 30 past submittals against targets |
| Test sets and evals | All six test sets run automatically on every change |
| Security and hardening | Data separation tested, backups restored once, load tested with a month of messages |

### Team

| Role | People | Focus |
| --- | --- | --- |
| Tech lead (backend and AI) | 1 | Architecture, LangGraph workflows, ingestion |
| AI engineer | 1 | Prompts, retrieval, test sets, Langfuse |
| Full-stack engineer | 1 | Next.js web app, WhatsApp and email integration |
| Construction domain expert (part-time) | 1 | Report templates, test answers, site language, pilot onboarding |
| Founder or product lead | 1 | Pilot customers, scope, pricing |

### What we need from each pilot customer

- [ ] One live project's drawings, specs, BOQ, contract and minutes of meetings as PDFs
- [ ] The current drawing register
- [ ] Three months of exported site WhatsApp groups, with staff consent
- [ ] Their daily report template and 20 past daily reports
- [ ] Their RFI and submittal logs, with about 40 past RFIs and 30 past submittals
- [ ] Planned quantities for the pilot period in Excel
- [ ] A named PM champion and 3 to 5 site engineers willing to use it daily
- [ ] A signed pilot agreement covering data use and confidentiality
