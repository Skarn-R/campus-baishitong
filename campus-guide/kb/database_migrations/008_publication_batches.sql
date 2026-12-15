CREATE TABLE publication_batches (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    selection_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    submitted_at TEXT
);

-- 状态及结束时间从任务计算，重试和重启恢复时无需同步两份状态。
CREATE TABLE publication_batch_items (
    batch_id TEXT NOT NULL REFERENCES publication_batches(id) ON DELETE CASCADE,
    version_id TEXT NOT NULL,
    processing_id TEXT,
    metadata_revision INTEGER,
    task_id TEXT UNIQUE REFERENCES ingestion_tasks(id),
    precheck_status TEXT NOT NULL CHECK (precheck_status IN ('eligible','review','skipped')),
    reason_code TEXT NOT NULL,
    reason TEXT NOT NULL,
    published_status TEXT CHECK (published_status IN ('active','scheduled')),
    PRIMARY KEY(batch_id, version_id)
);
CREATE INDEX batch_versions ON document_versions(file_id, status);
CREATE INDEX batch_titles ON document_versions(title, department, status);
CREATE INDEX version_tasks ON ingestion_tasks(version_id, status);
