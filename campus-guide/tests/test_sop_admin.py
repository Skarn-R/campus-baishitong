from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from agent.api import app
from agent.api.security import require_admin


def test_empty_catalog_crud_and_session_snapshot(monkeypatch):
    base = "/api/admin/sop/matters"
    with TestClient(app) as client:
        assert client.get("/api/matters").json()["matters"] == []
        assert client.get(base).status_code == 401
        monkeypatch.setitem(app.dependency_overrides, require_admin, lambda: None)
        config = {"name": "借阅证办理", "description": "了解办证流程", "aliases": ["借阅证"],
                  "question_goal": "说明办理地点", "steps": [{"label": "类别", "question": "办理类别",
                  "type": "single_choice", "options": ["初领", "补领"]}]}
        assert client.post(base, json={**config, "question_goal": "填写身份证号"}).status_code == 422
        item = client.post(base, json=config).json()
        assert client.post(base, json=config).status_code == 409
        path = base + "/" + item["id"]
        assert not client.get("/api/matters").json()["matters"]
        assert client.post(path + "/publish", json={"revision": 1}).status_code == 200
        assert client.get("/api/matters").json()["matters"][0]["step_count"] == 1
        start = {"matter_id": item["id"]}
        state = client.post("/api/sop/start", json=start).json()
        config["name"] = "线上借阅"
        assert client.put(path, json={"config": config, "revision": 1}).status_code == 409
        assert client.put(path, json={"config": config, "revision": 2}).status_code == 200
        assert client.post(path + "/disable", json={"revision": 3}).status_code == 200
        assert client.post("/api/sop/start", json=start).status_code == 404
        sid = state["session_id"]
        args = {"headers": {"X-Guide-Token": state["session_token"]}, "json": {"session_id": sid,
                "value": "初领", "step_id": state["current_slot"], "revision": 0}}
        assert client.post(f"/api/sop/{sid}/step", **args).json()["matter_name"] == "借阅证办理"
        assert client.delete(path, params={"confirm": "wrong", "revision": 4}).status_code == 422
        assert client.delete(path, params={"confirm": item["id"], "revision": 4}).status_code == 200
        assert client.get(path).status_code == 404
        assert client.post(f"/api/sop/{sid}/step", **args).status_code == 404


def test_guide_editor_preserves_step_order():
    page = AppTest.from_string("""
import streamlit as st
from web.guide_admin import render_admin_guides
def api(method, path, **kwargs):
    if method == 'POST':
        st.session_state.saved = kwargs['json']
        return 201, {'status': 'draft'}
    return 200, {'matters': []}
render_admin_guides(api)
""").run()
    def click(label):
        next(b for b in page.button if b.label == label).click().run()
        assert not page.exception
    click("新增事项")
    click("新增步骤")
    next(t for t in page.text_input if t.label == "信息名称").set_value("身份").run()
    click("新增步骤")
    [t for t in page.text_input if t.label == "信息名称"][1].set_value("类型").run()
    next(b for b in page.button if b.label == "上移" and not b.disabled).click().run()
    click("保存草稿")
    assert [s["label"] for s in page.session_state.saved["steps"]] == ["类型", "身份"]
