-- 将已迁移的历史预览统一保存为普通结构块，保留原知识块与引用标识。
INSERT INTO document_blocks (processing_id, sequence, data)
SELECT p.id, 0, json_object('kind', 'paragraph', 'text', p.legacy_text, 'page', NULL, 'level', 0)
FROM processing_revisions p
WHERE p.legacy_text IS NOT NULL AND trim(p.legacy_text) != ''
  AND NOT EXISTS (SELECT 1 FROM document_blocks b WHERE b.processing_id = p.id);

ALTER TABLE processing_revisions DROP COLUMN legacy_text;
ALTER TABLE document_versions DROP COLUMN legacy_name;
DELETE FROM knowledge_settings WHERE name = 'legacy_import';
