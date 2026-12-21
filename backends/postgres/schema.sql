-- Shared Postgres backend (backend type #1) — Phase 1.
-- The contended database all MCP instances share. Bounded connection-pool size in the
-- server (see reference_server.py) is what creates real queueing under multi-agent load,
-- and the resource the contention-migration study (CN3) measures as instances scale.

CREATE TABLE IF NOT EXISTS docs (
    id      SERIAL PRIMARY KEY,
    topic   TEXT NOT NULL,
    body    TEXT NOT NULL,
    score   DOUBLE PRECISION NOT NULL
);

-- Seed ~50k rows so db_query_complex does real aggregation work (not a trivial SELECT 1).
INSERT INTO docs (topic, body, score)
SELECT
    'topic_' || (g % 200),
    md5(g::text) || md5((g * 7)::text),
    random()
FROM generate_series(1, 50000) AS g
ON CONFLICT DO NOTHING;

CREATE INDEX IF NOT EXISTS idx_docs_topic ON docs (topic);

-- Effectful writes (write_record) land here.
CREATE TABLE IF NOT EXISTS events (
    id         SERIAL PRIMARY KEY,
    agent_id   TEXT NOT NULL,
    payload    TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
