"""校园内容接口：验证样例、权限、整栏保存及并发保护。"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from agent.api import app, issue_token, revoke_token

client = TestClient(app)
PUBLIC = "/api/campus/quick"
ADMIN = "/api/admin/campus/quick"


@pytest.fixture(autouse=True)
def isolated_store(tmp_path, monkeypatch):
    monkeypatch.setenv("CAMPUS_DB_PATH", str(tmp_path / "campus.sqlite3"))
    monkeypatch.setenv("ADMIN_PASSWORD", "test-only")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", "")


@pytest.fixture
def headers():
    token, _ = issue_token()
    yield {"X-Admin-Token": token}
    revoke_token(token)


def test_public_samples():
    quick = client.get(PUBLIC).json()
    life = client.get("/api/campus/life").json()
    assert [c["name"] for c in quick["categories"]] == ["常用电话", "办事窗口", "营业时间", "校历", "楼栋"]
    assert [c["name"] for c in life["categories"]] == ["拍照地点", "食堂特色", "新生采购"]
    assert all("XXXXXXX" in i["content"] for i in quick["categories"][0]["items"])
    assert {i["title"] for i in quick["categories"][2]["items"]} >= {"图书馆", "食堂"}
    for section in (quick, life):
        assert section["revision"]
        for category in section["categories"]:
            assert category["items"] and all(i["is_sample"] for i in category["items"])
    assert all(i["location"] for c in life["categories"] for i in c["items"])


def test_permissions_and_section(monkeypatch, headers):
    body = client.get(PUBLIC).json()
    assert client.get("/api/campus/other").status_code == 422
    assert client.put("/api/admin/campus/other", json=body, headers=headers).status_code == 422
    assert client.put(ADMIN, json=body).status_code == 401
    assert client.put(ADMIN, json=body, headers={"X-Admin-Token": "invalid"}).status_code == 401
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    assert client.put(ADMIN, json=body, headers=headers).status_code == 503
    assert client.get(PUBLIC).json() == body


def test_replace_and_clear(headers):
    life = client.get("/api/campus/life").json()
    body = client.get(PUBLIC).json()
    body["categories"] = body["categories"][:2][::-1]
    body["categories"][0]["items"] = []
    body["categories"][1]["items"][0].update(title="  新标题  ", is_sample=False)
    result = client.put(ADMIN, headers=headers, json=body)
    assert result.status_code == 200
    saved = result.json()
    assert saved["revision"] != body["revision"]
    body["categories"][1]["items"][0]["title"] = "新标题"
    assert saved["categories"] == body["categories"]
    assert client.get(PUBLIC).json() == saved
    assert client.put(ADMIN, headers=headers, json=body).status_code == 409
    assert client.put(ADMIN, headers=headers, json=life).status_code == 409
    saved["categories"] = []
    cleared = client.put(ADMIN, headers=headers, json=saved)
    assert cleared.status_code == 200
    assert client.get(PUBLIC).json()["categories"] == []
    assert client.get("/api/campus/life").json() == life


def test_invalid_changes_not_saved(headers):
    body = client.get(PUBLIC).json()

    def rejected(data):
        assert client.put(ADMIN, headers=headers, json=data).status_code == 422

    rejected({"categories": []})
    rejected(dict(body, categories=body["categories"] * 2))
    duplicate = deepcopy(body)
    duplicate["categories"][1]["items"].append(body["categories"][0]["items"][0])
    rejected(duplicate)
    for change in ({"id": "a/b"}, {"title": "  "}, {"is_sample": "false"}, {"extra": 1}, {"content": "字" * 5001}):
        changed = deepcopy(body)
        changed["categories"][0]["items"][0].update(change)
        rejected(changed)
    assert client.get(PUBLIC).json() == body


def test_concurrent_saves(headers):
    body = client.get("/api/campus/life").json()

    def save(name):
        change = deepcopy(body)
        change["categories"][0]["name"] = name
        return client.put("/api/admin/campus/life", headers=headers, json=change)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(save, ["甲", "乙"]))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert client.get("/api/campus/life").json() == next(r.json() for r in results if r.status_code == 200)
