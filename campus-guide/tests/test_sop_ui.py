import pytest
from streamlit.testing.v1 import AppTest

from agent.session import InMemorySessionStore
from agent.sop.models import GuideStep


def test_inputs_and_expiration(guide_catalog):
    for kind, value, expected in [
        ("number", "123.5", "123.5"), ("multiple_choice", ["甲", "乙"], "甲、乙"),
        ("date", "2026-12-20", "2026-12-20"), ("single_choice", "乙", "乙"), ("text", " 一年级 ", "一年级"),
    ]:
        step = GuideStep(type=kind, label="测试", question="选择", options=["甲", "乙"] if "choice" in kind else [])
        assert step.answer(value) == expected
        with pytest.raises(ValueError):
            step.answer("")
        assert step.model_copy(update={"required": False}).answer("") == ""
    store = InMemorySessionStore()
    state = store.start(guide_catalog.get("campus_card"))
    state.updated -= 1900
    with pytest.raises(KeyError):
        with store.access(state.session_id, state.token):
            pytest.fail("过期会话不能访问")


def test_guide_input_controls():
    page = AppTest.from_string("""
from web.guide import _answer
for kind in ("text", "single_choice", "multiple_choice", "number", "date"):
    _answer(dict(type=kind, question=kind, placeholder="", options=["甲", "乙"]), kind)
""").run()
    assert not page.exception
    assert page.date_input[0].value is None and page.radio[0].value is None
    assert not page.multiselect[0].value and page.number_input[0].value is None
