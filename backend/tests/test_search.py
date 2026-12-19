"""Ingestion and retrieval, end to end against the real database.

The cases are written as the questions a site engineer actually asks, because
retrieval that scores well on paraphrases but cannot find "B-412" is useless on
a construction project.
"""

from __future__ import annotations

import pytest

from app.db.provision import create_company, create_project
from app.db.session import database_ready
from app.ingest.store import ingest_document
from app.tools.search import extract_identifiers, fuse, search_documents, to_vector

pytestmark = pytest.mark.skipif(
    not database_ready(), reason="no database reachable; see README to start one"
)

SPEC = b"""STRUCTURAL SPECIFICATION - TOWER B

5.1 Concrete grade
All structural members shall be of grade M25 unless noted otherwise on the
structural general arrangement drawings.

5.2 Cover to reinforcement
Clear cover to main reinforcement shall be 40 mm for columns and 25 mm for
slabs, measured to the outermost bar.

7.1 Curing
Exposed concrete surfaces shall be kept continuously wet for not less than
fourteen days after casting.
"""

DRAWING = b"""STRUCTURAL GA - LEVEL 7 - TOWER B
Beam B-412: 300 x 600, 4 nos 20 dia bottom, 2 nos 16 dia top.
Stirrups 8 dia two legged at 150 c/c, closing to 100 c/c over 900 mm at supports.
"""


@pytest.fixture(scope="module")
def project():
    company_id = create_company("Shreeji Developers (search)")
    project_id = create_project(company_id, "Riverside Tower B")
    ingest_document(
        company_id,
        project_id,
        data=SPEC,
        filename="structural-spec.txt",
        doc_type="spec",
        title="Structural specification",
        revision="C",
    )
    ingest_document(
        company_id,
        project_id,
        data=DRAWING,
        filename="ga-level-7.txt",
        doc_type="drawing",
        title="Structural GA - Tower B",
        revision="C",
    )
    return company_id, project_id


def test_identifiers_are_extracted_from_a_question():
    found = extract_identifiers("What is the reinforcement for beam B-412 in M25?")
    assert "B-412" in found
    assert "M25" in found
    # Ordinary words are not identifiers.
    assert "beam" not in found


def test_an_exact_member_mark_finds_its_drawing(project):
    company_id, project_id = project
    hits = search_documents(company_id, project_id, "What is the reinforcement for beam B-412?")
    assert hits, "B-412 must be findable"
    assert "B-412" in hits[0].content
    assert "20 dia" in hits[0].content


def test_a_described_question_finds_the_right_clause(project):
    company_id, project_id = project
    hits = search_documents(company_id, project_id, "how much clear cover is needed for columns")
    assert hits
    assert hits[0].clause == "5.2"
    assert "40 mm" in hits[0].content


def test_stemming_matches_a_different_word_form(project):
    """'casting' in the question, 'casting' or 'cast' in the document."""
    company_id, project_id = project
    hits = search_documents(company_id, project_id, "how long must concrete be cured after casting")
    assert hits
    assert any("fourteen days" in h.content for h in hits)


def test_a_citation_names_document_revision_page_and_clause(project):
    company_id, project_id = project
    hits = search_documents(company_id, project_id, "clear cover for columns")
    citation = hits[0].cite()
    assert "Structural specification" in citation
    assert "Rev C" in citation
    assert "cl. 5.2" in citation


def test_nothing_matching_returns_nothing(project):
    """The agent needs an empty list so it can say 'not found' (rule 2)."""
    company_id, project_id = project
    hits = search_documents(company_id, project_id, "lift machine room acoustic insulation")
    assert hits == []


def test_doc_type_filter(project):
    company_id, project_id = project
    hits = search_documents(company_id, project_id, "B-412", doc_types=["spec"])
    assert hits == []
    hits = search_documents(company_id, project_id, "B-412", doc_types=["drawing"])
    assert hits


def test_reingesting_the_same_file_does_not_duplicate_chunks(project):
    company_id, project_id = project
    again = ingest_document(
        company_id,
        project_id,
        data=SPEC,
        filename="structural-spec-copy.txt",
        doc_type="spec",
        title="Structural specification",
    )
    assert again.duplicate is True
    assert again.chunks == 0
    # Retrieval still returns one hit for the clause, not two.
    hits = search_documents(company_id, project_id, "clear cover for columns")
    assert len([h for h in hits if h.clause == "5.2"]) == 1


def test_another_company_cannot_search_this_project(project):
    """Rule 4 holds through retrieval, not just through direct table reads."""
    _company_id, project_id = project
    outsider = create_company("Rival Infra (search)")
    hits = search_documents(outsider, project_id, "clear cover for columns")
    assert hits == []


# ----------------------------------------------------------- by meaning
#
# The local test server has no pgvector, so the vector query itself is checked
# against Supabase by hand. What decides the answer -- the merging -- is pure.


def _row(chunk: str, *, identifier: bool = False, status: str | None = None) -> dict:
    return {"chunk_id": chunk, "names_identifier": identifier, "status": status, "score": 9.9}


def _order(rows: list[dict]) -> list[str]:
    return [r["chunk_id"] for r in rows]


def test_a_chunk_found_both_ways_beats_one_found_one_way():
    words = [_row("a"), _row("both")]
    meaning = [_row("c"), _row("both")]
    merged = fuse(words, meaning, limit=10)
    # both: 1/62 + 1/62 = 0.032258; a and c: 1/61 = 0.016393
    assert _order(merged)[0] == "both"
    assert merged[0]["score"] == pytest.approx(0.032258, abs=1e-6)
    assert merged[1]["score"] == pytest.approx(0.016393, abs=1e-6)


def test_an_exact_mark_still_comes_first_after_merging():
    words = [_row("other"), _row("B-412", identifier=True)]
    meaning = [_row("other")]
    assert _order(fuse(words, meaning, limit=10)) == ["B-412", "other"]


def test_a_superseded_sheet_still_comes_last_after_merging():
    old = _row("rev B", status="superseded")
    merged = fuse([old], [old, _row("rev C", status="current")], limit=10)
    assert _order(merged) == ["rev C", "rev B"]


def test_meaning_alone_can_find_a_clause_and_the_limit_holds():
    assert _order(fuse([], [_row("a"), _row("b"), _row("c")], limit=2)) == ["a", "b"]


def test_a_broken_model_leaves_word_search_working(project, monkeypatch):
    from app import embeddings

    def broken(texts):
        raise RuntimeError("no such file")

    monkeypatch.setattr(embeddings, "available", lambda: True)
    monkeypatch.setattr(embeddings, "encode", broken)
    company_id, project_id = project
    hits = search_documents(company_id, project_id, "how much clear cover is needed for columns")
    assert hits[0].clause == "5.2"


def test_vectors_are_written_the_way_pgvector_reads_them():
    assert to_vector([0.5, -0.25]) == "[0.500000,-0.250000]"
