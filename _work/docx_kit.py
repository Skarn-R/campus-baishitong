# -*- coding: utf-8 -*-
"""Word document toolkit: Chinese official-document styling with schema-safe XML writes."""

from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_SECTION
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

SONG = "宋体"
HEI = "黑体"
MONO = "Consolas"
BLACK = RGBColor(0, 0, 0)
INK = RGBColor(0x1F, 0x33, 0x50)
GRAY = RGBColor(0x59, 0x5F, 0x69)
BLUE = RGBColor(0x1F, 0x4E, 0x79)

BODY = 10.5      # 五号
SMALL = 9        # 小五
CAPTION = 9

RPR_ORDER = ["rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps", "strike",
             "dstrike", "outline", "shadow", "emboss", "imprint", "noProof", "snapToGrid",
             "vanish", "webHidden", "color", "spacing", "w", "kern", "position", "sz",
             "szCs", "highlight", "u", "effect", "bdr", "shd", "fitText", "vertAlign",
             "rtl", "cs", "em", "lang", "eastAsianLayout", "specVanish", "oMath"]
PPR_ORDER = ["pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl",
             "numPr", "suppressLineNumbers", "pBdr", "shd", "tabs", "suppressAutoHyphens",
             "kinsoku", "wordWrap", "overflowPunct", "topLinePunct", "autoSpaceDE",
             "autoSpaceDN", "bidi", "adjustRightInd", "snapToGrid", "spacing", "ind",
             "contextualSpacing", "mirrorIndents", "suppressOverlap", "jc", "textDirection",
             "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr",
             "sectPr", "pPrChange"]
TCPR_ORDER = ["cnfStyle", "tcW", "gridSpan", "hMerge", "vMerge", "tcBorders", "shd",
              "noWrap", "tcMar", "textDirection", "tcFitText", "vAlign", "hideMark"]
TBLPR_ORDER = ["tblStyle", "tblpPr", "tblOverlap", "bidiVisual", "tblStyleRowBandSize",
               "tblStyleColBandSize", "tblW", "jc", "tblCellSpacing", "tblInd",
               "tblBorders", "shd", "tblLayout", "tblCellMar", "tblLook", "tblCaption",
               "tblDescription"]
TRPR_ORDER = ["cnfStyle", "divId", "gridBefore", "gridAfter", "wBefore", "wAfter",
              "cantSplit", "trHeight", "tblHeader", "tblCellSpacing", "jc", "hidden"]


def put(parent, child, order):
    """Insert child into parent honouring the OOXML child order; replace same-tag sibling."""
    tag = child.tag.split("}")[-1]
    for old in parent.findall(child.tag):
        parent.remove(old)
    idx = order.index(tag) if tag in order else len(order)
    for existing in list(parent):
        etag = existing.tag.split("}")[-1]
        if etag in order and order.index(etag) > idx:
            existing.addprevious(child)
            return child
    parent.append(child)
    return child


def el(tag, **attrs):
    e = OxmlElement(tag)
    for k, v in attrs.items():
        e.set(qn(f"w:{k}"), str(v))
    return e


def set_font(run, name=SONG, size=BODY, bold=False, color=BLACK, italic=False):
    run.font.name = name
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    if color is not None:
        run.font.color.rgb = color
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = el("w:rFonts")
        put(rPr, rFonts, RPR_ORDER)
    for attr in ("ascii", "hAnsi", "eastAsia", "cs"):
        rFonts.set(qn(f"w:{attr}"), name)


def cell_shade(cell, hex_fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = el("w:shd", val="clear", color="auto", fill=hex_fill)
    put(tcPr, shd, TCPR_ORDER)


def cell_borders(cell, spec):
    """spec: dict edge -> (sz, color)"""
    tcPr = cell._tc.get_or_add_tcPr()
    borders = el("w:tcBorders")
    for edge in ("top", "left", "bottom", "right"):
        sz, color = spec.get(edge, (0, "FFFFFF"))
        borders.append(el(f"w:{edge}", val="single" if sz else "nil", sz=max(sz, 2), space="0", color=color))
    put(tcPr, borders, TCPR_ORDER)


def para_border(paragraph, spec):
    pPr = paragraph._p.get_or_add_pPr()
    pbdr = el("w:pBdr")
    for edge in ("top", "left", "bottom", "right"):
        if edge in spec:
            sz, color, space = spec[edge]
            pbdr.append(el(f"w:{edge}", val="single", sz=sz, space=space, color=color))
    put(pPr, pbdr, PPR_ORDER)


def para_shade(paragraph, hex_fill):
    pPr = paragraph._p.get_or_add_pPr()
    put(pPr, el("w:shd", val="clear", color="auto", fill=hex_fill), PPR_ORDER)


def _space(p, before=0, after=0, line=1.5):
    pf = p.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    if line:
        pf.line_spacing = line


def _first_line_chars(p, chars):
    pf = p.paragraph_format
    pf.first_line_indent = Pt(BODY * chars)
    pPr = p._p.get_or_add_pPr()
    ind = pPr.find(qn("w:ind"))
    if ind is not None:
        ind.set(qn("w:firstLineChars"), str(int(chars * 100)))


def add_page_field(paragraph):
    fld = el("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE \\* MERGEFORMAT")
    r = el("w:r")
    rPr = el("w:rPr")
    rPr.append(el("w:rFonts", ascii=SONG, hAnsi=SONG, eastAsia=SONG))
    rPr.append(el("w:sz", val="18"))
    r.append(rPr)
    t = el("w:t")
    t.text = "1"
    r.append(t)
    fld.append(r)
    paragraph._p.append(fld)


class Doc:
    def __init__(self, header_text):
        self.doc = Document()
        self.header_text = header_text
        self._setup()

    # ------------------------------------------------------------------ setup
    def _setup(self):
        d = self.doc
        sec = d.sections[0]
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        sec.top_margin = Cm(2.54)
        sec.bottom_margin = Cm(2.54)
        sec.left_margin = Cm(3.0)
        sec.right_margin = Cm(2.6)
        sec.header_distance = Cm(1.4)
        sec.footer_distance = Cm(1.6)

        normal = d.styles["Normal"]
        normal.font.name = SONG
        normal.font.size = Pt(BODY)
        rPr = normal.element.get_or_add_rPr()
        rFonts = rPr.find(qn("w:rFonts"))
        if rFonts is None:
            rFonts = el("w:rFonts")
            put(rPr, rFonts, RPR_ORDER)
        for attr in ("ascii", "hAnsi", "eastAsia", "cs"):
            rFonts.set(qn(f"w:{attr}"), SONG)
        normal.paragraph_format.line_spacing = 1.5
        normal.paragraph_format.space_before = Pt(0)
        normal.paragraph_format.space_after = Pt(0)

        for name, size in (("Heading 1", 14), ("Heading 2", 12), ("Heading 3", BODY)):
            st = d.styles[name]
            st.font.name = SONG
            st.font.size = Pt(size)
            st.font.bold = True
            st.font.color.rgb = BLACK
            st.font.italic = False
            rPr = st.element.get_or_add_rPr()
            rFonts = rPr.find(qn("w:rFonts"))
            if rFonts is None:
                rFonts = el("w:rFonts")
                put(rPr, rFonts, RPR_ORDER)
            for attr in ("ascii", "hAnsi", "eastAsia", "cs"):
                rFonts.set(qn(f"w:{attr}"), SONG)
            st.paragraph_format.space_before = Pt(12 if name == "Heading 1" else 9)
            st.paragraph_format.space_after = Pt(6 if name == "Heading 1" else 4)
            st.paragraph_format.line_spacing = 1.35
            st.paragraph_format.keep_with_next = True

    # ------------------------------------------------------------ structure
    def cover(self, title_lines, subtitle, meta_rows):
        d = self.doc
        for _ in range(2):
            p = d.add_paragraph()
            _space(p, line=1.0)
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _space(p, before=30, line=1.5)
        for i, line in enumerate(title_lines):
            run = p.add_run(line if i == 0 else "\n" + line)
            set_font(run, HEI, 26 if i == 0 else 18, bold=True, color=INK)
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _space(p, before=12, line=1.25)
        run = p.add_run(subtitle)
        set_font(run, SONG, 14, color=GRAY)

        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _space(p, before=10, line=1.0)
        run = p.add_run("—" * 16)
        set_font(run, SONG, 11, color=BLUE)

        for _ in range(6):
            p = d.add_paragraph()
            _space(p, line=1.0)

        t = d.add_table(rows=len(meta_rows), cols=2)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        borders = el("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            borders.append(el(f"w:{edge}", val="nil"))
        put(t._tbl.tblPr, borders, TBLPR_ORDER)
        for width, col in zip((3.6, 8.4), t.columns):
            col.width = Cm(width)
        for i, (k, v) in enumerate(meta_rows):
            for j, txt in enumerate((k, v)):
                cell = t.cell(i, j)
                cell.width = Cm(3.6 if j == 0 else 8.4)
                p = cell.paragraphs[0]
                _space(p, before=4, after=4, line=1.25)
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                run = p.add_run(txt)
                set_font(run, SONG, 11, bold=(j == 0), color=INK if j else GRAY)
            cell_borders(t.cell(i, 1), {"bottom": (4, "D9DEE6")})

        for _ in range(4):
            p = d.add_paragraph()
            _space(p, line=1.0)
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run("2026 年 12 月")
        set_font(run, SONG, 12, color=GRAY)

    def new_section_with_page_numbers(self):
        d = self.doc
        sec = d.add_section(WD_SECTION.NEW_PAGE)
        sec.top_margin = Cm(2.54)
        sec.bottom_margin = Cm(2.54)
        sec.left_margin = Cm(3.0)
        sec.right_margin = Cm(2.6)

        sec.header.is_linked_to_previous = False
        hp = sec.header.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        run = hp.add_run(self.header_text)
        set_font(run, SONG, SMALL, color=GRAY)
        para_border(hp, {"bottom": (6, "BFC8D4", 2)})

        sec.footer.is_linked_to_previous = False
        fp = sec.footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r1 = fp.add_run("— ")
        set_font(r1, SONG, SMALL, color=GRAY)
        add_page_field(fp)
        r2 = fp.add_run(" —")
        set_font(r2, SONG, SMALL, color=GRAY)

        sectPr = sec._sectPr
        put(sectPr, el("w:pgNumType", start="1"), ["footnotePr", "endnotePr", "type", "pgSz",
                                                   "pgMar", "paperSrc", "pgBorders", "lnNumType",
                                                   "pgNumType", "cols", "formProt", "vAlign",
                                                   "noEndnote", "titlePg", "textDirection",
                                                   "bidi", "rtlGutter", "docGrid", "printerSettings"])
        return sec

    def h1(self, text, page_break=True):
        p = self.doc.add_paragraph(style="Heading 1")
        if page_break:
            p.paragraph_format.page_break_before = True
            p.paragraph_format.space_before = Pt(0)
        else:
            p.paragraph_format.space_before = Pt(12)
        p.paragraph_format.space_after = Pt(10)
        run = p.add_run(text)
        set_font(run, SONG, 14, bold=True, color=BLACK)
        return p

    def h2(self, text):
        p = self.doc.add_paragraph(style="Heading 2")
        p.paragraph_format.space_before = Pt(10)
        p.paragraph_format.space_after = Pt(4)
        run = p.add_run(text)
        set_font(run, SONG, 12, bold=True, color=BLACK)
        return p

    def h3(self, text):
        p = self.doc.add_paragraph(style="Heading 3")
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(2)
        run = p.add_run(text)
        set_font(run, SONG, BODY, bold=True, color=BLACK)
        return p

    def p(self, text, indent=2, align="justify", size=BODY, after=0, before=0):
        para = self.doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY if align == "justify" else WD_ALIGN_PARAGRAPH.LEFT
        _space(para, before=before, after=after, line=1.5)
        if indent:
            _first_line_chars(para, indent)
        self._rich(para, text, size)
        return para

    def _rich(self, para, text, size=BODY):
        """Inline markup: **bold** and `mono`."""
        import re
        buf = []
        bold = False
        mono = False

        def flush():
            if not buf:
                return
            chunk = "".join(buf)
            buf.clear()
            run = para.add_run(chunk)
            if mono:
                set_font(run, MONO, size - 1.0, bold=bold, color=RGBColor(0x1F, 0x33, 0x50))
            else:
                set_font(run, SONG, size, bold=bold, color=BLACK)

        for token in re.split(r"(\*\*|`)", text):
            if token == "**":
                flush()
                bold = not bold
            elif token == "`":
                flush()
                mono = not mono
            elif token:
                buf.append(token)
        flush()

    def bullets(self, items, size=BODY):
        for it in items:
            para = self.doc.add_paragraph()
            para.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            _space(para, before=1, after=1, line=1.45)
            para.paragraph_format.left_indent = Cm(0.85)
            para.paragraph_format.first_line_indent = Cm(-0.42)
            run = para.add_run("• ")
            set_font(run, SONG, size, color=BLUE)
            self._rich(para, it, size)

    def numbers(self, items, size=BODY, start=1):
        for i, it in enumerate(items, start):
            para = self.doc.add_paragraph()
            para.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            _space(para, before=1, after=1, line=1.45)
            para.paragraph_format.left_indent = Cm(1.0)
            para.paragraph_format.first_line_indent = Cm(-0.6)
            run = para.add_run(f"{i}. ")
            set_font(run, SONG, size)
            self._rich(para, it, size)

    # -------------------------------------------------------------- tables
    def _fix_layout(self, table, widths):
        for width, col in zip(widths, table.columns):
            col.width = Cm(width)

    def table(self, caption, head, rows, widths, font=SMALL, align=None,
              header_fill="E9EFF7", zebra="F7F9FC", first_col_bold=False):
        if caption:
            cp = self.doc.add_paragraph()
            cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _space(cp, before=8, after=3, line=1.2)
            run = cp.add_run(caption)
            set_font(run, SONG, CAPTION, bold=True, color=INK)

        table = self.doc.add_table(rows=1, cols=len(head))
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        self._fix_layout(table, widths)

        hdr = table.rows[0]
        trPr = hdr._tr.get_or_add_trPr()
        put(trPr, el("w:tblHeader"), TRPR_ORDER)
        self._cant_split(hdr)
        for i, h in enumerate(head):
            cell = hdr.cells[i]
            cell.width = Cm(widths[i])
            cell_shade(cell, header_fill)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _space(p, before=2.5, after=2.5, line=1.15)
            run = p.add_run(h)
            set_font(run, SONG, font, bold=True, color=INK)
            self._valign(cell)

        for r_i, row in enumerate(rows):
            cells = table.add_row().cells
            self._cant_split(table.rows[-1])
            for c_i, val in enumerate(row):
                cell = cells[c_i]
                cell.width = Cm(widths[c_i])
                if zebra and r_i % 2 == 1:
                    cell_shade(cell, zebra)
                p = cell.paragraphs[0]
                p.alignment = (align or {}).get(c_i, WD_ALIGN_PARAGRAPH.LEFT)
                _space(p, before=2.5, after=2.5, line=1.15)
                for li, line in enumerate(str(val).split("\n")):
                    if li:
                        p.add_run().add_break()
                    self._rich(p, line, font)
                self._valign(cell)
        sp = self.doc.add_paragraph()
        _space(sp, before=2, after=0, line=1.0)
        return table

    def _valign(self, cell):
        tcPr = cell._tc.get_or_add_tcPr()
        put(tcPr, el("w:vAlign", val="center"), TCPR_ORDER)

    def _cant_split(self, row):
        trPr = row._tr.get_or_add_trPr()
        put(trPr, el("w:cantSplit"), TRPR_ORDER)

    # ------------------------------------------------------------- figures
    def figure(self, path, caption, width_cm=15.0):
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _space(p, before=8, after=4, line=1.0)
        run = p.add_run()
        run.add_picture(path, width=Cm(width_cm))
        lp = self.doc.add_paragraph()
        lp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _space(lp, before=0, after=8, line=1.2)
        run = lp.add_run(caption)
        set_font(run, SONG, CAPTION, bold=True, color=INK)

    # ---------------------------------------------------------------- code
    def code(self, text, size=8.5):
        p = self.doc.add_paragraph()
        _space(p, before=5, after=6, line=1.1)
        p.paragraph_format.left_indent = Cm(0.5)
        p.paragraph_format.right_indent = Cm(0.2)
        para_shade(p, "F4F6F8")
        para_border(p, {"left": (12, "8FA8C0", 6)})
        for i, line in enumerate(text.split("\n")):
            if i:
                p.add_run().add_break()
            run = p.add_run(line if line else " ")
            set_font(run, MONO, size, color=RGBColor(0x22, 0x22, 0x22))

    def note(self, title, text, fill="FBF6E9", edge="C8A34A"):
        table = self.doc.add_table(rows=1, cols=1)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        for col in table.columns:
            col.width = Cm(15.2)
        cell = table.cell(0, 0)
        cell.width = Cm(15.2)
        cell_shade(cell, fill)
        cell_borders(cell, {"left": (18, edge), "top": (4, "E2D8BF"),
                            "bottom": (4, "E2D8BF"), "right": (4, "E2D8BF")})
        p = cell.paragraphs[0]
        _space(p, before=5, after=2, line=1.35)
        run = p.add_run(title)
        set_font(run, SONG, BODY, bold=True, color=RGBColor(0x7A, 0x5A, 0x10))
        p2 = cell.add_paragraph()
        _space(p2, before=0, after=5, line=1.45)
        self._rich(p2, text, BODY)
        self._cant_split(table.rows[0])
        sp = self.doc.add_paragraph()
        _space(sp, before=2, after=0, line=1.0)

    def blank(self, lines=1, size=6):
        for _ in range(lines):
            p = self.doc.add_paragraph()
            _space(p, line=1.0)
            run = p.add_run("")
            set_font(run, SONG, size)

    def save(self, path):
        self.doc.save(path)
        return path
