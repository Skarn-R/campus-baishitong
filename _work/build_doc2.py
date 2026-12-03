# -*- coding: utf-8 -*-
"""Build document 2: team division of work."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from docx_kit import Doc, SMALL  # noqa: E402
import content2  # noqa: E402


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
                    font=spec.get("font", SMALL))
        elif kind == "f":
            d.figure(os.path.join(HERE, b[1]), b[2], b[3] if len(b) > 3 else 15.0)
        elif kind == "c":
            d.code(b[1])
        elif kind == "note":
            d.note(b[1], b[2])


def main():
    d = Doc("“校园百事通” · 团队分工与协作方案")
    d.cover(
        ["“校园百事通”", "团队四人分工与协作方案"],
        "谁负责哪一段、交给谁什么、什么时候交",
        [("参赛赛事", "“弘毅杯”第三届桂电南宁研究院“AI+”创新实践大赛"),
         ("参赛赛道", "开放赛道（大模型与智能体应用／智慧校园）"),
         ("团队规模", "4 人：1 人文档与呈现，3 人负责系统实现"),
         ("文档用途", "团队内部协作约定，可直接张贴在群里置顶"),
         ("版本日期", "V1.0　2026 年 12 月 2 日")],
    )
    d.new_section_with_page_numbers()
    render(d, content2.BLOCKS)
    out = os.path.join(os.path.dirname(HERE), "校园百事通_团队分工方案.docx")
    d.save(out)
    print("SAVED", out)


if __name__ == "__main__":
    main()
