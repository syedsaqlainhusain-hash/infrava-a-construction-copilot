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

Semantic (vector) search is the third leg and slots in here when pgvector is
available; see schema_vector.sql. Nothing else needs to change.

This module runs no model. It returns chunks with the document, revision, page
and clause attached, which is what lets an answer be cited (rule 2) and what
the citation check is verified against.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

from app.db.session import tenant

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
            parts.append(f"cl. {self.clause}")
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

    with tenant(company_id) as conn, conn.cursor() as cur:
        cur.execute(
            SQL,
            {
                "query": query,
                "patterns": patterns,
                "doc_types": doc_types,
                "project_id": project_id,
                "boost": IDENTIFIER_BOOST,
                "penalty": SUPERSEDED_PENALTY,
                "limit": limit,
            },
        )
        rows = cur.fetchall()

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
