"""网页采集文本与 Markdown 文头的元数据回归。"""
from datetime import date
from io import BytesIO

import pytest

from kb.metadata.extractor import extract
from kb.structure import Block, parse_structure

UPLOADED = date(2026, 12, 15)
CHINESE = r"""&#x20;标题：关于对我校2026年研究生学业奖学金拟获奖名单进行公示的通知\
&#x20;日期：2026-11-12\
&#x20;链接：https\://www\.guet.edu.cn/gra/2026/1112/c6073a162399/page.htm\
&#x20;附件：1 个"""
ENGLISH = """---
title: 年度通知
topics:
- 教学教务
- 学生管理
department: 教务处
column: 通知公告
source_id: guet_jwc
publish_date: '2026-12-07'
updated_at: 2026-12-13
---

# 年度通知

报名截止日期：2026-12-20"""


@pytest.mark.parametrize(("suffix", "body", "dept", "published"), [
    ("txt", CHINESE, "研究生院", "2026-11-12"),
    ("md", ENGLISH, "教务处", "2026-12-07"),
])
def test_exported_notice(tmp_path, suffix, body, dept, published):
    path = tmp_path / f"资料.{suffix}"
    path.write_text(body, encoding="utf-8")
    blocks = parse_structure(path).blocks
    result = extract(blocks, path.name, UPLOADED)
    assert result.title.value == ("年度通知" if suffix == "md" else "关于对我校2026年研究生学业奖学金拟获奖名单进行公示的通知")
    assert result.department.value == dept
    assert result.publish_date.value == result.effective_date.value == published
    assert result.effective_date.source == "publication"
    assert result.expiration_date.value is None
    assert result.publish_date.candidates[0].block_index is not None


def parse(text):
    return extract([Block("paragraph", text)], "制度.txt", UPLOADED)


@pytest.mark.parametrize("key", ["标题", "文件名称", "文章标题", "headline", "document_title", "Article-Title"])
def test_title_aliases_preserve_punctuation(key):
    title = "“国庆节”假期安排：2026 年版（试行）"
    assert parse(f"{key}: '{title}'").title.value == title
    assert parse(f"{key}：{title}").title.value == title


def test_title_fallback_and_conflict():
    assert parse("标题：原题\n文章标题：其他标题").requires_confirmation
    assert parse("标题：" + "长" * 301).requires_confirmation
    blocks = [Block("heading", "第八篇"), Block("paragraph", "吃住行全攻略！新生指南"),
              Block("heading", "一、宿舍长啥样？")]
    assert extract(blocks, "公众号文章.txt", UPLOADED).title.value == "吃住行全攻略！新生指南"
    assert extract(blocks[2:], "文件.txt", UPLOADED).title.source == "filename"
    title = extract([Block("heading", "学分管理", level=1)], "文件.md", UPLOADED).title
    assert title.value == "学分管理" and title.candidates[0].block_index == 0


@pytest.mark.parametrize("field", ["发布机构", "发文单位", "发布部门", "Dept", "issuing-agency", "publisher"])
@pytest.mark.parametrize("key", ["发布日期", "发布时间", "publishedAt", "publication_date", "Publish Date"])
def test_header_aliases(field, key):
    result = parse(f'{field}: "教务处、财务处"\n{key}：2026-12-07 09:30:00')
    assert result.department.value == "教务处、财务处"
    assert result.publish_date.value == "2026-12-07"


def test_explicit_dates_win_and_publication_is_not_a_duration_anchor():
    result = parse("publish_date: 2025-01-01\neffectiveDate: 2026/01/01\nexpires_at: 2028-01-01")
    assert result.publish_date.value == "2025-01-01"
    assert result.effective_date.value == "2026-01-01"
    assert result.expiration_date.value == "2028-01-01"
    relative = parse("publish_date: 2025-01-01\n自发布之日起施行，有效期两年。")
    assert relative.effective_date.source == "derived"
    assert relative.expiration_date.value == "2027-01-01"
    unanchored = parse("publish_date: 2025-01-01\n有效期两年。")
    assert unanchored.expiration_date.value is None
    assert unanchored.requires_confirmation


def test_ambiguous_and_unrelated_fields():
    result = parse("作者：李老师\n日期：2025-10-05\nupdated_at: 2025-10-06\ncolumn: 通知公告")
    assert result.department.value is result.publish_date.value is None
    assert result.effective_date.source == "default"
    for url in ("https://www.guet.edu.cn.fake.org/gra/", "https://guet.edu.cn@fake.org/gra/", "http://["):
        assert parse(f"链接：{url}").department.value is None
    assert parse("source_id: guet_jwc").department.value == "教务处"
    assert parse("来源：研究生院-学生管理通知｜桂电南宁研究院官网").department.value == "研究生院"
    conflict = parse("department: 财务处\nsource_id: guet_jwc\npublish_date: 2026-02-30")
    assert conflict.department.value == "财务处" and conflict.requires_confirmation
    assert conflict.publish_date.value is None
    assert parse("publish_date: 2026-01-01\n发布日期：2026-01-02").requires_confirmation


def test_header_and_body_disagree():
    result = parse("department: 教务处\npublish_date: 2026-09-01\n\n财务处")
    assert result.department.value == "教务处"
    assert result.requires_confirmation
    assert {item.value for item in result.department.candidates} == {"教务处", "财务处"}
    assert parse("发布部门：教务处，生效日期：2025年1月1日").effective_date.value == "2025-01-01"
    assert parse("标题：通知\n日期：2026-11-12\n公示期：2026年11月12日至2026年11月18日。").expiration_date.value is None


@pytest.mark.parametrize("confirmed", [True, False])
def test_reparse_previous_rules(tmp_path, confirmed):
    from agent.knowledge.ingestion import DraftIngestion, DraftMetadata
    from agent.knowledge.workers import TaskWorker
    from kb.database import KnowledgeDatabase
    from kb.metadata.storage import load_extraction
    from kb.repositories import public_chunks
    from kb.tasks import enqueue
    from kb.versions import edit_metadata, publish, version

    database = KnowledgeDatabase(tmp_path / "kb.sqlite3")
    database.initialize()
    ingestion = DraftIngestion(database, tmp_path / "originals")
    worker = TaskWorker(ingestion.queue, {"parse": ingestion.process})
    body = ENGLISH.replace("# 年度通知", "一、事项")
    doc_id = ingestion.submit("通知.md", BytesIO(body.encode()), DraftMetadata()).version_id
    assert worker.run_one()
    with database.connection(write=True) as db:
        first = version(db, doc_id)["processing_id"]
        # 旧规则没有 publish_date，原有草稿的部门为空，生效日取上传日。
        old = parse("旧版通知")
        db.execute("UPDATE metadata_extractions SET rule_version=1, result=? WHERE processing_id=?",
                   (old.model_dump_json(exclude={"title", "publish_date", "warnings"}), first))
        db.execute("""UPDATE document_versions SET title='一、事项', department=NULL, effective_date='2026-12-15',
                      metadata_sources=json_object('sources', json_object('department','missing',
                      'effective_date','default'), 'processing_id', ?) WHERE id=?""", (first, doc_id))
        assert load_extraction(db, first).publish_date.value is None
        if confirmed:
            edit_metadata(db, version(db, doc_id), {"department": "已核对部门", "title": "人工标题"}, first)
        enqueue(db, "parse", doc_id, {})
    assert worker.run_one()
    with database.connection(write=True) as db:
        current = version(db, doc_id)
        selected = current["processing_id"]
        assert selected != first
        assert load_extraction(db, selected).publish_date.value == "2026-12-07"
        assert current["status"] == "review"
        if confirmed:
            assert current["title"] == "人工标题"
            assert current["department"] == "已核对部门" and current["effective_date"] == "2026-12-15"
        else:
            assert current["title"] == "年度通知"
            assert current["department"] == "教务处" and current["effective_date"] == "2026-12-07"
            publish(db, doc_id, selected, current["metadata_revision"], None, UPLOADED)
            assert public_chunks(db)[0]["effective_date"] is None
