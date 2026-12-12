"""Document ingestion: file bytes -> pages of text -> searchable chunks.

The pipeline is split so that every step before the database is a pure
function, testable without Postgres, a model or a network:

    parse.py   bytes            -> [Page]   (text, one entry per sheet/page)
    chunk.py   [Page]           -> [Chunk]  (clause- or sheet-sized pieces)

Nothing here calls a model. Extraction is mechanical, so that a quantity or a
clause number reaches the database exactly as the document printed it
(CLAUDE.md rule 1), and so re-ingesting a file always produces the same rows.
"""
