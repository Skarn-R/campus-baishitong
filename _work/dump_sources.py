# -*- coding: utf-8 -*-
"""Dump text from the competition notice, application form template and PPT template."""
import sys, os, io
sys.stdout.reconfigure(encoding="utf-8")

from docx import Document
from pptx import Presentation

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def dump_docx(path):
    print("=" * 70)
    print("FILE:", os.path.basename(path))
    print("=" * 70)
    d = Document(path)
    body = d.element.body
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    for child in body.iterchildren():
        tag = child.tag.split('}')[-1]
        if tag == 'p':
            p = Paragraph(child, d)
            t = p.text.strip()
            if t:
                print(f"[{p.style.name}] {t}")
        elif tag == 'tbl':
            tb = Table(child, d)
            print(f"--- TABLE ({len(tb.rows)}x{len(tb.columns)}) ---")
            for row in tb.rows:
                cells = []
                for c in row.cells:
                    cells.append(c.text.replace("\n", " / ").strip())
                print(" | ".join(cells))
            print("--- END TABLE ---")

for name in [
    "“弘毅杯”第三届桂电南宁研究院“AI+”创新实践大赛报名通知 (1).docx",
]:
    p = os.path.join(BASE, name)
    if os.path.exists(p):
        dump_docx(p)
    else:
        print("MISSING:", p)

for name in ["附件\\附件2：大赛项目申报书.docx", "附件\\大赛企业命题（昊华科技）.docx"]:
    p = os.path.join(BASE, name)
    if os.path.exists(p):
        dump_docx(p)
    else:
        print("MISSING:", p)

pp = os.path.join(BASE, "附件\\大赛汇报PPT模板.pptx")
if os.path.exists(pp):
    print("=" * 70)
    print("FILE:", os.path.basename(pp))
    print("=" * 70)
    prs = Presentation(pp)
    for i, slide in enumerate(prs.slides, 1):
        print(f"--- slide {i} ---")
        for sh in slide.shapes:
            if sh.has_text_frame and sh.text_frame.text.strip():
                print("  ", sh.text_frame.text.replace("\n", " / "))
