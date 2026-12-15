"""事项配置读写。所有管理操作在单个事务内比对修订号。"""
import json
import sqlite3
from uuid import uuid4

from agent.sop.models import Matter, MatterConfig
from kb.database import KnowledgeDatabase
from kb.tasks import utc_now


def _decode(row: sqlite3.Row) -> Matter:
    fields = dict(row)
    for name in ("steps", "aliases", "search_keywords"):
        fields[name] = json.loads(fields[name])
    return Matter.model_validate(fields)


def _read(db: sqlite3.Connection, key: str) -> Matter:
    row = db.execute("SELECT * FROM guide_matters WHERE id=?", (key,)).fetchone()
    if not row:
        raise KeyError(key)
    return _decode(row)


class MatterRepository:
    def __init__(self, database: KnowledgeDatabase):
        self.database = database

    def list(self, *, published: bool = True) -> list[Matter]:
        where = "WHERE status='published'" if published else ""
        with self.database.connection() as db:
            return [_decode(row) for row in db.execute(
                f"SELECT * FROM guide_matters {where} ORDER BY sort_order, created_at, id")]

    def get(self, key: str) -> Matter:
        with self.database.connection() as db:
            return _read(db, key)

    def save(self, config: MatterConfig, key: str | None = None, revision: int | None = None,
             status: str | None = None) -> Matter:
        with self.database.connection(write=True) as db:
            old = _read(db, key) if key else None
            if old and old.revision != revision:
                raise ValueError("事项已更新，请重新加载")
            state = status or (old.status if old else "draft")
            now = utc_now()
            if state == "published":
                config.require_publishable()
                names = {v.casefold() for v in [config.name, *config.aliases]}
                for row in db.execute("SELECT name,aliases FROM guide_matters WHERE status='published' AND id IS NOT ?",
                                      (key,)):
                    if any(v.casefold() in names for v in [row["name"], *json.loads(row["aliases"])]):
                        raise ValueError("名称或别名与已发布事项重复")
            if db.execute("SELECT 1 FROM guide_matters WHERE name=? AND id IS NOT ?", (config.name, key)).fetchone():
                raise ValueError("事项名称重复")
            data = config.model_dump(include=set(MatterConfig.model_fields))
            for field in ("steps", "aliases", "search_keywords"):
                data[field] = json.dumps(data[field], ensure_ascii=False)
            data.update(id=key or uuid4().hex, status=state, revision=old.revision + 1 if old else 1,
                        created_at=old.created_at if old else now, updated_at=now,
                        published_at=now if state == "published" else (old.published_at if old else None))
            db.execute("""INSERT INTO guide_matters
                         (id,name,description,aliases,steps,question_goal,search_keywords,sort_order,status,
                          revision,created_at,updated_at,published_at)
                         VALUES (:id,:name,:description,:aliases,:steps,:question_goal,:search_keywords,:sort_order,
                                 :status,:revision,:created_at,:updated_at,:published_at)
                         ON CONFLICT(id) DO UPDATE SET name=:name, description=:description, aliases=:aliases,
                         steps=:steps, question_goal=:question_goal, search_keywords=:search_keywords,
                         sort_order=:sort_order, status=:status, revision=:revision, updated_at=:updated_at,
                         published_at=:published_at""", data)
            return _read(db, data["id"])

    def delete(self, key: str, revision: int) -> None:
        with self.database.connection(write=True) as db:
            if _read(db, key).revision != revision:
                raise ValueError("事项已更新，请重新加载")
            db.execute("DELETE FROM guide_matters WHERE id=?", (key,))
