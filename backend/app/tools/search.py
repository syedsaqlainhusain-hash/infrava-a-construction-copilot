"""Retrieval over a project's documents.

Construction questions come in two shapes, and they need different matching:

- an identifier -- "beam B-412", "clause 5.2", "M25", "drawing S-204 Rev C".
  These must match exactly. Stemming and stop-word removal would ruin them:
  a search engine that treats "B-412" as "b" and "412" finds the wrong beam.
- a description -- "what cover is required for columns near soil". Here word
  forms must flex, so "casting" finds "cast".

So the query is run two ways and the results merged: Postgres full-text search
for the words, and literal containment for any identifier in the question.
A chunk matching an identifier is ranked above one that merely shares
vocabulary, because naming B-412 is a much stronger signal of relevance than
using the word "beam".

The third leg is by meaning (bge-m3 vectors, pgvector): it finds "curing" for
"how long must the slab stay wet", and an English clause for a Hindi question.
It is used when the model has been fetched and the database has pgvector
(schema_vector.sql); without either, the first two legs work alone. The legs'
scores are on unrelated scales, so they are merged by rank (`fuse`).

Nothing here writes an answer. It returns chunks with the document, revision,
page and clause attached, which is what lets an answer be cited (rule 2) and
what the citation check is verified against.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from uuid import UUID

from app.db.session import connection, tenant
from app.llm import embed

# Things that must match literally. Covers Indian construction conventions:
#   B-412, S-204, C-101   member and sheet marks
#   M25, M30, Fe500       concrete grades and steel grades
#   IS456, IS-1200        standards
#   5.2, 5.2.1            clause numbers
IDENTIFIER_RE = re.compile(r"\b(?:[A-Za-z]{1,4}[-/]?\d{1,5}[A-Za-z]?|\d{1,2}(?:\.\d+){1,3})\b")

# How much an exact identifier match is worth relative to a text rank.
# ts_rank_cd is typically well below 1, so this dominates -- deliberately.
IDENTIFIER_BOOST = 1.0

# A superseded drawing still answers "what did Rev B say", but it must never
# outrank the current sheet.
SUPERSEDED_PENALTY = 0.5

# Cosine similarity below which a chunk is not a match at all. A vector search
# always returns its nearest neighbours, however far, and "not found" must stay
# possible. Measured with bge-m3 (int8) on the sample specification: the right
# clause scored 0.43-0.61 (the low end was Hinglish); off-topic questions
# ("best biryani recipe") 0.26-0.42.
MIN_SIMILARITY = 0.40

# Reciprocal rank fusion: 1 / (RRF_K + rank), summed over the legs. 60 is the
# usual constant; it keeps first place in one leg from drowning the other.
RRF_K = 60


def place(doc_type: str | None, clause: str) -> str:
    """How a person names it: 'cl. 5.2' of a specification, 'item 3.2' of a BOQ."""
    return f"item {clause}" if doc_type == "boq" else f"cl. {clause}"


@dataclass(frozen=True)
class Hit:
    """One retrieved chunk, with everything a citation needs."""

    chunk_id: UUID
    document_id: UUID
    document_title: str
    doc_type: str
    revision: str | None
    status: str | None
    page: int | None
    clause: str | None
    content: str
    score: float

    def cite(self) -> str:
        """A human-readable citation: 'Structural spec Rev C, page 86, cl. 5.2'."""
        parts = [self.document_title]
        if self.revision:
            parts.append(f"Rev {self.revision}")
        if self.page is not None:
            parts.append(f"page {self.page}")
        if self.clause:
            parts.append(place(self.doc_type, self.clause))
        return ", ".join(parts)


def extract_identifiers(query: str) -> list[str]:
    """Pull the exact-match tokens out of a question."""
    seen: list[str] = []
    for match in IDENTIFIER_RE.findall(query):
        if match not in seen:
            seen.append(match)
    return seen


# The query is turned into an OR of its lexemes rather than an AND.
#
# Postgres's websearch_to_tsquery and plainto_tsquery both AND the terms
# together, which fails on real questions: "how much clear cover is needed for
# columns" requires the clause to contain "need", and the clause that actually
# answers it does not. OR-ing the lexemes lets the clause match on "clear",
# "cover" and "column", and ts_rank_cd then ranks chunks matching more terms,
# closer together, above chunks that happen to share one word.
#
# to_tsvector does the stop-word removal and stemming, so "casting" and "cast"
# meet in the middle, and "how much is for" contributes nothing.
SQL = """
WITH q AS (
    SELECT to_tsquery(
        'english',
        COALESCE(
            NULLIF(string_agg(quote_literal(lexeme), ' | '), ''),
            quote_literal('__no_match__')
        )
    ) AS tsq
    FROM unnest(to_tsvector('english', %(query)s))
)
SELECT
    c.id            AS chunk_id,
    c.document_id,
    d.title         AS document_title,
    d.doc_type,
    COALESCE(c.revision, dr.revision) AS revision,
    dr.status,
    c.page,
    c.clause,
    c.content,
    (%(patterns)s::text[] IS NOT NULL
        AND c.content ILIKE ANY (%(patterns)s::text[])) AS names_identifier,
    ts_rank_cd(c.tsv, q.tsq)
        + CASE WHEN %(patterns)s::text[] IS NOT NULL
                    AND c.content ILIKE ANY (%(patterns)s::text[])
               THEN %(boost)s ELSE 0 END
        - CASE WHEN dr.status = 'superseded' THEN %(penalty)s ELSE 0 END
                    AS score
FROM chunks c
JOIN documents d ON d.id = c.document_id
LEFT JOIN drawing_register dr ON dr.document_id = d.id
CROSS JOIN q
WHERE c.project_id = %(project_id)s
  AND (
        c.tsv @@ q.tsq
        OR (%(patterns)s::text[] IS NOT NULL AND c.content ILIKE ANY (%(patterns)s::text[]))
      )
  AND (%(doc_types)s::text[] IS NULL OR d.doc_type = ANY (%(doc_types)s::text[]))
ORDER BY score DESC, c.page NULLS LAST
LIMIT %(limit)s
"""

VECTOR_SQL = """
SELECT
    c.id            AS chunk_id,
    c.document_id,
    d.title         AS document_title,
    d.doc_type,
    COALESCE(c.revision, dr.revision) AS revision,
    dr.status,
    c.page,
    c.clause,
    c.content,
    false           AS names_identifier,
    1 - (c.embedding <=> %(vector)s::vector) AS score
FROM chunks c
JOIN documents d ON d.id = c.document_id
LEFT JOIN drawing_register dr ON dr.document_id = d.id
WHERE c.project_id = %(project_id)s
  AND c.embedding IS NOT NULL
  AND (%(doc_types)s::text[] IS NULL OR d.doc_type = ANY (%(doc_types)s::text[]))
ORDER BY c.embedding <=> %(vector)s::vector
LIMIT %(limit)s
"""


@lru_cache(maxsize=1)
def vector_ready() -> bool:
    """True if this database can search by vector. Asked once per process."""
    with connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM information_schema.columns"
            " WHERE table_name = 'chunks' AND column_name = 'embedding'"
        )
        return cur.fetchone() is not None


def to_vector(values: list[float]) -> str:
    """A vector as pgvector reads it: '[0.1,0.2]'."""
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


def fuse(by_words: list[dict], by_meaning: list[dict], limit: int) -> list[dict]:
    """Merge two ranked lists into one, best first. Pure.

    A chunk found by both legs outranks one found by either alone. The
    identifier boost and superseded penalty apply to the merged score exactly
    as they do to the text score, so B-412 still comes first and an old
    revision still comes last.
    """
    merged: dict[UUID, dict] = {}
    for leg in (by_words, by_meaning):
        for rank, row in enumerate(leg, start=1):
            entry = merged.setdefault(row["chunk_id"], {**row, "score": 0.0})
            entry["score"] += 1 / (RRF_K + rank)
            entry["names_identifier"] = entry["names_identifier"] or row["names_identifier"]
    for entry in merged.values():
        if entry["names_identifier"]:
            entry["score"] += IDENTIFIER_BOOST
        if entry["status"] == "superseded":
            entry["score"] -= SUPERSEDED_PENALTY
    return sorted(merged.values(), key=lambda r: -r["score"])[:limit]


def _search_by_meaning(cur, vector: str, params: dict) -> list[dict]:
    # The index is searched first and rows filtered (tenant, project) after, so
    # a plain index scan could return too few in a database of many companies.
    # This makes pgvector (0.8+) keep going until the limit is met.
    cur.execute("SELECT set_config('hnsw.iterative_scan', 'strict_order', true)")
    cur.execute(VECTOR_SQL, {**params, "vector": vector})
    return [r for r in cur.fetchall() if r["score"] >= MIN_SIMILARITY]


def search_documents(
    company_id: UUID,
    project_id: UUID,
    query: str,
    *,
    doc_types: list[str] | None = None,
    limit: int = 20,
) -> list[Hit]:
    """Find the chunks most likely to answer `query` within one project.

    Returns at most `limit` hits, best first. An empty list means nothing in
    the project matched -- which the agent must report as "not found" rather
    than answer from its own knowledge (rule 2).
    """
    identifiers = extract_identifiers(query)
    patterns = [f"%{i}%" for i in identifiers] or None
    # Before the connection is taken: the model must not hold one while it runs.
    vectors = embed([query])
    vector = to_vector(vectors[0]) if vectors and vector_ready() else None

    with tenant(company_id) as conn, conn.cursor() as cur:
        params = {"doc_types": doc_types, "project_id": project_id, "limit": limit}
        cur.execute(
            SQL,
            {
                **params,
                "query": query,
                "patterns": patterns,
                "boost": IDENTIFIER_BOOST,
                "penalty": SUPERSEDED_PENALTY,
            },
        )
        rows = cur.fetchall()
        if vector is not None:
            rows = fuse(rows, _search_by_meaning(cur, vector, params), limit)

    return [
        Hit(
            chunk_id=r["chunk_id"],
            document_id=r["document_id"],
            document_title=r["document_title"],
            doc_type=r["doc_type"],
            revision=r["revision"],
            status=r["status"],
            page=r["page"],
            clause=r["clause"],
            content=r["content"],
            score=float(r["score"]),
        )
        for r in rows
    ]
