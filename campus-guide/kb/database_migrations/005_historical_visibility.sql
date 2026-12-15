ALTER TABLE processing_revisions ADD COLUMN published_at TEXT;

UPDATE processing_revisions SET published_at = created_at WHERE id LIKE 'legacy_%';
