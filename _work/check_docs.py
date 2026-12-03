# -*- coding: utf-8 -*-
"""Dump docx text for proofreading."""
import sys, os
sys.stdout.reconfigure(encoding="utf-8")
from docx import Document

for name in ["校园百事通_从零实现指南.docx", "校园百事通_团队分工方案.docx"]:
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), name)
    d = Document(path)
    print("=" * 30, name)
    bad = 0
    for i, p in enumerate(d.paragraphs):
        t = p.text
        if "**" in t or "`" in t:
            print("MARKUP LEFTOVER:", repr(t[:120]))
            bad += 1
    for tb in d.tables:
        for row in tb.rows:
            for c in row.cells:
                if "**" in c.text or "`" in c.text:
                    print("TABLE MARKUP:", repr(c.text[:80]))
                    bad += 1
    print("paras:", len(d.paragraphs), "tables:", len(d.tables), "leftovers:", bad)
