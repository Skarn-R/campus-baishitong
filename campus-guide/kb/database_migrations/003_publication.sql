CREATE TABLE audit_logs (
    id INTEGER PRIMARY KEY,
    version_id TEXT NOT NULL REFERENCES document_versions(id),
    action TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE knowledge_events (
    id TEXT PRIMARY KEY,
    version_id TEXT NOT NULL REFERENCES document_versions(id),
    kind TEXT NOT NULL,
    delivered INTEGER NOT NULL DEFAULT 0
);

ALTER TABLE document_versions ADD COLUMN restore_from TEXT;
