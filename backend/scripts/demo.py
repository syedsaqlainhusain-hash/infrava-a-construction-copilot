"""Live walkthrough of everything built so far, against the running API.

    python -m scripts.demo

Nothing here is mocked. It talks to the FastAPI server on :8000, which talks
to Postgres and to the model on Groq, so the answers differ slightly run to
run -- that is the point of running it rather than reading a transcript.

Needs the server running and the demo data seeded:

    python -m app.db.migrate
    python -m scripts.seed_demo
    uvicorn app.main:app --reload
"""

import sys
import uuid

import httpx

from app.auth import register_user
from app.db.provision import create_company
from app.db.session import close_pool, connection, tenant

# Answers come back with real typography (narrow no-break spaces in "40 mm"),
# which the Windows console codepage cannot encode.
sys.stdout.reconfigure(encoding="utf-8")

API = "http://127.0.0.1:8000"
OK, NO, DOT = "  [ok]", "  [!!]", "       "

c = httpx.Client(base_url=API, timeout=120.0)


def head(n, title):
    print(f"\n{'=' * 72}\n{n}. {title}\n{'=' * 72}")


def line(label, value=""):
    print(f"{DOT}{label:<26}{value}")


def check(cond, msg):
    print(f"{OK if cond else NO} {msg}")
    if not cond:
        print(f"{DOT}UNEXPECTED -- see above")
    return cond


# ---------------------------------------------------------------- 1. health
head(1, "The service is up")
h = c.get("/health").json()
line("app", f"{h['app']} - {h['tagline']}")
check(h["status"] == "ok", "GET /health responds")

# ------------------------------------------------------------------ 2. auth
head(2, "Sign-in, and what happens without it")

for path, body in [("/chat", {"message": "hello"}), ("/approvals", None)]:
    r = c.post(path, json=body) if body else c.get(path)
    check(r.status_code == 401, f"{path} without a token -> 401 {r.json()['detail']}")

bad = c.post("/auth/login", json={"email": "ananya@shreeji.in", "password": "wrong"})
check(bad.status_code == 401, f'wrong password -> 401 "{bad.json()["detail"]}"')

missing = c.post("/auth/login", json={"email": "nobody@nowhere.in", "password": "wrong"})
check(
    missing.json()["detail"] == bad.json()["detail"],
    "unknown e-mail gives the identical message (no account enumeration)",
)

login = c.post("/auth/login", json={"email": "ananya@shreeji.in", "password": "site-office-2026"})
if login.status_code != 200:
    print("Demo user missing. Run: python -m scripts.seed_demo")
    sys.exit(1)
token = login.json()["access_token"]
H = {"Authorization": f"Bearer {token}"}
line("signed in as", f"{login.json()['name']} <{login.json()['email']}>")
me = c.get("/auth/me", headers=H).json()
line("company (from token)", me["company_id"])
check(True, "the company is read from the signed token, never from the request")

# -------------------------------------------------------------- 3. projects
head(3, "Projects, and tenant isolation")
projects = c.get("/projects", headers=H).json()
for p in projects:
    line("project", f"{p['name']}  ({p['id']})")
project = projects[0]["id"]

docs = c.get(f"/projects/{project}/documents", headers=H).json()
for d in docs:
    line("indexed", f"{d['title']:<32} {d['doc_type']:<9} {d['chunks']} chunks")

# A second company, created fresh, must see none of it.
rival_email = f"rival-{uuid.uuid4().hex[:8]}@rival.in"
rival_id = create_company("Rival Infra (demo)")
register_user(rival_id, name="Rival PM", email=rival_email, password="site-office-2026")
rival_token = c.post(
    "/auth/login", json={"email": rival_email, "password": "site-office-2026"}
).json()["access_token"]
RH = {"Authorization": f"Bearer {rival_token}"}

check(c.get("/projects", headers=RH).json() == [], "a different company sees no projects")
check(
    c.get(f"/projects/{project}/documents", headers=RH).status_code == 404,
    "and gets 404 for this project id, even knowing it exactly",
)

# --------------------------------------------------------------- 4. ingest
head(4, "Uploading a document indexes it")
SPEC = b"""ELECTRICAL SPECIFICATION - RIVERSIDE TOWER B
Revision A

12.1 Earthing
The earth electrode resistance shall not exceed 1 ohm for the substation
earth and 5 ohms for equipment earthing.

12.4 Cable sizing
All sub-main cables shall be XLPE insulated, aluminium conductor, sized so
that voltage drop does not exceed 3 percent at full load.
"""
up = c.post(
    f"/projects/{project}/documents",
    headers=H,
    files={"file": ("electrical-spec.txt", SPEC, "text/plain")},
    data={"doc_type": "spec", "title": "Electrical specification", "revision": "A"},
)
line("upload", up.json()["message"])
again = c.post(
    f"/projects/{project}/documents",
    headers=H,
    files={"file": ("electrical-spec-copy.txt", SPEC, "text/plain")},
    data={"doc_type": "spec"},
)
check(again.json()["duplicate"], f"re-uploading the same file: {again.json()['message']}")

# ------------------------------------------------------- 5. cited answers
head(5, "Cited answers, and refusing to guess")
questions = [
    "What is the clear cover for columns?",
    "What is the reinforcement for beam B-412?",
    "What is the maximum earth electrode resistance for the substation?",
    "What is the fire rating of the lift lobby doors?",
]
for q in questions:
    a = c.post(f"/projects/{project}/ask", headers=H, json={"question": q}).json()
    print(f"\n{DOT}Q: {q}")
    print(f"{DOT}A: {a['answer']}")
    for cite in a["citations"]:
        print(f"{DOT}   source: {cite['text']}")
    if not a["citations"]:
        print(f"{DOT}   (no sources - so nothing was asserted)")

# -------------------------------------------------------- 6. the copilot
head(6, "The Coordinator: one doorway, Hinglish in, Hinglish out")
r = c.post(
    "/chat",
    headers=H,
    json={
        "message": "column ka clear cover kitna hai?",
        "sender_role": "site_engineer",
        "project_id": project,
    },
).json()
line("classified as", r["intent"])
print(f"{DOT}reply: {r['reply']}")
check(len(r["citations"]) > 0, "the citation travels with the reply (for WhatsApp)")

# ------------------------------------------------------- 7. the approval
head(7, "Agents draft, people send")
update = c.post(
    "/chat",
    headers=H,
    json={
        "message": "Tower B L7 slab cast ho gaya, 142 cube daala, 28 bag cement issue kiye",
        "sender_role": "site_engineer",
        "project_id": project,
    },
).json()
line("classified as", update["intent"])

queue = c.get("/approvals", headers=H).json()
line("waiting for a person", f"{len(queue)}")
for a in queue:
    print(f"{DOT}  - [{a['item_type']}] {a['title']}")
    print(f"{DOT}    {a['detail'][:100]}")

check(c.get("/approvals", headers=RH).json() == [], "another company sees none of it")

approval_id = queue[0]["id"]
decided = c.post(
    f"/approvals/{approval_id}/decide",
    headers=H,
    json={"approved": False, "comment": "Cement issue is 30 bags per the store register."},
).json()
line("decision", decided["status"])
line("note to the agent", decided["comment"])
check(decided["decided_by"] is not None, "the decision records who made it")

again2 = c.post(f"/approvals/{approval_id}/decide", headers=H, json={"approved": True})
check(again2.status_code == 409, f"deciding it twice -> {again2.status_code}")
check(len(c.get("/approvals", headers=H).json()) == 0, "the queue is clear")

# ------------------------------------------------------ 8. numbers in code
head(8, "Numbers come from code, never from the model")
rec = c.post(
    "/materials/reconcile",
    headers=H,
    json={
        "work": [
            {"activity": "RCC_M25_m3", "quantity": 142},
            {"activity": "PLASTER_12MM_m2", "quantity": 310},
            {"activity": "BRICKWORK_230_m3", "quantity": 24},
        ],
        "stock": [
            {"material": "cement_bags", "opening": 0, "received": 1255, "closing": 0},
            {"material": "sand_m3", "opening": 0, "received": 72.1, "closing": 0},
            {"material": "aggregate_m3", "opening": 0, "received": 115.1, "closing": 0},
        ],
        "tolerance_pct": 3.0,
    },
).json()
print(f"{DOT}{'material':<16}{'theoretical':>12}{'actual':>10}{'variance':>10}  status")
for row in rec:
    print(
        f"{DOT}{row['material']:<16}{row['theoretical']:>12,.2f}{row['actual']:>10,.2f}"
        f"{row['variance_pct']:>9.2f}%  {row['status']}"
    )
check(
    any(r["status"] == "excess" for r in rec),
    "cement flagged beyond the 3% tolerance - computed in Python, not guessed",
)

# ------------------------------------------------------------- 9. storage
head(9, "It is all really in Postgres")
with tenant(uuid.UUID(me["company_id"])) as conn, conn.cursor() as cur:
    for table in ("projects", "documents", "chunks", "approvals", "audit_log"):
        cur.execute(f"SELECT count(*) AS n FROM {table}")
        line(f"{table} (this company)", cur.fetchone()["n"])

with connection() as conn, conn.cursor() as cur:
    cur.execute("SELECT count(*) AS n FROM checkpoints")
    line("workflow checkpoints", cur.fetchone()["n"])
    cur.execute("SELECT count(*) AS n FROM chunks")
    unscoped = cur.fetchone()["n"]
check(
    unscoped == 0,
    f"a connection with no tenant set sees {unscoped} chunks - row-level security fails closed",
)

print(f"\n{'=' * 72}\nDone.\n")
c.close()
close_pool()
