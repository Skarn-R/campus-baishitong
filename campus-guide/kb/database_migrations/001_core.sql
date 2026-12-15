CREATE TABLE document_files (
    id TEXT PRIMARY KEY,
    suffix TEXT NOT NULL,
    storage_name TEXT NOT NULL UNIQUE,
    size_bytes INTEGER NOT NULL CHECK (size_bytes > 0)
);

CREATE TABLE documents (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);

CREATE TABLE document_versions (
    id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id),
    file_id TEXT REFERENCES document_files(id),
    original_name TEXT,
    legacy_name TEXT,
    title TEXT,
    department TEXT,
    audience TEXT NOT NULL DEFAULT '[]',
    effective_date TEXT,
    expiration_date TEXT,
    source_url TEXT,
    version_label TEXT,
    status TEXT NOT NULL CHECK (status IN (
        'draft', 'review', 'scheduled', 'active', 'superseded',
        'disabled', 'expired', 'trash', 'purging', 'purged'
    )),
    supersedes_id TEXT REFERENCES document_versions(id) DEFERRABLE INITIALLY DEFERRED,
    superseded_by TEXT REFERENCES document_versions(id) DEFERRABLE INITIALLY DEFERRED,
    processing_id TEXT REFERENCES processing_revisions(id) DEFERRABLE INITIALLY DEFERRED,
    created_at TEXT NOT NULL,
    uploaded_at TEXT,
    published_at TEXT,
    deleted_at TEXT,
    metadata_revision INTEGER NOT NULL DEFAULT 1
);

CREATE UNIQUE INDEX single_active_version ON document_versions(document_id) WHERE status = 'active';
CREATE UNIQUE INDEX single_scheduled_version ON document_versions(document_id) WHERE status = 'scheduled';
CREATE INDEX versions_by_file ON document_versions(file_id);

CREATE TABLE processing_revisions (
    id TEXT PRIMARY KEY,
    version_id TEXT NOT NULL REFERENCES document_versions(id),
    created_at TEXT NOT NULL,
    pages INTEGER,
    chars INTEGER,
    legacy_text TEXT,
    warnings TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE chunks (
    id TEXT PRIMARY KEY,
    processing_id TEXT NOT NULL REFERENCES processing_revisions(id) ON DELETE CASCADE,
    sequence INTEGER NOT NULL,
    section_path TEXT NOT NULL,
    page_start INTEGER,
    page_end INTEGER,
    article_number TEXT,
    text TEXT NOT NULL,
    source_spans TEXT NOT NULL DEFAULT '[]',
    UNIQUE (processing_id, sequence)
);

CREATE TABLE document_blocks (
    processing_id TEXT NOT NULL REFERENCES processing_revisions(id) ON DELETE CASCADE,
    sequence INTEGER NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (processing_id, sequence)
);

CREATE TABLE knowledge_settings (
    name TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
