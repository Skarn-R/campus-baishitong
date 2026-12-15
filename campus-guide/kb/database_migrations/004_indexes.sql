CREATE TABLE index_generations (
    name TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    dimensions INTEGER,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('building', 'ready', 'retired', 'failed'))
);

CREATE TABLE citation_tombstones (
    chunk_id TEXT PRIMARY KEY,
    version_id TEXT NOT NULL REFERENCES document_versions(id)
);
