ALTER TABLE document_versions ADD COLUMN metadata_sources TEXT NOT NULL DEFAULT '{}';

CREATE TABLE metadata_extractions (
    processing_id TEXT PRIMARY KEY REFERENCES processing_revisions(id) ON DELETE CASCADE,
    rule_version INTEGER NOT NULL,
    result TEXT NOT NULL,
    warnings TEXT NOT NULL,
    created_at TEXT NOT NULL
);
