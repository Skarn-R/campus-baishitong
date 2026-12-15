"""管理员维护向导配置，所有修改使用数据库修订号。"""
from contextlib import contextmanager
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException, Query

from agent.api.common import knowledge_service
from agent.api.models import MatterRevision, MatterUpdate
from agent.api.security import require_admin
from agent.session import session_store
from agent.sop.models import Matter, MatterConfig
from agent.sop.repository import MatterRepository

router = APIRouter(prefix="/api/admin/sop/matters", tags=["办事向导管理"], dependencies=[Depends(require_admin)])


@contextmanager
def _repository() -> Iterator[MatterRepository]:
    try:
        yield MatterRepository(knowledge_service().database)
    except KeyError as exc:
        raise HTTPException(404, "事项不存在") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("")
def matters() -> dict[str, list[Matter]]:
    with _repository() as repo:
        return {"matters": repo.list(published=False)}


@router.post("", status_code=201)
def create(data: MatterConfig) -> Matter:
    with _repository() as repo:
        return repo.save(data)


@router.get("/{matter_id}")
def detail(matter_id: str) -> Matter:
    with _repository() as repo:
        return repo.get(matter_id)


@router.put("/{matter_id}")
def update(matter_id: str, data: MatterUpdate) -> Matter:
    with _repository() as repo:
        return repo.save(data.config, matter_id, data.revision)


@router.post("/{matter_id}/publish")
def publish(matter_id: str, data: MatterRevision) -> Matter:
    with _repository() as repo:
        return repo.save(repo.get(matter_id), matter_id, data.revision, "published")


@router.post("/{matter_id}/disable")
def disable(matter_id: str, data: MatterRevision) -> Matter:
    with _repository() as repo:
        current = repo.get(matter_id)
        if current.status != "published":
            raise ValueError("仅可下架已发布事项")
        return repo.save(current, matter_id, data.revision, "disabled")


@router.delete("/{matter_id}")
def delete(matter_id: str, confirm: str, revision: int = Query(ge=1)) -> dict[str, bool]:
    if confirm != matter_id:
        raise HTTPException(422, "请确认要永久删除的事项")
    # 与开始办理共用临界区，防止刚删完又用旧配置启动会话。
    with session_store.lock, _repository() as repo:
        repo.delete(matter_id, revision)
        session_store.remove_matter(matter_id)
    return {"ok": True}
