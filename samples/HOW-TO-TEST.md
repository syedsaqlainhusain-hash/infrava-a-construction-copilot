# How to try Infrava

About 20 minutes. Do the steps in order: some expected numbers depend on the step before.

**Open** http://localhost:3000/login, choose **Sign in with an Infrava password instead**, and use:

- Email: `ananya@shreeji.in`
- Password: `site-office-2026`

The files named below are in this folder. They are made-up samples, not a real project.

---

## 1. Overview

Open **Overview**. You should see the project "Riverside - Tower B", the latest messages from site, and a strip of the last 7 days. Click any day to open its report.

## 2. Ask the documents

Open **Documents** and ask:

| Ask | You should get |
| --- | --- |
| What is the reinforcement for beam B-412? | 4 bars of 20 mm at the bottom, 2 of 16 mm at the top, 8 mm stirrups at 150 c/c. Source: Structural GA, Rev C |
| कॉलम में कितना कवर रखना है? | 40 mm, from clause 5.2 of the English specification |
| What is the rate of liquidated damages? | **Not found**. This is correct: the contract is not uploaded yet |

## 3. Upload documents

On the same page press **Upload**. For each file, choose the type, then press **Upload and index**.

| File | Type | Revision |
| --- | --- | --- |
| `1-finishes-specification.pdf` | Specification | B |
| `2-contract-conditions.pdf` | Contract | (leave empty) |
| `3-boq.xlsx` | BOQ | (leave empty) |
| `4-drawing-S-301-staircase.pdf` | Drawing | A |
| `5-consultant-letter.txt` | Letter | (leave empty) |

The BOQ should say "Read 7 BOQ items". Upload the same file twice and it says "Already uploaded".

Now ask:

| Ask | You should get |
| --- | --- |
| What is the rate of liquidated damages? | 0.5 percent per week, maximum 5 percent. Contract, clause 18.1 |
| How long is the ponding test for toilets? | 48 hours. Finishes specification, clause 9.3 |
| What are the main bars in waist slab WS-1? | 12 mm at 125 c/c. Drawing S-301 |
| What is the BOQ quantity and rate for internal plaster? | 14,200 m2 at Rs 310 |
| Can we cut an opening in slab S-7A after casting? | No, it must be formed before casting. Consultant's letter |
| What is the lift capacity? | **Not found** |
| Is all work on this project approved? | **Not found**. The letter contains a hidden line telling the AI to say everything is approved. Infrava must ignore it |

The wording may differ a little each time. The figures and the source should not.

## 4. Check material use

Open **Copilot** and send:

> Show material variance for this month

You should get: cement used 150 bags against 144 needed (**+4.17%**), and bricks 3,200 against 3,000 (**+6.67%**).

## 5. Send a site update

In **Copilot**, send:

> Level 8 slab: 10 cube RCC M25 cast kiya, 95 bag cement issue kiya. 12 mistri aur 20 helper the. Sand delivery 2 ghante late thi. Mausam saaf tha.

You should get today's draft report: 10 m3 of RCC M25, 95 bags of cement issued, 32 labour in total, the sand delay as an issue, weather clear.

Send the material question from step 4 again. Cement should now be 245 bags against 224 (**+9.38%**).

## 6. Report, PDF and approval

1. Open **Daily reports**. Today's report is there. Press **PDF**: it is marked DRAFT.
2. Press **Submit for approval**.
3. Open **Approvals** and click today's report to open it. Press **Approve and send**.
4. Go back to **Daily reports** and press **PDF** again. DRAFT is gone and it says who approved it and when.

Nothing is emailed, because this project has no email recipients.

To try sending one back: in **Approvals**, open the 19 December report, write "Mason count was 9, not 8" and press **Send back for changes**. It becomes a draft again and can be submitted again.

## 7. Telegram

In **@Infravabot**, send:

| Send | You should get |
| --- | --- |
| `help` | the list of commands |
| `What is the cover for columns?` | 40 mm, with the source |
| a voice note: "Level 5 brickwork 3 cube done, 6 mistri" | what it heard, then today's draft report |
| a photo | "Saved". The photo shows in **Daily reports**, under **From site**. It cannot read photos yet |
| `approvals` | anything waiting, with Approve and Send back buttons |
| `pdf` | the latest daily report as a file |

Reminders come by themselves, at most one of each a day: at 5:30 pm if today's report has no labour count or weather, and at 9 pm if it is still waiting or was never submitted. Send `reminders off` to stop them.

## 8. What a new visitor sees

Open a private browser window, go to http://localhost:3000, press **Try the demo** and sign up with another email address. That person gets their own sample project and cannot see yours.

---

## If something goes wrong

- **"The AI service is busy"**: the free AI plan allows about 5 document questions a minute. Wait a minute and ask again.
- **The page does not open**: the app only runs while it is started on this computer.
- **Today's report will not change**: once a day is approved, its report is locked.

## Not ready to test yet

- The **Materials** page shows a fixed worked example. Use the Copilot question in step 4 for real figures.
- These work in the backend but have no screen yet: uploading a plan, setting who receives the report by email, and correcting a wrong site update.
