# -*- coding: utf-8 -*-
"""Build document 1: the from-zero implementation guide."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from docx_kit import Doc, BODY, SMALL  # noqa: E402
import content1a, content1b, content1c, content1d  # noqa: E402

BLOCKS = content1a.BLOCKS + content1b.BLOCKS + content1c.BLOCKS + content1d.BLOCKS


def render(d, blocks):
    first_h1 = True
    for b in blocks:
        kind = b[0]
        if kind == "h1":
            d.h1(b[1], page_break=not first_h1)
            first_h1 = False
        elif kind == "h2":
            d.h2(b[1])
        elif kind == "h3":
            d.h3(b[1])
        elif kind == "p":
            d.p(b[1])
        elif kind == "b":
            d.bullets(b[1])
        elif kind == "n":
            d.numbers(b[1])
        elif kind == "t":
            spec = b[1]
            d.table(spec["cap"], spec["head"], spec["rows"], spec["w"],
                    font=spec.get("font", SMALL),
                    align=spec.get("align"),
                    first_col_bold=spec.get("first_col_bold", False))
        elif kind == "f":
            d.figure(os.path.join(HERE, b[1]), b[2], b[3] if len(b) > 3 else 15.0)
        elif kind == "c":
            d.code(b[1])
        elif kind == "note":
            d.note(b[1], b[2])
        else:
            raise ValueError(kind)


def main():
    d = Doc("“校园百事通” · 备赛与实现指南")
    d.cover(
        ["“校园百事通”", "基于 RAG 的校园智能向导 Agent 实现指南"],
        "从零到可交付：备赛准备、数据建设、工具选型与实施路线",
        [("参赛赛事", "“弘毅杯”第三届桂电南宁研究院“AI+”创新实践大赛"),
         ("参赛赛道", "开放赛道（大模型与智能体应用／智慧校园）"),
         ("作品形态", "可运行智能体 ＋ 校本知识库 ＋ 150 题评测集 ＋ 演示视频"),
         ("文档对象", "团队内部备赛手册，面向 AI 智能体零基础成员"),
         ("版本日期", "V1.0　2026 年 12 月 2 日")],
    )
    d.new_section_with_page_numbers()
    render(d, BLOCKS)
    out = os.path.join(os.path.dirname(HERE), "校园百事通_从零实现指南.docx")
    d.save(out)
    print("SAVED", out)


if __name__ == "__main__":
    main()
