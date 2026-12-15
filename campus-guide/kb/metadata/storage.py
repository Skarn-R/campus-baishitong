"""识别结果随处理版本保存，重新切块时复制原有依据及规则版本。"""
import json
import sqlite3

from kb.metadata.models import Extraction
from kb.tasks import utc_now

RULE_VERSION = 3


def save_extraction(db: sqlite3.Connection, processing: str, result: Extraction) -> None:
    db.execute(
        """INSERT INTO metadata_extractions (processing_id, rule_version, result, warnings, created_at)
           VALUES (?, ?, ?, ?, ?)""",
        (processing, RULE_VERSION, result.model_dump_json(exclude={"warnings"}),
         json.dumps(result.warnings, ensure_ascii=False), utc_now()),
    )


def copy_extraction(db: sqlite3.Connection, source: str, target: str) -> None:
    db.execute(
        """INSERT INTO metadata_extractions (processing_id, rule_version, result, warnings, created_at)
           SELECT ?, rule_version, result, warnings, created_at FROM metadata_extractions WHERE processing_id=?""",
        (target, source),
    )


def load_extraction(db: sqlite3.Connection, processing: str | None) -> Extraction | None:
    row = db.execute("SELECT result, warnings FROM metadata_extractions WHERE processing_id=?", (processing,)).fetchone()
    if row is None:
        return None
    return Extraction.model_validate({**json.loads(row["result"]), "warnings": json.loads(row["warnings"])})
