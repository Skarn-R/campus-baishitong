from pathlib import Path
from time import monotonic, sleep

from fastapi.testclient import TestClient

from agent.api import app
from kb import notices


def test_knowledge_http_lifecycle(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ADMIN_PASSWORD", "knowledge-test")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", "")
    monkeypatch.setenv("KB_VECTOR_DIR", str(tmp_path / "chroma"))
    monkeypatch.setattr(notices, "NOTICES_PATH", tmp_path / "notices.json")
    prefix = "/api/admin/kb"
    text = "深蓝专用证件遗失时，应在图书馆服务台领取补办申请表。"
    with TestClient(app) as client:
        login = client.post("/api/admin/login", json={"password": "knowledge-test"})
        assert login.status_code == 200
        headers = {"X-Admin-Token": login.json()["token"]}
        assert client.get(prefix + "/documents").status_code == 401

        def wait(task_id: str) -> None:
            deadline = monotonic() + 8
            while monotonic() < deadline:
                response = client.get(f"{prefix}/tasks/{task_id}", headers=headers).json()
                if response["status"] in {"failed", "completed"}:
                    assert response["status"] == "completed", response
                    return
                sleep(.05)
            raise AssertionError("任务未完成")

        uploaded = client.post(prefix + "/documents", headers=headers,
                               files={"file": ("证件.txt", text.encode())},
                               data={"dept": "图书馆", "effective_date": "2020-01-01"})
        assert uploaded.status_code == 202
        receipt = uploaded.json()
        wait(receipt["task_id"])
        doc_id = receipt["version_id"]
        path = f"{prefix}/documents/{doc_id}"
        row = client.get(path, headers=headers).json()["document"]
        assert row["status"] == "review"
        assert client.get(path + "/file", headers=headers).content == text.encode()
        assert doc_id not in {entry["doc_id"] for entry in client.get("/api/docs").json()["docs"]}
        published = client.post(path + "/publish", headers=headers, json={
            "processing_id": row["processing_id"], "revision": row["metadata_revision"],
        })
        wait(published.json()["task_id"])
        hits = client.post("/api/search", json={"query": "深蓝专用证件补办"}).json()["chunks"]
        chunk_id = next(hit["chunk_id"] for hit in hits if hit["doc_id"] == doc_id)
        cite_url = f"/api/citations/{chunk_id}"
        assert client.get(cite_url).json()["snippet"] == text
        answer = client.post("/api/ask", json={"query": "深蓝专用证件补办"})
        assert answer.status_code == 200
        assert answer.json()["answer"]
        rechunk = client.post(path + "/rechunk", headers=headers, json={"processing_id": row["processing_id"]})
        assert rechunk.status_code == 202
        wait(rechunk.json()["task_id"])
        # 模拟迁移来的现行文档，历史数据可能没有正式生效日期。
        from agent.api.common import knowledge_service

        with knowledge_service().database.connection(write=True) as db:
            db.execute("UPDATE document_versions SET effective_date = NULL WHERE id = ?", (doc_id,))
        state = client.get(path, headers=headers).json()
        assert state["document"]["processing_id"] == row["processing_id"]
        selected = next(item["id"] for item in state["processing"] if item["id"] != row["processing_id"])
        published = client.post(path + "/publish", headers=headers, json={
            "processing_id": selected, "revision": state["document"]["metadata_revision"],
        })
        wait(published.json()["task_id"])
        assert client.get(cite_url).json()["source_status"] == "历史依据"
        assert client.delete(path, headers=headers).status_code == 200
        assert doc_id not in {hit["doc_id"] for hit in client.post(
            "/api/search", json={"query": "深蓝专用证件补办"}).json()["chunks"]}
        assert client.delete(f"{prefix}/trash/{doc_id}/purge", headers=headers,
                             params={"confirm": "wrong"}).status_code == 422
        purge = client.delete(f"{prefix}/trash/{doc_id}/purge", headers=headers, params={"confirm": doc_id})
        wait(purge.json()["task_id"])
        assert client.get(path + "/file", headers=headers).status_code == 404
        assert client.get(cite_url).json() == {"chunk_id": chunk_id, "doc_id": doc_id, "source_status": "已彻底删除"}


def test_optional_upload_and_expiry_guards(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ADMIN_PASSWORD", "knowledge-test")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", "")
    monkeypatch.setattr(notices, "NOTICES_PATH", tmp_path / "notices.json")
    base = "/api/admin/kb"
    with TestClient(app) as client:
        token = client.post("/api/admin/login", json={"password": "knowledge-test"}).json()["token"]
        client.headers.update({"X-Admin-Token": token})

        def upload(body):
            response = client.post(base + "/documents", files={"file": ("资料.txt", body.encode())})
            assert response.status_code == 202
            task = response.json()
            deadline = monotonic() + 8
            while monotonic() < deadline:
                state = client.get(f"{base}/tasks/{task['task_id']}").json()
                if state["status"] == "completed":
                    break
                assert state["status"] != "failed", state
                sleep(.05)
            else:
                raise AssertionError("解析超时")
            return f"{base}/documents/{task['version_id']}"

        path = upload("发文机关：教务处\n失效日期：2020-01-01\n旧资料不可检索。")
        info = client.get(path).json()
        row = info["document"]
        assert row["department"] == "教务处" and row["effective_date"] == "2019-12-31"
        assert info["metadata_validation"]["is_expired"]
        assert info["metadata_extraction"]["effective_date"]["source"] == "adjusted"
        assert client.post(path + "/publish", json={
            "revision": row["metadata_revision"], "processing_id": row["processing_id"], "confirm_metadata": True,
        }).status_code == 409
        assert client.get(base + "/indexes/status").json()["generations"] == []
        other = upload("生效日期：2099-01-01\n失效日期：2098-01-01\n测试规则")
        state = client.get(other).json()
        version = state["document"]
        assert state["metadata_validation"]["requires_confirmation"]
        assert client.get(other, params={"processing": row["processing_id"]}).status_code == 404
        payload = {"revision": version["metadata_revision"], "processing_id": version["processing_id"]}
        assert client.post(other + "/publish", json={**payload, "confirm_metadata": True}).status_code == 409
        edit = {"department": "研究生院", "revision": payload["revision"]}
        assert client.patch(other, json=edit).status_code == 200
        assert client.patch(other, json=edit).status_code == 409
        payload["revision"] += 1
        assert client.post(other + "/publish", json=payload).status_code == 409
        assert client.patch(other, json={
            "revision": payload["revision"], "confirm_processing": payload["processing_id"],
        }).status_code == 200
        assert client.get(other).json()["metadata_validation"]["can_publish"]
        assert client.get(base + "/documents").json()["total"] == 2
        defaulted = upload("发文机关：校办\n访客出入凭临时通行证。")
        current = client.get(defaulted).json()["document"]
        assert current["metadata_sources"]["sources"]["effective_date"] == "default"
        receipt = client.post(defaulted + "/publish", json={
            "processing_id": current["processing_id"], "revision": current["metadata_revision"],
        })
        assert receipt.status_code == 202
        deadline = monotonic() + 8
        while monotonic() < deadline:
            job = client.get(f"{base}/tasks/{receipt.json()['task_id']}").json()
            if job["status"] in {"completed", "failed"}:
                break
            sleep(.05)
        assert job["status"] == "completed"
        assert client.get("/api/docs").json()["docs"][0].get("effective_date") is None
        results = client.post("/api/search", json={"query": "访客出入"}).json()["chunks"]
        assert results and results[0].get("effective_date") is None
