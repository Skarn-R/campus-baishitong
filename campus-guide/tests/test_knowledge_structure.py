from pathlib import Path

import pymupdf
from docx import Document

from kb.quality import validate_coverage
from kb.structure import Block, parse_structure
from kb.structured_chunks import split_blocks


def test_preserves_short_blocks_pages_and_hard_maximum() -> None:
    blocks = [
        Block("heading", "【办理条件】", 1, 1),
        Block("article", "第一条", 2),
        Block("paragraph", "100", 3),
        Block("paragraph", "长" * 800, 4),
    ]
    chunks = split_blocks(blocks, 450, 700, 80)
    validate_coverage(blocks, chunks, 700)
    assert chunks[0].text == "【办理条件】"
    assert (chunks[1].article, chunks[1].page_start, chunks[1].page_end) == ("第一条", 2, 3)
    assert "100" in chunks[1].text
    assert all(c.page_start == c.page_end == 4 for c in chunks[2:])


def test_docx_preserves_table_order_and_markdown_preserves_headers(tmp_path: Path) -> None:
    document = Document()
    document.add_heading("办理办法", 1)
    table = document.add_table(rows=2, cols=2)
    for index, value in enumerate(("事项", "费用", "补卡", "10 元")):
        table.cell(*divmod(index, 2)).text = value
    document.add_paragraph("第二条 以上费用适用于补办。")
    word = tmp_path / "测试.docx"
    document.save(word)
    md = tmp_path / "测试.md"
    md.write_text("# 办理办法\n\n|事项|费用|\n|---|---|\n|补卡|10 元|\n\n第二条 以上费用适用于补办。", encoding="utf-8")
    for path in (word, md):
        parsed = parse_structure(path)
        assert [b.kind for b in parsed.blocks] == ["heading", "table", "table", "article"]
        assert parsed.blocks[2].text == "事项 | 费用\n补卡 | 10 元"
        assert all(b.page is None for b in parsed.blocks)


def test_pdf_keeps_source_pages_and_reports_missing_text(tmp_path: Path) -> None:
    path = tmp_path / "sample.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "First page")
        pdf.new_page()
        pdf.new_page().insert_text((72, 72), "Third page")
        pdf.save(path)
    parsed = parse_structure(path)
    assert parsed.pages == 3
    assert [(block.page, block.text) for block in parsed.blocks] == [(1, "First page"), (3, "Third page")]
    assert len(parsed.warnings) == 1 and "第 2 页" in parsed.warnings[0]
