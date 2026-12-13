"""校园内容公开读取与管理员整栏保存。"""
from fastapi import APIRouter, Depends, HTTPException

from agent.api.models import CampusContent, CampusSection
from agent.api.security import require_admin
from kb import campus

router = APIRouter(tags=["校园内容"])


@router.get("/api/campus/{section}", summary="读取校园速查或校园生活")
def read_campus(section: CampusSection) -> CampusContent:
    return CampusContent.model_validate(campus.load_section(section))


@router.put(
    "/api/admin/campus/{section}",
    summary="完整保存校园栏目",
    dependencies=[Depends(require_admin)],
    responses={409: {"description": "版本冲突，请重新读取栏目"}},
)
def update_campus(section: CampusSection, req: CampusContent) -> CampusContent:
    revision = campus.save_section(section, req.revision, req.model_dump()["categories"])
    if revision is None:
        raise HTTPException(status_code=409, detail="栏目内容已更新，请重新加载并核对修改后再保存")
    return req.model_copy(update={"revision": revision})
