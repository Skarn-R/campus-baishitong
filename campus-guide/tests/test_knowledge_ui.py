"""验证真实 Streamlit 表单的日期默认值和过期发布拦截。"""
from streamlit.testing.v1 import AppTest


def test_upload_and_metadata_preview():
    page = AppTest.from_string("""
from datetime import date
from kb.metadata.extractor import extract
from kb.structure import Block
from web.knowledge import upload, _edit, _metadata, _publication

def api(*args, **kwargs):
    raise AssertionError("未提交时无需调用接口")

upload(api)
result = extract([Block("paragraph", "publish_date: 2020-12-01\\n失效日期：2020-01-01")], "资料.txt", date(2026, 12, 15))
row = dict(id="a", department="教务处", effective_date="2019-12-31", expiration_date="2020-01-01",
           metadata_sources={"sources": {"effective_date": "adjusted"}}, title="文件", audience=[],
           metadata_revision=2, source_url=None, version_label=None)
validation = {"issues": ["文档已过期，无法发布"], "can_publish_after_confirmation": False}
_metadata({"document": row, "metadata_extraction": result.model_dump(), "metadata_validation": validation})
_edit(api, "/documents/a", row, "p")
_publication(api, "/documents/a", row, "p", validation)
""", default_timeout=10).run()
    assert not page.exception
    assert len(page.date_input) == 2
    assert all(item.value is None for item in page.date_input)
    assert page.button(key="publish_a").disabled
    assert any("已过期" in item.value for item in page.warning)
    assert page.dataframe[0].value.iloc[1]["当前来源"] == "冲突调整"
    assert "文档标题" in page.dataframe[0].value["属性"].tolist()
    assert any("原文发布日期 · 2020-12-01" in item.value for item in page.caption)


def test_batch_cross_page_and_exclusion():
    page = AppTest.from_string("""
import streamlit as st
from web.publication import selection
def send(*args, **kwargs):
    st.session_state.body = kwargs['json']
offset = st.number_input('页码', 0, 1)
key = str(offset)
selection(send, {key: {'title': key}}, {'query': '', 'offset': offset}, 2)
""").run()
    page.button[0].click().run()
    page.number_input[0].set_value(1).run()
    page.button[0].click().run()
    page.button[3].click().run()
    assert page.session_state.body["version_ids"] == ["0", "1"]
    page.button[1].click().run()
    page.multiselect[0].unselect("1").run()
    page.button[3].click().run()
    assert page.session_state.body["excluded_ids"] == ["1"]
    assert not page.exception
