# -*- coding: utf-8 -*-
"""Build document 3: skeleton + prototype walkthrough."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from docx_kit import Doc, SMALL  # noqa: E402
import content3  # noqa: E402


def render(d, blocks):
    first_h1 = True
    for b in blocks:
        kind = b[0]
        if kind == "h1":
            pb = b[2] if len(b) > 2 else True
            d.h1(b[1], page_break=(pb and not first_h1))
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
            d.figure(os.path.join(os.path.dirname(HERE), b[1]), b[2], b[3])
        elif kind == "c":
            d.code(b[1])
        elif kind == "note":
            d.note(b[1], b[2])


def main():
    d = Doc("“校园百事通” · 系统骨架与页面原型")
    d.cover(
        ["“校园百事通”", "系统骨架与页面原型"],
        "先看见它长什么样，再决定怎么把它做出来",
        [("这份文档", "一张图 + 六张页面截图 + 五张表，20 分钟能看完"),
         ("配套文件", "prototype/index.html（双击即可打开的可点击原型）"),
         ("参赛赛事", "“弘毅杯”第三届桂电南宁研究院“AI+”创新实践大赛 · 开放赛道"),
         ("版本日期", "V1.0　2026 年 12 月 3 日")],
    )
    d.new_section_with_page_numbers()
    render(d, content3.BLOCKS)
    out = os.path.join(os.path.dirname(HERE), "校园百事通_页面原型与系统骨架.docx")
    d.save(out)
    print("SAVED", out)


if __name__ == "__main__":
    main()
