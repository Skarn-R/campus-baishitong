from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO

from fastapi.testclient import TestClient

from agent.api import app, common
from agent.api.security import require_admin
from agent.knowledge.ingestion import DraftMetadata
from agent.knowledge.service import KnowledgeService
from kb import versions


def test_batch_selection_and_recovery(monkeypatch):
    service = KnowledgeService.from_config()
    monkeypatch.setattr(common, "_KNOWLEDGE", service)
    client = TestClient(app)
    path = "/api/admin/kb/publication-batches"
    assert client.get(path).status_code == 401
    monkeypatch.setitem(app.dependency_overrides, require_admin, lambda: None)

    def draft(title, offset=0, department="教务处"):
        receipt = service.submit(title + ".txt", BytesIO((title + "的业务流程与申请材料。").encode()),
                                 DraftMetadata(department, versions.business_date() + timedelta(days=offset)))
        assert service.worker.run_one(receipt.task_id)
        return receipt.version_id

    try:
        first, later, changed = draft("证件"), draft("出行", 2), draft("活动")
        excluded = draft("不选")
        draft("缺信息", department="")
        draft("同名")
        draft("同名")
        expired = draft("过期", -10)
        with service.database.connection(write=True) as db:
            db.execute("UPDATE document_versions SET expiration_date='2000-01-01' WHERE id=?", (expired,))
        selection = {"mode": "filtered", "filters": {"status": "review"},
                     "excluded_ids": [excluded], "request_id": "filter"}
        preview = client.post(path + "/preview", json=selection).json()
        assert preview["counts"] == {"eligible": 3, "skipped": 2, "review": 2}
        key = preview["id"]
        assert client.post(path + "/preview", json=selection).json()["id"] == key
        draft("后来上传")
        with service.database.connection(write=True) as db:
            db.execute("UPDATE document_versions SET metadata_revision=metadata_revision+1 WHERE id=?", (changed,))
        submit = f"{path}/{key}/submit"
        assert client.post(submit, json={"confirm": False}).status_code == 422
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs, repeated = pool.map(lambda _: client.post(submit, json={"confirm": True}).json(), range(2))
        assert jobs == repeated
        assert jobs["counts"]["queued"] == 2
        assert client.post(submit, json={"confirm": True}).json() == jobs
        assert service.queue.claim()
        service.queue.recover()
        task = service.queue.claim()
        service.queue.finish_error(task.id, "index", "测试索引失败")
        assert service.worker.run_one() and not service.worker.run_one()
        partial = client.get(f"{path}/{key}").json()
        assert partial["counts"]["failed"] == 1
        service.queue.retry(task.id)
        assert service.worker.run_one() and not service.worker.run_one()
        report = client.get(f"{path}/{key}").json()
        assert report["counts"] == {"active": 1, "scheduled": 1, "skipped": 3, "review": 2}, report
        assert client.get(path).json()["batches"][0]["status"] == "finished"
        result = client.post(path + "/preview", json={"mode": "selected", "version_ids": [first, first, later],
                                                     "request_id": "second"}).json()
        assert result["counts"] == {"skipped": 2}
    finally:
        client.close()
        service.close()
