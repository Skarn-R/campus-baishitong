from datetime import date

import pytest

from kb.metadata.dates import add_period, expiry_value, parse_date
from kb.metadata.departments import department_candidate, filename_candidate
from kb.metadata.extractor import extract
from kb.metadata.models import MetadataSources, date_issues
from kb.structure import Block


def test_validity_interval_and_source_roundtrip():
    today = date(2026, 12, 15)
    assert date_issues(today, None, today) == []
    assert len(date_issues(today, today, today)) == 2
    assert date_issues(today, date(2026, 12, 16), today) == []
    state = MetadataSources(sources={"department": "manual"})
    assert MetadataSources.model_validate_json(state.model_dump_json()) == state


@pytest.mark.parametrize("text", ["二〇二六年九月一日", "2026-09-01", "2026.9.1", "2026/09/01"])
def test_date_formats(text):
    assert parse_date(text) == date(2026, 9, 1)


def test_periods_and_expiration_boundaries():
    assert expiry_value("本规定自2027年1月1日起废止")[0] == date(2027, 1, 1)
    assert expiry_value("有效期至2026年12月31日")[0] == date(2027, 1, 1)
    assert expiry_value("有效期为2026年1月1日至2026年12月31日")[0] == date(2027, 1, 1)
    assert expiry_value("报名有效期至2026年12月31日") is None
    assert expiry_value("原《管理办法》自2026年9月1日起废止") is None
    assert add_period(date(2024, 2, 29), 1, "年") == date(2025, 2, 28)
    assert add_period(date(2026, 1, 31), 1, "月") == date(2026, 2, 28)
    assert add_period(date(2026, 1, 31), 30, "日") == date(2026, 3, 2)
    with pytest.raises(ValueError):
        parse_date("2026年2月29日")


def test_department_sources():
    def detect(line):
        return department_candidate(line, 5, 2, at_end=True)

    assert detect("发文机关:教务处、学生工作处、教务处").value == "教务处、学生工作处"
    assert detect("教务处、学生工作处联合印发").value == "教务处、学生工作处"
    assert detect("研究生院").confidence == "high"
    assert detect("教务处关于选课的通知").value == "教务处"
    assert detect("本办法由财务处负责解释").confidence == "low"
    assert detect("请前往学生工作处") is None
    assert detect("校园卡遗失后须尽快办理挂失并申请补办。") is None
    assert detect("学生应当及时申请补办") is None
    assert detect("材料交至研究生院") is None
    assert filename_candidate("财务处-差旅规定.pdf").confidence == "low"


def parse(text):
    return extract([Block("paragraph", text, page=1)], "规定.txt", date(2026, 12, 15))


@pytest.mark.parametrize(("text", "start", "end", "source"), [
    ("普通文件", "2026-12-15", None, "default"),
    ("本规定自 ２０２６ 年 ９ 月 １ 日起施行，原《办法》同时废止。", "2026-09-01", None, "extracted"),
    ("有效期为2026年1月1日至2026年12月31日", "2026-01-01", "2027-01-01", "extracted"),
    ("失效日期：2026-12-15", "2026-12-14", "2026-12-15", "adjusted"),
    ("生效日期：2028-01-01，失效日期：2027-01-01", "2026-12-31", "2027-01-01", "adjusted"),
    ("印发日期：2025-09-01\n自印发之日起施行，有效期三年", "2025-09-01", "2028-09-01", "derived"),
    ("本办法自2026年1月31日起实施，有效期六个月", "2026-01-31", "2026-07-31", "extracted"),
])
def test_extract_dates(text, start, end, source):
    result = parse(text)
    assert result.effective_date.value == start
    assert result.expiration_date.value == end
    assert result.effective_date.source == source
    assert result.requires_confirmation == (source == "adjusted")


def test_uncertain_metadata():
    assert parse("长期有效").expiration_date.source == "extracted"
    assert parse("有效期三年").requires_confirmation
    assert parse("生效日期：2026年2月29日").requires_confirmation
    assert parse("发布单位：教务处\n发文机关：财务处").requires_confirmation
    result = parse("本办法由财务处负责解释，自2025年9月1日起施行。")
    assert result.department.value is None
    assert result.effective_date.candidates[0].page == 1


@pytest.mark.parametrize("suffix", ["pdf", "docx", "txt", "md"])
def test_metadata_from_file(tmp_path, suffix):
    import pymupdf
    from docx import Document
    from kb.structure import parse_structure

    path = tmp_path / f"制度.{suffix}"
    labels = ["发布部门", "生效日期", "失效日期"]
    values = ["教务处、研究生院", "2026-09-01", "2028-09-01"]
    rows = [f"{label}：{value}" for label, value in zip(labels, values, strict=True)]
    if suffix == "pdf":
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            for index, line in enumerate(rows):
                page.insert_text((72, 72 + index * 24), line, fontname="china-s")
            pdf.save(path)
    elif suffix == "docx":
        document = Document()
        table = document.add_table(rows=3, cols=2)
        for index, label in enumerate(labels):
            table.cell(index, 0).text = label
            table.cell(index, 1).text = values[index]
        document.save(path)
    elif suffix == "md":
        path.write_text("|".join(labels) + "\n---|---|---\n" + "|".join(values), encoding="utf-8")
    else:
        path.write_text("\n".join(rows), encoding="utf-8")
    result = extract(parse_structure(path).blocks, path.name, date(2026, 12, 15))
    assert [result.department.value, result.effective_date.value, result.expiration_date.value] == values
    assert not result.warnings
