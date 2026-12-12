-- Optional: semantic search.
--
-- Applied only where the pgvector extension is installed. Everything here is
-- additive, so a database that has run schema.sql alone is already correct and
-- usable -- it simply retrieves by full text instead of by meaning.
--
-- The migration runner (app/db/migrate.py) skips this file, with a log line,
-- when `vector` is not in pg_available_extensions.
CREATE EXTENSION IF NOT EXISTS vector;

-- 1024 dimensions: the dense output size of bge-m3.
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS embedding vector(1024);

-- HNSW over cosine distance. Built on an empty or partly filled column
-- without trouble; rows embedded later are indexed as they are written.
CREATE INDEX IF NOT EXISTS chunks_embedding_idx
    ON chunks USING hnsw (embedding vector_cosine_ops);
