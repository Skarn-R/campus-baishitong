from retrieval.document_view import clean, read_document


def documents():
    blocks = ["旧章节\nPart 02\n共 3 个站点", "一、甲站\n开放时间：7:00-9:00", "二、乙站\n开放时间：8:00-9:00",
              "三、丙站\n开放时间：8:00-10:00\nPart 03\n校车", "一、出行"]
    return [dict(chunk_id=str(i), doc_id="d", doc_title="指南", section_path="第⼀篇 > 章节",
                 text=body, page=None, source_url=None) for i, body in enumerate(blocks)]


def test_boundaries_and_privacy():
    rows = documents()
    view = read_document(rows)
    assert view[1].total == 3
    assert [p.item for p in view if p.chapter == view[1].chapter and p.item] == ["甲站", "乙站", "丙站"]
    assert view[4].hit["chunk_id"] == view[5].hit["chunk_id"] == "3"
    assert "Part 03" in rows[3]["text"] and "Part 03" not in view[4].hit["text"]
    assert clean("path: data/attachments/x\n第⼀篇\n附件 C:\\tmp\\a\n[申请表](../../a)") == "第一篇\n申请表"


def test_expand_single_anchor():
    from retrieval.expansion import Reader

    reader = Reader(documents())
    passages = reader.expand("d", {"3"}, ["站点开放时间"], "siblings")
    assert [p.item for p in passages if p.item] == ["甲站", "乙站", "丙站"]
    assert passages[0].total == 3
    assert all("校车" not in p.hit["text"] for p in passages)
