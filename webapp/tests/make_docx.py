"""把 tests/测试报告.md 转成排好版的 Word 文档。

只针对本报告的结构：标题 / 二级三级标题 / 表格 / 代码块 / 列表 / 粗体。
不做通用 markdown 转换，避免引入一堆没用的兼容分支。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("tests/测试报告.md")
DST = Path(sys.argv[2]) if len(sys.argv) > 2 else SRC.with_suffix(".docx")

# ---------------------------------------------------------------- 字体与颜色

BODY_CN = "宋体"
BODY_EN = "Times New Roman"
HEAD_CN = "黑体"
HEAD_EN = "Arial"
CODE_FONT = "Consolas"

ACCENT = RGBColor(0x1F, 0x3A, 0x5F)      # 深蓝，用于标题
MUTED = RGBColor(0x59, 0x59, 0x59)
CODE_BG = "F2F2F2"
HEADER_BG = "DCE6F1"


def set_run_font(run, cn=BODY_CN, en=BODY_EN, size=None, bold=None, color=None):
    run.font.name = en
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), en)
    rfonts.set(qn("w:hAnsi"), en)
    rfonts.set(qn("w:eastAsia"), cn)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color


def shade(element, fill):
    """给单元格或段落加底色。"""
    pr = element.get_or_add_tcPr() if hasattr(element, "get_or_add_tcPr") else element.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    pr.append(shd)


def add_page_number_footer(section):
    footer = section.footer
    para = footer.paragraphs[0]
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER

    run = para.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_end)
    set_run_font(run, size=9, color=MUTED)


# ---------------------------------------------------------------- 行内解析

INLINE = re.compile(r"(\*\*.+?\*\*|`[^`]+`)")


def add_inline(para, text, size=10.5, color=None, base_bold=False):
    """把 **粗体** 和 `代码` 拆成不同 run。"""
    for piece in INLINE.split(text):
        if not piece:
            continue
        if piece.startswith("**") and piece.endswith("**") and len(piece) > 4:
            run = para.add_run(piece[2:-2])
            set_run_font(run, size=size, bold=True, color=color)
        elif piece.startswith("`") and piece.endswith("`") and len(piece) > 2:
            run = para.add_run(piece[1:-1])
            set_run_font(run, cn=CODE_FONT, en=CODE_FONT, size=size - 0.5,
                         bold=base_bold, color=RGBColor(0xA3, 0x1D, 0x1D))
        else:
            run = para.add_run(piece)
            set_run_font(run, size=size, bold=base_bold, color=color)


# ---------------------------------------------------------------- 文档骨架

def build_styles(doc):
    normal = doc.styles["Normal"]
    normal.font.name = BODY_EN
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), BODY_CN)
    pf = normal.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    pf.line_spacing = 1.35
    pf.space_after = Pt(6)

    for name, size, color, space_before, space_after in (
        ("Heading 1", 15, ACCENT, 18, 8),
        ("Heading 2", 12.5, ACCENT, 12, 5),
        ("Heading 3", 11, RGBColor(0x33, 0x33, 0x33), 10, 4),
    ):
        st = doc.styles[name]
        st.font.name = HEAD_EN
        st.font.size = Pt(size)
        st.font.bold = True
        st.font.color.rgb = color
        st.element.rPr.rFonts.set(qn("w:eastAsia"), HEAD_CN)
        st.paragraph_format.space_before = Pt(space_before)
        st.paragraph_format.space_after = Pt(space_after)
        st.paragraph_format.keep_with_next = True


def setup_page(doc):
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.4)
    section.bottom_margin = Cm(2.2)
    section.left_margin = Cm(2.6)
    section.right_margin = Cm(2.6)
    add_page_number_footer(section)
    return section



def _add_left_border(para, color="1F3A5F", size="18"):
    """给段落加一条左侧竖线，模拟引用块。"""
    p_pr = para._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), size)
    left.set(qn("w:space"), "10")
    left.set(qn("w:color"), color)
    pbdr.append(left)
    # 按 OOXML schema 顺序插到 shd/ind 等元素之前
    p_pr.insert_element_before(
        pbdr,
        "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:kinsoku", "w:wordWrap",
        "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE", "w:autoSpaceDN",
        "w:bidi", "w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind",
        "w:contextualSpacing", "w:mirrorIndents", "w:suppressOverlap", "w:jc",
        "w:textDirection", "w:textAlignment", "w:textboxTightWrap",
        "w:outlineLvl", "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr",
        "w:pPrChange",
    )


# ---------------------------------------------------------------- 表格

def parse_table(rows):
    """rows: ['| a | b |', '|---|---|', ...] → (header, body)"""
    def cells(line):
        return [c.strip() for c in line.strip().strip("|").split("|")]

    header = cells(rows[0])
    body = [cells(r) for r in rows[2:] if r.strip()]
    return header, body


def add_table(doc, header, body):
    ncol = len(header)
    table = doc.add_table(rows=1, cols=ncol)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True

    hdr = table.rows[0]
    for i, text in enumerate(header):
        cell = hdr.cells[i]
        cell.text = ""
        para = cell.paragraphs[0]
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        para.paragraph_format.space_after = Pt(2)
        para.paragraph_format.space_before = Pt(2)
        add_inline(para, text, size=9.5, base_bold=True, color=ACCENT)
        shade(cell._tc, HEADER_BG)
    # 表头跨页重复
    tr_pr = hdr._tr.get_or_add_trPr()
    tr_pr.append(OxmlElement("w:cantSplit"))
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)

    for row in body:
        new_row = table.add_row()
        tr_pr = new_row._tr.get_or_add_trPr()
        cant_split = OxmlElement("w:cantSplit")
        tr_pr.append(cant_split)
        cells = new_row.cells
        for i in range(ncol):
            cell = cells[i]
            cell.text = ""
            para = cell.paragraphs[0]
            para.paragraph_format.space_after = Pt(2)
            para.paragraph_format.space_before = Pt(2)
            text = row[i] if i < len(row) else ""
            add_inline(para, text, size=9)

    doc.add_paragraph().paragraph_format.space_after = Pt(2)


# ---------------------------------------------------------------- 主流程

def main():
    if not SRC.exists():
        sys.exit(f"找不到源文件：{SRC}")

    lines = SRC.read_text(encoding="utf-8").splitlines()

    doc = Document()
    build_styles(doc)
    setup_page(doc)

    i = 0
    first_heading_done = False
    front_matter = True   # 标题与第一个 ## 之间的几行，居中排版

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # 分隔线：跳过
        if stripped == "---":
            i += 1
            continue

        # 代码块
        if stripped.startswith("```"):
            i += 1
            block = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1  # 跳过后面的 ```
            for n, code_line in enumerate(block):
                para = doc.add_paragraph()
                pf = para.paragraph_format
                pf.space_after = Pt(0)
                pf.space_before = Pt(0)
                pf.left_indent = Cm(0.6)
                pf.line_spacing = 1.0
                pf.keep_together = True
                # 整块尽量留在同一页，别被拦腰截断
                if n < len(block) - 1:
                    pf.keep_with_next = True
                shade(para._p, CODE_BG)
                run = para.add_run(code_line if code_line else " ")
                set_run_font(run, cn=CODE_FONT, en=CODE_FONT, size=9)
            doc.add_paragraph().paragraph_format.space_after = Pt(2)
            continue

        # 表格
        if stripped.startswith("|") and i + 1 < len(lines) and \
                re.match(r"^\|[\s:|-]+\|$", lines[i + 1].strip()):
            block = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                block.append(lines[i])
                i += 1
            header, body = parse_table(block)
            add_table(doc, header, body)
            continue

        # 一级标题（文档标题）
        if stripped.startswith("# ") and not stripped.startswith("## "):
            text = stripped[2:].strip()
            para = doc.add_paragraph()
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            para.paragraph_format.space_before = Pt(6)
            para.paragraph_format.space_after = Pt(10)
            add_inline(para, text, size=20, color=ACCENT, base_bold=True)
            first_heading_done = True
            i += 1
            continue

        # 二级 / 三级标题
        if stripped.startswith("### "):
            doc.add_heading(stripped[4:].strip(), level=3)
            i += 1
            continue
        if stripped.startswith("## "):
            front_matter = False
            doc.add_heading(stripped[3:].strip(), level=1)
            i += 1
            continue

        # 封面元信息：只限标题与第一个 ## 之间的几行
        if front_matter:
            para = doc.add_paragraph()
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            para.paragraph_format.space_after = Pt(2)
            add_inline(para, stripped, size=10, color=MUTED)
            i += 1
            continue

        # 列表
        if stripped.startswith(("- ", "* ")):
            para = doc.add_paragraph(style="List Bullet")
            para.paragraph_format.space_after = Pt(3)
            para.paragraph_format.line_spacing = 1.3
            add_inline(para, stripped[2:].strip())
            i += 1
            continue

        # 有序列表：手工编号，避免 Word 的列表编号跨列表累加
        m = re.match(r"^(\d+)\.\s+(.*)$", stripped)
        if m:
            para = doc.add_paragraph()
            pf = para.paragraph_format
            pf.left_indent = Cm(0.95)
            pf.first_line_indent = Cm(-0.95)
            pf.space_after = Pt(3)
            pf.line_spacing = 1.3
            num_run = para.add_run(f"{m.group(1)}.  ")
            set_run_font(num_run, size=10.5, bold=True, color=ACCENT)
            add_inline(para, m.group(2))
            i += 1
            continue

        # 引用块
        if stripped.startswith(">"):
            text = stripped.lstrip(">").strip()
            para = doc.add_paragraph()
            pf = para.paragraph_format
            pf.left_indent = Cm(0.85)
            pf.right_indent = Cm(0.35)
            pf.space_before = Pt(6)
            pf.space_after = Pt(6)
            pf.line_spacing = 1.3
            _add_left_border(para)
            add_inline(para, text, size=10, color=RGBColor(0x33, 0x33, 0x33))
            i += 1
            continue

        # 空行
        if not stripped:
            i += 1
            continue

        # 正文
        para = doc.add_paragraph()
        add_inline(para, stripped)
        i += 1

    doc.save(DST)
    print(f"已写入 {DST}")


if __name__ == "__main__":
    main()
