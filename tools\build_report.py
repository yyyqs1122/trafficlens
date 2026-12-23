"""Build the Word experiment report for TrafficLens.

Requires python-docx. Run from the project root:
    python tools/build_report.py
Outputs: 实验报告.docx in the project root.
"""
from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "docs" / "images"
OUT = ROOT / "实验报告.docx"

SONG = "宋体"
LATIN = "Times New Roman"
BLACK = RGBColor(0, 0, 0)


# ---------------------------------------------------------------------------
# Low-level formatting helpers
# ---------------------------------------------------------------------------
def set_rfonts(rpr, east_asia: str = SONG, latin: str = LATIN) -> None:
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if rfonts.get(qn(attr)) is not None:
            del rfonts.attrib[qn(attr)]
    rfonts.set(qn("w:ascii"), latin)
    rfonts.set(qn("w:hAnsi"), latin)
    rfonts.set(qn("w:cs"), latin)
    rfonts.set(qn("w:eastAsia"), east_asia)


def fmt_run(run, size: float = 12, bold: bool = False, underline: bool = False):
    run.font.name = LATIN
    run.font.size = Pt(size)
    run.bold = bold
    run.underline = underline
    run.font.color.rgb = BLACK
    set_rfonts(run._element.get_or_add_rPr())
    return run


def set_style_font(style, size: float, bold: bool, east_asia: str = SONG) -> None:
    style.font.name = LATIN
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.italic = False
    style.font.color.rgb = BLACK
    rpr = style.element.get_or_add_rPr()
    color = rpr.find(qn("w:color"))
    if color is not None:
        for attr in ("w:themeColor", "w:themeShade", "w:themeTint"):
            if color.get(qn(attr)) is not None:
                del color.attrib[qn(attr)]
    set_rfonts(rpr, east_asia=east_asia)


def set_first_line_chars(p, chars: int = 200, first_twips: int = 480) -> None:
    ppr = p._p.get_or_add_pPr()
    ind = ppr.find(qn("w:ind"))
    if ind is None:
        ind = OxmlElement("w:ind")
        ppr.append(ind)
    if chars <= 0:
        ind.set(qn("w:firstLineChars"), "0")
        ind.set(qn("w:firstLine"), "0")
    else:
        ind.set(qn("w:firstLineChars"), str(chars))
        ind.set(qn("w:firstLine"), str(first_twips))


def set_style_first_line(style, chars: int = 200, first_twips: int = 480) -> None:
    ppr = style.element.get_or_add_pPr()
    ind = ppr.find(qn("w:ind"))
    if ind is None:
        ind = OxmlElement("w:ind")
        ppr.append(ind)
    if chars <= 0:
        ind.set(qn("w:firstLineChars"), "0")
        ind.set(qn("w:firstLine"), "0")
    else:
        ind.set(qn("w:firstLineChars"), str(chars))
        ind.set(qn("w:firstLine"), str(twips := first_twips))


def set_no_indent(p) -> None:
    set_first_line_chars(p, 0, 0)
    p.paragraph_format.left_indent = Pt(0)
    p.paragraph_format.right_indent = Pt(0)


def set_margins(section) -> None:
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.5)
    section.bottom_margin = Cm(2.5)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(2.5)


def add_field(paragraph, instr: str, placeholder: str = "") -> None:
    run_begin = paragraph.add_run()
    fld = OxmlElement("w:fldChar")
    fld.set(qn("w:fldCharType"), "begin")
    run_begin._r.append(fld)

    run_instr = paragraph.add_run()
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = instr
    run_instr._r.append(it)

    run_sep = paragraph.add_run()
    fld = OxmlElement("w:fldChar")
    fld.set(qn("w:fldCharType"), "separate")
    run_sep._r.append(fld)

    run_text = paragraph.add_run(placeholder)
    fmt_run(run_text, size=10.5)

    run_end = paragraph.add_run()
    fld = OxmlElement("w:fldChar")
    fld.set(qn("w:fldCharType"), "end")
    run_end._r.append(fld)
    for r in (run_begin, run_instr, run_sep, run_end):
        fmt_run(r, size=10.5)


def add_page_number_footer(section) -> None:
    section.footer.is_linked_to_previous = False
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    set_no_indent(p)
    add_field(p, " PAGE ", "1")


def add_section_page_start(section, start: int = 1) -> None:
    sect_pr = section._sectPr
    pg = OxmlElement("w:pgNumType")
    pg.set(qn("w:start"), str(start))
    sect_pr.insert_element_before(
        pg,
        "w:cols",
        "w:formProt",
        "w:vAlign",
        "w:noEndnote",
        "w:titlePg",
        "w:textDirection",
        "w:bidi",
        "w:rtlGutter",
        "w:docGrid",
        "w:printerSettings",
        "w:sectPrChange",
    )


def enable_update_fields(doc: Document) -> None:
    settings = doc.settings.element
    uf = OxmlElement("w:updateFields")
    uf.set(qn("w:val"), "true")
    settings.insert_element_before(
        uf,
        "w:hdrShapeDefaults",
        "w:footnotePr",
        "w:endnotePr",
        "w:compat",
        "w:docVars",
        "w:rsids",
        "m:mathPr",
        "w:attachedSchema",
        "w:themeFontLang",
        "w:clrSchemeMapping",
        "w:doNotIncludeSubdocsInStats",
        "w:doNotAutoCompressPictures",
        "w:forceUpgrade",
        "w:captions",
        "w:readModeInkLockDown",
        "w:smartTagType",
        "w:schemaLibrary",
        "w:shapeDefaults",
        "w:doNotEmbedSmartTags",
        "w:decimalSymbol",
        "w:listSeparator",
    )


# ---------------------------------------------------------------------------
# Document building helpers
# ---------------------------------------------------------------------------
def build_document() -> Document:
    doc = Document()

    # Normal style
    normal = doc.styles["Normal"]
    set_style_font(normal, 12, False)
    pf = normal.paragraph_format
    pf.line_spacing = 1.5
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    set_style_first_line(normal, 200, 480)

    # Heading styles (all Songti per course requirement)
    for name, size, before, after in [
        ("Heading 1", 16, 14, 6),
        ("Heading 2", 14, 11, 5),
        ("Heading 3", 12, 9, 4),
    ]:
        st = doc.styles[name]
        set_style_font(st, size, True)
        st.paragraph_format.space_before = Pt(before)
        st.paragraph_format.space_after = Pt(after)
        st.paragraph_format.line_spacing = 1.25
        st.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
        st.paragraph_format.keep_with_next = True
        set_style_first_line(st, 0, 0)

    # Caption style
    cap = doc.styles["Caption"]
    set_style_font(cap, 10.5, False)
    cap.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cap.paragraph_format.line_spacing = 1.0
    cap.paragraph_format.space_before = Pt(3)
    cap.paragraph_format.space_after = Pt(6)
    set_style_first_line(cap, 0, 0)

    section = doc.sections[0]
    set_margins(section)
    section.footer.is_linked_to_previous = False

    # ---------------- Cover ----------------
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_no_indent(p)
    p.paragraph_format.space_before = Pt(110)
    p.paragraph_format.space_after = Pt(30)
    fmt_run(p.add_run("计算机视觉课程实践"), size=16, bold=True)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_no_indent(p)
    p.paragraph_format.line_spacing = 1.4
    p.paragraph_format.space_after = Pt(26)
    fmt_run(
        p.add_run("TrafficLens：基于 Ultralytics YOLO11 与 ByteTrack 的多车道车流量与拥堵分析系统"),
        size=22,
        bold=True,
    )

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_no_indent(p)
    p.paragraph_format.space_after = Pt(70)
    fmt_run(p.add_run("实验报告"), size=16, bold=True)

    for line in (
        "技术方向：目标检测与多目标跟踪（Ultralytics YOLO）",
        "项目名称：TrafficLens 多车道车流量与拥堵分析系统",
        "完成日期：2026 年 12 月 23 日",
    ):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_no_indent(p)
        p.paragraph_format.space_after = Pt(10)
        fmt_run(p.add_run(line), size=12)

    # ---------------- TOC ----------------
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_no_indent(p)
    p.paragraph_format.page_break_before = True
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(14)
    fmt_run(p.add_run("目  录"), size=16, bold=True)

    toc_p = doc.add_paragraph()
    toc_p.paragraph_format.line_spacing = 1.0
    toc_p.paragraph_format.space_before = Pt(0)
    toc_p.paragraph_format.space_after = Pt(0)
    set_no_indent(toc_p)
    add_field(toc_p, ' TOC \\o "1-2" \\h \\z \\u ', "（目录将在打开文档时自动更新；如未更新，请右键选择“更新域”）")

    # ---------------- Body section ----------------
    body_sec = doc.add_section(WD_SECTION.NEW_PAGE)
    set_margins(body_sec)
    add_page_number_footer(body_sec)
    add_section_page_start(body_sec, 1)
    enable_update_fields(doc)

    def h1(text: str) -> None:
        p = doc.add_paragraph(style="Heading 1")
        set_no_indent(p)
        fmt_run(p.add_run(text), size=16, bold=True)

    def h2(text: str) -> None:
        p = doc.add_paragraph(style="Heading 2")
        set_no_indent(p)
        fmt_run(p.add_run(text), size=14, bold=True)

    def body(text: str) -> None:
        p = doc.add_paragraph(style="Normal")
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        fmt_run(p.add_run(text), size=12)
        set_first_line_chars(p, 200, 480)

    def bullet(text: str) -> None:
        p = doc.add_paragraph(style="Normal")
        p.paragraph_format.left_indent = Cm(0.74)
        p.paragraph_format.first_line_indent = Cm(-0.37)
        p.paragraph_format.line_spacing = 1.5
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        fmt_run(p.add_run("•  " + text), size=12)
        set_no_indent(p)
        p.paragraph_format.left_indent = Cm(0.74)
        p.paragraph_format.first_line_indent = Cm(-0.37)

    def code_line(text: str) -> None:
        p = doc.add_paragraph(style="Normal")
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_before = Pt(3)
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.left_indent = Cm(0.6)
        set_no_indent(p)
        p.paragraph_format.left_indent = Cm(0.6)
        fmt_run(p.add_run(text), size=10.5)

    def add_figure(path: Path, width_cm: float, caption: str) -> None:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.keep_with_next = True
        set_no_indent(p)
        run = p.add_run()
        run.add_picture(str(path), width=Cm(width_cm))

        c = doc.add_paragraph(style="Caption")
        c.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_no_indent(c)
        fmt_run(c.add_run(caption), size=10.5)

    def add_table(
        caption: str,
        headers: list[str],
        rows: list[list[str]],
        widths: list[float],
        aligns: list[str],
        font_size: float = 10.5,
    ) -> None:
        c = doc.add_paragraph(style="Caption")
        c.alignment = WD_ALIGN_PARAGRAPH.CENTER
        c.paragraph_format.space_before = Pt(6)
        c.paragraph_format.space_after = Pt(3)
        c.paragraph_format.keep_with_next = True
        set_no_indent(c)
        fmt_run(c.add_run(caption), size=10.5)

        table = doc.add_table(rows=1 + len(rows), cols=len(headers))
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        table.style = "Table Grid"

        tbl = table._tbl
        tblPr = tbl.tblPr
        # Width in dxa (twips): 1 cm = 567 twips
        tblW = tblPr.find(qn("w:tblW"))
        if tblW is None:
            tblW = OxmlElement("w:tblW")
            tblPr.append(tblW)
        tblW.set(qn("w:type"), "dxa")
        tblW.set(qn("w:w"), str(int(sum(widths) * 567)))
        layout = OxmlElement("w:tblLayout")
        layout.set(qn("w:type"), "fixed")
        tblPr.insert_element_before(
            layout, "w:tblCellMar", "w:tblLook", "w:tblCaption", "w:tblDescription", "w:tblPrChange"
        )

        # borders: 0.5 pt black thin lines
        borders = OxmlElement("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            el = OxmlElement(f"w:{edge}")
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), "4")
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), "000000")
            borders.append(el)
        tblPr.insert_element_before(
            borders,
            "w:shd",
            "w:tblLayout",
            "w:tblCellMar",
            "w:tblLook",
            "w:tblCaption",
            "w:tblDescription",
            "w:tblPrChange",
        )

        # cell margins
        cell_mar = OxmlElement("w:tblCellMar")
        for side, val in (("top", 30), ("bottom", 30), ("left", 85), ("right", 85)):
            el = OxmlElement(f"w:{side}")
            el.set(qn("w:w"), str(val))
            el.set(qn("w:type"), "dxa")
            cell_mar.append(el)
        tblPr.insert_element_before(
            cell_mar, "w:tblLook", "w:tblCaption", "w:tblDescription", "w:tblPrChange"
        )

        for grid_col, w in zip(tbl.tblGrid.gridCol_lst, widths):
            grid_col.set(qn("w:w"), str(int(w * 567)))

        def fill_cell(cell, text: str, align: str, bold: bool, shade: bool) -> None:
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            cell.width = Cm(widths[cell_idx[0]])
            p = cell.paragraphs[0]
            p.alignment = {
                "left": WD_ALIGN_PARAGRAPH.LEFT,
                "center": WD_ALIGN_PARAGRAPH.CENTER,
                "right": WD_ALIGN_PARAGRAPH.RIGHT,
            }[align]
            p.paragraph_format.line_spacing = 1.0
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(1)
            set_no_indent(p)
            fmt_run(p.add_run(text), size=font_size, bold=bold)
            if shade:
                tcPr = cell._tc.get_or_add_tcPr()
                shd = OxmlElement("w:shd")
                shd.set(qn("w:val"), "clear")
                shd.set(qn("w:color"), "auto")
                shd.set(qn("w:fill"), "D9D9D9")
                tcPr.insert_element_before(
                    shd, "w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText", "w:vAlign", "w:hideMark"
                )

        cell_idx = [0]
        # header row
        hdr = table.rows[0]
        trPr = hdr._tr.get_or_add_trPr()
        cs = OxmlElement("w:cantSplit")
        trPr.append(cs)
        th = OxmlElement("w:tblHeader")
        trPr.append(th)
        for i, htext in enumerate(headers):
            cell_idx[0] = i
            fill_cell(hdr.cells[i], htext, "center", True, True)

        for r_i, row_data in enumerate(rows):
            row = table.rows[r_i + 1]
            trPr = row._tr.get_or_add_trPr()
            cs = OxmlElement("w:cantSplit")
            trPr.append(cs)
            for i, val in enumerate(row_data):
                cell_idx[0] = i
                fill_cell(row.cells[i], str(val), aligns[i], False, False)

    # ---------------- Abstract ----------------
    h1("摘要")
    body(
        "针对开源目标检测项目 Ultralytics YOLO 只提供检测框与跟踪结果、缺少交通语义指标的问题，本文在其 YOLO11n 与 ByteTrack 之上实现 TrafficLens 多车道车流量与拥堵分析系统。"
        "系统支持可配置车道多边形与双断面双向去重计数、基于单应矩阵的地面测速、密度与速度加权拥堵指数、超速与逆行告警，并输出标注视频、离线交互看板、CSV/JSON 数据以及 Flask Web 工作台。"
        "在公开六车道高速视频上，系统计得 9 辆过线车辆，与人工复核的总数、车型、方向和断面一致；CPU 上完整处理 538 帧耗时 53.665 s，处理帧率 10.03 FPS。"
        "合成轨迹实验在 1.5 px 与 3.0 px 像素噪声下的平均测速 MAPE 分别为 2.19% 与 4.60%，参数扫描中 6 组配置计数均为 9 辆。实验也表明单目测速受标定假设与检测框抖动影响，误报抑制和真实场景验证仍需加强。"
    )
    p = doc.add_paragraph(style="Normal")
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    set_first_line_chars(p, 200, 480)
    fmt_run(p.add_run("关键词："), size=12, bold=True)
    fmt_run(p.add_run("目标检测；多目标跟踪；YOLO11；ByteTrack；车流量统计；拥堵分析"), size=12)

    # ---------------- 1 ----------------
    h1("1 实验目的与任务")
    h2("1.1 技术方向与选型")
    body(
        "本实践选择计算机视觉中的目标检测与多目标跟踪方向。上游开源项目采用 Ultralytics YOLO（https://github.com/ultralytics/ultralytics），其 YOLO11 系列在检测精度与 CPU 推理速度之间较为均衡，官方文档完整给出了训练、推理与跟踪接口[1][2]。"
        "示例硬件为无独立 NVIDIA GPU 的 Windows 主机，因此选用参数量最小的 YOLO11n 权重并开启 ByteTrack[3]，在 4K 高速视频缩放到 1280×720 后仍可达到约 10 FPS 的完整分析速度。"
    )
    body(
        "直接运行官方示例只能得到带框和 ID 的检测结果，距离交通分析还需要解决车道归属、断面去重、速度估计、拥堵度量和异常告警等问题。本实验的目标是在不改动上游源码的前提下，将 Ultralytics 作为感知底座，自主设计并实现一个具有实际功能的小型交通分析应用 TrafficLens。"
    )
    h2("1.2 功能扩展目标")
    body(
        "围绕“把一段道路视频变成可解释的交通指标”这一目标，本系统在原始检测与跟踪输出之上增加分析层、展示层和交互层。扩展功能与原项目能力的对照如表1所示。"
    )
    add_table(
        "表1  TrafficLens 相对 Ultralytics 原项目的功能扩展",
        ["能力维度", "原项目能力与本系统扩展"],
        [
            ["车辆检测与跟踪", "原项目提供 YOLO11 检测、ByteTrack 跟踪与可视化；本系统直接复用 model.track 输出，不修改上游代码。"],
            ["车道归属", "原项目无交通区域语义；本系统用包围盒底边中点作为接地点，以射线法判定车辆所属车道多边形。"],
            ["断面计数", "原项目仅有简单过线示例；本系统支持 6 条车道、LA/RB 双虚拟断面、Toward/Away 双向计数，并按（track_id, line_id）去重。"],
            ["速度估计", "原项目无测速能力；本系统由 4 点单应矩阵映射到地面，按 0.8 s 时间窗位移与时间差估计车速，并做 EMA 平滑与跳变剔除。"],
            ["拥堵分析", "原项目无交通状态指标；本系统按车道容量与区域均速计算 0–100 拥堵指数，划分畅通、缓行、拥堵三级并统计时长。"],
            ["规则告警", "原项目无业务规则；本系统实现分车道限速的超速告警与逆行方向告警，带近端门限与连续帧确认。"],
            ["结果与交互", "原项目输出检测视频或图片；本系统输出 H.264 标注视频、自包含离线 HTML 看板、events.csv、frames.csv、summary.json 与 Flask Web 工作台。"],
        ],
        widths=[3.4, 12.6],
        aligns=["center", "left"],
    )
    body(
        "其中，计数、测速、拥堵与告警的规则全部由 YAML 场景配置驱动，替换配置即可迁移到其他固定机位道路视频；Web 工作台则提供不写代码的上传视频分析入口。"
    )

    # ---------------- 2 ----------------
    h1("2 开源项目文档阅读与环境配置")
    h2("2.1 Ultralytics 关键机制")
    body(
        "通过阅读 Ultralytics 仓库文档中的 Predict、Track 模式说明与配置参考[1][2]，本实验确认了以下接口行为：调用 model.track(source=..., stream=True, persist=True, tracker='bytetrack.yaml') 时，模型在每一帧完成检测后把检测框交给跟踪器，返回的 Results.boxes 中除 xyxy、cls、conf 外还包含稳定的 track id；persist=True 让跟踪器状态跨帧保留，stream=True 以生成器方式逐帧产出结果，避免把整段视频载入内存。"
    )
    body(
        "车辆类别对应 COCO 数据集中的 car（2）、motorcycle（3）、bus（5）与 truck（7），可通过 classes 参数只保留这四类，减少无关目标对跟踪器的干扰。ByteTrack 的核心思想是同时利用高分与低分检测框进行数据关联[3]，因此在不同分辨率下 track id 的分配可能变化，这一特性直接影响后续按 ID 去重与告警口径，实验部分对此做了对照分析。"
    )
    body(
        "模型输入尺寸 imgsz 会先对原始帧做等比缩放与 letterbox 填充；本系统将 3840×2160 源视频统一缩放到 1280×720 作为场景坐标系，再以 imgsz 960 送入网络。检测框坐标位于 1280×720 处理坐标系，车道多边形、计数线与单应矩阵也定义在同一坐标系中，从而避免坐标换算歧义。"
    )
    h2("2.2 环境配置与问题处理")
    body(
        "实验主机为 Windows 11、Intel i5-12500（6 核 12 线程）、7.7 GB 内存、无独立 GPU。系统默认全局 Python 3.13.16 在安装 PyTorch 时因长路径问题失败，随后创建独立虚拟环境 D:\\tlvenv 并先安装 CPU 版 torch 与 torchvision，再安装 requirements.txt 中的其余依赖，环境配置成功。本机未预装系统 FFmpeg，视频转码改用 imageio-ffmpeg 随包提供的二进制文件。主要版本如表2所示。"
    )
    add_table(
        "表2  实验环境与关键依赖版本",
        ["项目", "配置或版本"],
        [
            ["操作系统与硬件", "Windows 11；Intel i5-12500（6 核 12 线程）；7.7 GB 内存；无 NVIDIA GPU"],
            ["Python 与虚拟环境", "Python 3.13.16；独立虚拟环境 D:\\tlvenv"],
            ["深度学习框架", "torch 2.16.0+cpu；torchvision 0.29.2+cpu；ultralytics 8.4.254"],
            ["视觉与视频处理", "opencv-python 5.1.0.95；numpy 2.5.5；imageio-ffmpeg 0.8.2"],
            ["跟踪与配置", "lap 0.5.14；PyYAML 6.0.5"],
            ["Web 与测试", "Flask 3.1.3；pytest 9.2.0；python-docx 1.2.0"],
            ["模型与示例数据", "yolo11n.pt（约 5.6 MB，COCO 预训练权重）；vehicles.mp4（3840×2160、25 fps、538 帧、21.52 s，来源 Roboflow Supervision 公开示例[4]）"],
        ],
        widths=[3.4, 12.6],
        aligns=["center", "left"],
    )
    body(
        "素材下载脚本 tools/download_assets.py 负责获取权重与示例视频，并校验文件大小。运行 tools/inspect_video.py 核对视频为 3840×2160、25 fps、538 帧后，先运行 Ultralytics 原始跟踪示例确认检测框、类别与 track id 正常输出，再进入扩展开发。依赖清单记录在 requirements.txt 与 pyproject.toml 中，模型权重与视频不提交到 Git 仓库，按 README 说明下载即可复现。"
    )

    # ---------------- 3 ----------------
    h1("3 系统设计")
    h2("3.1 总体架构")
    body(
        "系统采用分层结构，如图1所示。输入为道路视频与 YAML 场景配置；上游复用 Ultralytics YOLO11n 检测器与 ByteTrack 跟踪器，输出每一帧的车辆框、类别、置信度与 track id；中间的分析层由 TrafficLens 实现，包括多车道归属、双断面双向计数、单应映射测速、拥堵指数和规则告警；输出层同时生成标注视频、离线 HTML 看板、结构化数据文件与 Flask Web 工作台。"
    )
    add_figure(IMG / "architecture.png", 15.4, "图1  TrafficLens 系统架构与数据流")
    h2("3.2 场景配置与几何模型")
    body(
        "场景文件 configs/highway_1280.yaml 定义处理坐标系 1280×720、6 个车道多边形、2 条虚拟断面、正方向语义、单应标定与全部分析参数。左侧三条车道 L1、L2、L3 允许 Toward 方向，右侧三条车道 R1、R2、R3 允许 Away 方向，车道限速分别为 85、95、100 km/h 与 100、95、85 km/h，每条车道容量设为 2 辆，总容量 12 辆。"
    )
    body(
        "对每个检测框，系统取底边中点（(x1+x3)/2, y3）作为车辆接地点，即 anchor。判断车道时使用射线法计算 anchor 是否位于车道多边形内部；判断过线时计算 anchor 相对虚拟断面有向线段的两侧符号。断面 LA 从 (160, 560) 指向 (602, 560)，Toward 方向穿过为正；断面 RB 从 (689, 520) 指向 (1158, 520)，Away 方向穿过为负。"
    )
    body(
        "为了避免 anchor 恰好落在计数线上导致漏计，系统为每个 track 记录最近一次落在非零侧的位置：当前帧落在线上时不立即判定，若下一帧离线且当前侧与历史记录侧相反，则按上一帧位置计一次过线；若车辆停线后沿原路退回，则不计数。该边界逻辑由单独的单元测试覆盖。"
    )
    body(
        "测速使用人工给定的 4 点单应矩阵，图像点 (398, 300)、(583, 300)、(596, 560)、(154, 560) 依次对应世界坐标 (0, 0)、(10.8, 0)、(10.8, 90)、(0, 90)，即假设路面宽 10.8 m、纵向标定长度 90 m。通过 cv2.findHomography 求解图像到地面的单应矩阵后，把 anchor 映射为地面坐标；在 0.8 s 时间窗内取首尾位移除以时间差得到瞬时速度，更新间隔不小于 0.25 s，并用系数 0.45 的指数滑动平均平滑，剔除超过 1.5 倍最大速度（160 km/h）的跳变后截断。"
    )
    h2("3.3 指标口径与告警规则")
    body(
        "过线总数按（track_id, line_id）去重，同一车辆跨过不同断面分别计数，总数为各断面过线之和。小时流量按片段时长折算：flow = 过线数 / 片段秒数 × 3600，本系统仅将其作为短片段演示口径，不代表长期观测流量。"
    )
    body(
        "拥堵指数综合区域车辆密度与速度相对自由流速度的亏损，取值范围 0–100，计算方式为：index = 100 × [0.55 × min(1, N/C) + 0.45 × (1 − min(1, v/vf))]，其中 N 为区域内车辆数，C 为总容量，v 为区域内平均车速，vf 为自由流速度 80 km/h；当区域没有速度样本时仅使用密度项。指数低于 0.30 为 Free（畅通），0.30 至 0.60 为 Slow（缓行），不低于 0.60 为 Congested（拥堵）。逐帧计算后统计均值、峰值、峰值时刻与各状态持续时长。"
    )
    body(
        "告警包含超速与逆行两类。超速判定要求 anchor 位于画面下半部（y ≥ 0.5 × 画高），当前平滑速度超过“车道限速 + 10 km/h”且连续保持 4 帧，同一 track 只上报一次；该门限用于抑制远处目标因透视放大产生的速度抖动。逆行判定在车辆过线时检查其方向是否在所在车道的允许方向集合内，不在集合内即产生告警。"
    )
    h2("3.4 Web 工作台设计")
    body(
        "为降低使用门槛，系统提供 Flask Web 工作台，界面如图2所示。首页包含示例场景与上传视频两个页签：示例场景展示预先完成的六车道分析摘要（9 辆、平均车速 61.8 km/h、峰值拥堵 43.1），并可打开完整看板与标注视频；上传页签支持拖拽或选择 MP4、MOV、AVI、MKV、WEBM 文件，可调检测置信度（默认 0.35）、计数线高度（默认 58%）和区域容量（默认 12）。"
    )
    add_figure(IMG / "web_home.png", 14.6, "图2  TrafficLens Flask Web 工作台首页")
    body(
        "上传任务采用通用双区预设：以一条水平线把画面分为上下两个区域，按 Down 与 Up 方向计数；由于缺少相机标定，该预设关闭测速，只计算计数、方向、在区车辆与密度型拥堵指数。后端为每个任务创建记录并启动后台线程，依次经历加载模型、检测跟踪、生成报告三个状态，前端轮询任务接口更新进度，完成后展示指标并提供看板、视频、CSV 与 JSON 链接。接口包括 /healthz、/api/demo、/api/analyze、/api/jobs/<id> 与 /results/<job_id>/<filename>，文件访问路径经过安全校验，上传大小上限为 300 MB。"
    )

    # ---------------- 4 ----------------
    h1("4 系统实现")
    h2("4.1 模块划分")
    body(
        "源码位于 src/trafficlens 包内，按职责划分为配置、几何、分析、渲染、报告、流水线、Web 与命令行八个模块。config.py 负责 YAML 解析、参数校验、分辨率缩放与 Web 自动双区预设；geometry.py 提供 anchor 计算、点在多边形、线段侧向、过线判定与单应映射；analytics.py 以 FlowAnalyzer 维护每条轨迹的状态并输出逐帧行、事件与汇总；overlay.py 负责 OpenCV 半透明车道、虚线断面、检测框、轨迹 ID、速度与 HUD 的绘制。"
    )
    body(
        "report.py 生成单文件离线 HTML 看板，包含关键指标卡、内嵌视频、SVG 时序图、分车道表、车型环图、可筛选事件表与参数快照；点击事件行可跳转到视频对应时刻。pipeline.py 串联视频读取、缩放、推理跟踪、分析、渲染、转码与落盘，并记录推理与叠加耗时。web.py 与 web_assets/index.html 实现 Flask 服务和深色响应式前端，全部样式与脚本内联，不依赖外部 CDN。cli.py 提供 trafficlens analyze（别名 run）与 trafficlens web 两个子命令。"
    )
    h2("4.2 运行流程与验证")
    body(
        "完整分析通过一条命令启动："
    )
    code_line("trafficlens analyze --video assets/vehicles.mp4 --config configs/highway_1280.yaml \\")
    code_line("  --weights assets/yolo11n.pt --output outputs/demo --imgsz 960 --conf 0.35 --device cpu")
    body(
        "程序先读取 538 帧视频并缩放到 1280×720，逐帧调用 YOLO11n 与 ByteTrack，再执行几何与指标分析，同时渲染 1280×720 标注帧；OpenCV 写出的 mp4v 临时文件由 imageio-ffmpeg 转为 H.264 并启用 faststart，便于浏览器直接播放。输出目录包含 annotated.mp4、poster.jpg、dashboard.html、events.csv、frames.csv 与 summary.json，分别对应演示视频、封面、交互看板、事件流水、逐帧统计与完整汇总。传入 --no-video 可只计算不渲染，--stride N 可跳帧加速，--max-frames N 可用于调试。"
    )
    body(
        "测试方面，tests 目录覆盖几何判定、过线去重、停在线上再退回不计数、速度平滑与跳变剔除、拥堵分级、超速门限、配置解析、CSV 输出、看板转义与无外链、Flask 接口和 CLI 行为，共 60 项 pytest 用例全部通过。Web 端到端冒烟测试使用 40 帧、1.6 s 的测试片段经 /api/analyze 提交任务，状态由加载模型、处理中变为已完成，计得 1 辆 car、方向 Up，峰值拥堵 25.0，告警 0；结果页 dashboard.html、annotated.mp4 与 events.csv 均返回 HTTP 200，视频 MIME 类型为 video/mp4。"
    )

    # ---------------- 5 ----------------
    h1("5 实验结果与分析")
    h2("5.1 最终演示结果")
    body(
        "最终演示使用 imgsz=960、conf=0.35、stride=1、CPU 推理并开启视频渲染。538 帧共耗时 53.665 s，处理帧率 10.03 FPS，纯推理帧率 20.47 FPS，平均每帧耗时 79.11 ms，其中推理 48.85 ms、标注叠加 11.34 ms。核心指标如表3所示。"
    )
    add_table(
        "表3  最终演示运行结果汇总",
        ["指标", "结果"],
        [
            ["过线总量", "9 辆（car 7、truck 2）"],
            ["方向分布", "Toward 7、Away 2"],
            ["断面分布", "LA 7、RB 2"],
            ["折合小时流量", "1505.6 vph（按 21.52 s 片段折算）"],
            ["在区车辆", "均值 3.35 辆，峰值 7 辆"],
            ["车速统计", "全程均值 61.8 km/h，最高 83.4 km/h，P95 78.7 km/h；过线时刻均值 83.1 km/h（9 个样本）"],
            ["拥堵指数", "均值 25.7，峰值 43.1（6.12 s，Slow 缓行）"],
            ["状态时长", "Free 14.84 s，Slow 6.68 s，Congested 0 s"],
            ["告警", "超速 1 次（15.80 s，R3 车辆 109.4 km/h > 85+10 km/h），逆行 0 次"],
            ["处理性能", "538 帧 53.665 s；处理 10.03 FPS；推理 20.47 FPS；平均帧耗时 79.11 ms"],
            ["事件总数", "10 条（9 条过线、1 条超速告警）"],
        ],
        widths=[3.8, 12.2],
        aligns=["center", "left"],
    )
    body(
        "离线交互看板的整页截图如图3所示，顶部汇总过线数、平均车速与峰值拥堵等指标，中部嵌入标注视频与时序曲线，下部给出分车道统计、车型环图、事件流水和参数配置。图4为最终演示视频 1.64 s 处的标注帧，可见车道半透明区域、LA/RB 虚线断面、检测框及 ID、实时 HUD；HUD 在 20.48 s 显示已计数 8 辆，20.52 s 变为 9 辆，与事件表记录的末次过线时刻一致。"
    )
    add_figure(IMG / "dashboard_full.png", 11.0, "图3  离线交互看板整页截图")
    add_figure(IMG / "demo_poster.jpg", 14.2, "图4  最终演示视频标注帧（1.64 s）")
    body(
        "分车道统计如表4所示。左向三条车道共过线 7 辆，右向仅 R3 过线 2 辆，R1 与 R2 无车辆穿越 RB 断面；L2 过线最多（3 辆），L1 与 L2 因包含货车，平均车速低于以小汽车为主的 L3 与 R3。"
    )
    add_table(
        "表4  分车道统计结果",
        ["车道", "方向", "限速 (km/h)", "过线 (辆)", "车型构成", "均速 (km/h)", "在区峰值 (辆)"],
        [
            ["L1 左侧外侧", "Toward", "85", "2", "truck 1、car 1", "56.7", "1"],
            ["L2 左侧中间", "Toward", "95", "3", "car 2、truck 1", "55.0", "3"],
            ["L3 左侧内侧", "Toward", "100", "2", "car 2", "68.8", "3"],
            ["R1 右侧内侧", "Away", "100", "0", "—", "—", "0"],
            ["R2 右侧中间", "Away", "95", "0", "—", "—", "0"],
            ["R3 右侧外侧", "Away", "85", "2", "car 2", "70.9", "2"],
        ],
        widths=[3.1, 1.8, 1.8, 1.6, 3.1, 2.4, 2.2],
        aligns=["center", "center", "center", "center", "left", "center", "center"],
    )
    h2("5.2 人工复核对照")
    body(
        "为验证计数结果，本实验对视频按关键时段密集抽帧，逐辆确认过线时刻区间、车型、方向与断面，形成人工真值文件 experiments/ground_truth.json。人工记录总数 9 辆、car 7、truck 2、Toward 7、Away 2、LA 7、RB 2，与系统输出完全一致。9 次过线事件的逐项对照如表5所示。"
    )
    add_table(
        "表5  过线事件与人工复核对照",
        ["序号", "系统时刻 (s)", "车道", "断面 / 方向", "车型", "车速 (km/h)", "人工时间区间 (s)", "核对结论"],
        [
            ["1", "1.32", "L3", "LA / Toward", "car", "94.1", "1.2–1.7", "一致"],
            ["2", "1.52", "L1", "LA / Toward", "truck", "61.8", "1.1–1.6", "一致"],
            ["3", "1.68", "L3", "LA / Toward", "car", "92.3", "1.4–2.0", "一致"],
            ["4", "2.32", "R3", "RB / Away", "car", "92.8", "2.0–2.6", "一致"],
            ["5", "9.44", "L2", "LA / Toward", "car", "85.2", "9.0–9.6", "一致"],
            ["6", "14.96", "L1", "LA / Toward", "car", "80.6", "14.4–15.2", "一致"],
            ["7", "16.08", "R3", "RB / Away", "car", "109.1", "15.8–16.3", "一致"],
            ["8", "18.00", "L2", "LA / Toward", "truck", "61.4", "17.7–18.4", "车道归属差异"],
            ["9", "20.52", "L2", "LA / Toward", "car", "70.3", "20.2–20.8", "一致"],
        ],
        widths=[1.0, 2.0, 1.4, 2.8, 1.5, 1.9, 2.9, 2.5],
        aligns=["center", "center", "center", "center", "center", "center", "center", "center"],
    )
    body(
        "9 个事件的系统时刻均落入人工目测区间，人工目测误差约 ±0.3 s。唯一差异出现在 18.00 s 的白色厢式货车：车身骑在 L1 与 L2 的分界线上，系统取接地点判定为 L2，人工按车身主体记为 L1。该差异不影响总数、车型与方向。视频 0 s 时右侧已有一辆灰色 SUV 位于 RB 断面上方，之后未再次穿越断面，人工与系统均未将其计入。表5中的车速为算法估计值，本片段没有雷达或线圈等独立测速真值，因此速度仅作算法输出记录，不用于评价真实测速精度。"
    )
    h2("5.3 合成轨迹测速实验")
    body(
        "为单独验证测速实现与检测框定位噪声的影响，实验使用同一单应矩阵反投影生成 25 帧/秒的匀速直线轨迹，覆盖 40、60、80、100、120 km/h 五种真值速度与 0、1.5、3.0 px 三档像素噪声，共 15 组。每组输入单个车道中心线目标的理想检测框，走完整 FlowAnalyzer 链路。零噪声时 15 组的估计均值均等于真值，MAE 与 MAPE 均为 0，每组产生 1 次过线且归属 L2。含噪结果如图5与表6所示。"
    )
    add_figure(IMG / "speed_validation.png", 14.6, "图5  合成轨迹测速的平均绝对误差")
    add_table(
        "表6  合成轨迹测速实验结果（速度单位 km/h，误差单位 km/h）",
        ["真值", "均值 0 px", "均值 1.5 px", "均值 3 px", "MAE 1.5 px", "MAE 3 px", "MAPE 1.5 px", "MAPE 3 px"],
        [
            ["40", "40.00", "40.05", "40.31", "1.53", "2.81", "3.81%", "7.03%"],
            ["60", "60.00", "59.89", "60.02", "1.49", "3.15", "2.48%", "5.24%"],
            ["80", "80.00", "79.85", "80.30", "1.51", "3.20", "1.88%", "4.00%"],
            ["100", "100.00", "100.04", "99.45", "1.67", "3.59", "1.67%", "3.59%"],
            ["120", "120.00", "119.85", "120.10", "1.34", "3.77", "1.12%", "3.14%"],
        ],
        widths=[1.6, 2.0, 2.3, 2.0, 2.2, 2.0, 2.2, 2.1],
        aligns=["center"] * 8,
    )
    body(
        "1.5 px 噪声下 5 组平均 MAPE 为 2.19%（单组 1.12%–3.81%），3.0 px 噪声下平均 MAPE 为 4.60%（单组 3.14%–7.03%）。各噪声档位的均值与真值偏差均在 ±0.55 km/h 以内，没有明显系统偏差，误差以检测框抖动带来的随机方差为主；过线时刻也基本稳定（40 km/h 约 7.6–7.7 s，60 km/h 为 5.12 s，80 km/h 为 3.84 s，100 km/h 约 3.04–3.08 s，120 km/h 为 2.56 s）。120 km/h 组在三种噪声下各触发 1 次超速告警，原因是 L2 限速 95 km/h 加 10 km/h 容差等于 105 km/h，车辆在近端区域持续高于阈值；其余速度组告警数均为 0。该实验未模拟遮挡、换道与 ID 切换，仅用于验证算法实现。"
    )
    h2("5.4 输入尺寸与置信度参数扫描")
    body(
        "为评估检测参数对计数与性能的影响，实验在 480、640、960 三种输入尺寸与 0.15、0.25、0.35、0.50 四种置信度上选取 6 组配置运行完整分析链路，关闭视频渲染。结果如图6与表7所示。"
    )
    add_figure(IMG / "param_sweep.png", 15.2, "图6  输入尺寸与置信度阈值参数扫描结果")
    add_table(
        "表7  参数扫描结果（均速 / 最高车速单位 km/h）",
        ["配置", "计数", "均速 / 最高车速", "峰值拥堵", "超速 / 逆行", "耗时 (s)", "处理 FPS"],
        [
            ["480 / 0.35", "9/9", "68.8 / 92.7", "34.2（Slow）", "2 / 0", "29.637", "18.15"],
            ["640 / 0.15", "9/9", "63.0 / 96.6", "43.6（Slow）", "2 / 0", "34.553", "15.57"],
            ["640 / 0.25", "9/9", "64.0 / 96.6", "42.8（Slow）", "2 / 0", "34.332", "15.67"],
            ["640 / 0.35", "9/9", "65.6 / 96.9", "34.0（Slow）", "2 / 0", "34.260", "15.70"],
            ["640 / 0.50", "9/9", "69.4 / 92.8", "33.7（Slow）", "1 / 0", "33.792", "15.92"],
            ["960 / 0.35", "9/9", "61.8 / 83.4", "43.1（Slow）", "1 / 0", "45.248", "11.89"],
        ],
        widths=[2.6, 1.4, 3.2, 2.7, 2.3, 2.0, 1.8],
        aligns=["center"] * 7,
    )
    body(
        "6 组配置全部计得 9 辆，车型均为 car 7、truck 2，方向均为 Toward 7、Away 2，说明当前片段上计数结果对输入尺寸 480–960 与置信度 0.15–0.50 不敏感。性能方面，480 配置处理帧率 18.15 FPS，约为 960 配置 11.89 FPS 的 1.53 倍；640 配置推理帧率约 36.2–37.1 FPS，处于速度与分辨率的折中位置。"
    )
    body(
        "速度与告警则表现出明显敏感性。6 组平均车速在 61.8–69.4 km/h 之间波动，最高车速在 83.4–96.9 km/h 之间波动，说明单目测速对检测框抖动与输入分辨率较敏感。超速告警方面，480（conf=0.35）在 1.48 s 产生 123.6 km/h 告警，640 在 conf=0.15、0.25、0.35 时于 0.96 s 产生 143.4–143.7 km/h 告警，这些早段告警来自左向 L3 远处车辆；随后 15.8 s 处还有 1 次 R3 车辆告警（111.8 km/h）。当 640 的置信度提高到 0.50，或输入提高到 960（最终演示配置），早段误报消失，只保留 15.8 s 的 R3 告警（111.8 或 109.4 km/h）。峰值拥堵在 6 组中均为 Slow（缓行），未出现 Congested。"
    )
    h2("5.5 性能分析")
    body(
        "在相同 960 输入与 conf=0.35 配置下，关闭渲染的参数扫描运行耗时 45.248 s，处理帧率 11.89 FPS，纯推理帧率 20.75 FPS，平均帧耗时 62.83 ms，其中推理 48.21 ms；开启渲染的最终演示耗时 53.665 s，处理帧率 10.03 FPS，平均帧耗时 79.11 ms，叠加渲染平均 11.34 ms/帧并包含 H.264 转码开销。可见主要耗时来自 CPU 推理，渲染与编码约占额外 15%–18% 的总时间。在 640 输入下，关闭渲染即可达到 15.6–15.9 FPS，若只做统计分析且对远景区误报要求不高，可作为更快的选择；若需要更稳定的速度序列与告警，960 输入更合适。"
    )

    # ---------------- 6 ----------------
    h1("6 误差案例与局限")
    body(
        "车道边界骑线是计数类系统常见的归属歧义。18.00 s 的白色厢式货车车身跨越 L1 与 L2 边线，单个 anchor 接地点落入 L2，系统记为 L2，人工按车身主体记为 L1。该案例不影响总计数、车型与方向，但说明单点归属对大型车骑线不够稳健，后续可结合检测框底边与相邻多边形的重叠比例进行投票。"
    )
    body(
        "远景区速度误报是另一类典型问题。640 输入、conf≤0.35 时 0.96 s 处出现 143.7 km/h 告警，而画面中车流速度明显低于该值。原因在于单应映射在画面上方（远处）每像素对应更大的地面距离，检测框底边几像素的上下抖动会被放大为很大的速度变化。系统通过 y ≥ 0.5H 近端门限、EMA 平滑、连续 4 帧确认和每轨迹仅报一次进行抑制，但参数扫描证明该启发式不能完全消除误报，提高输入尺寸与置信度可缓解。"
    )
    body(
        "速度绝对值的标定依赖必须明确说明。所有速度由人工给定的 4 点单应矩阵与 10.8 m × 90 m 世界坐标决定，其中纵向 90 m 是基于画面作出的假设标定；若把纵向长度改为 35 m，速度数值会按 35/90 等比例缩小。开发早期使用 35 m 标定时就观察到车速尺度整体偏小，改为 90 m 后速度量级才与视觉感受接近。真实部署应使用路面已知长度标线或标定板现场标定，并以雷达或线圈数据作为独立真值评估精度。"
    )
    body(
        "实验样本规模有限。测试片段仅 21.52 s、9 辆过线车辆，未覆盖夜间、雨雾、拥堵、遮挡、换道和混合车型等情况；参数扫描只考察了 imgsz 与 conf 两个维度，结论不能直接外推到其他相机机位与视频。车型直接来自 COCO 预训练模型，未针对交通监控俯视或远景视角微调，片段中也未出现 bus 与 motorcycle 样本，这两类的计数与分类表现未得到验证。"
    )
    body(
        "Web 工作台的定位是通用上传演示，而非六车道标定工具。上传预设只有一条水平计数线并关闭测速，拥堵指数退化为密度项，因此与六车道示例的指标口径不同；后台任务采用内存队列与磁盘结果重载，不支持任务取消与并发限流，大视频在 CPU 上耗时较长。此外，系统仅在 CPU 环境完成测试，未验证 CUDA 与 GPU 路径；轨迹 ID 在不同分辨率与置信度下会变化，实验比较只使用聚合指标，不比较具体 ID。"
    )

    # ---------------- 7 ----------------
    h1("7 结论")
    body(
        "本实验在 Ultralytics YOLO11n 与 ByteTrack 开源项目基础上完成了 TrafficLens 多车道车流量与拥堵分析系统，实现了可配置车道归属、双断面双向去重计数、单应映射测速、拥堵指数、超速与逆行告警，以及标注视频、离线交互看板、CSV/JSON 数据和 Flask Web 工作台等扩展功能。最终演示在 538 帧六车道高速视频上计得 9 辆过线车辆，总数、车型、方向与断面均与人工复核一致；60 项单元测试通过，Web 上传分析链路端到端可用。"
    )
    body(
        "实验结果同时给出了清楚的适用边界：计数在当前片段与参数范围内表现稳定，但单目测速依赖假设标定且对检测框抖动敏感；远景区超速误报在低分辨率或低置信度下仍会出现；骑线车辆存在相邻车道归属差异。这说明视觉检测输出需要经过合理的几何约束、时序滤波与参数验证，才能转化为可信的交通指标。"
    )
    body(
        "后续工作可从三方面推进：使用现场标定与独立测速真值建立可信速度评估；针对更多场景采集数据并微调车辆检测模型，改进大型车骑线归属；在 Web 端支持场景配置上传、任务取消与更完善的队列管理。项目源码、配置、测试与实验数据已整理至 GitHub 仓库 https://github.com/yyyqs1122/trafficlens，按 README 与 docs/RESULTS.md 可复现本文全部实验。"
    )

    # ---------------- References ----------------
    h1("参考文献")
    refs = [
        "[1] Ultralytics. Track Mode[EB/OL]. [2026-12-23]. https://docs.ultralytics.com/modes/track/.",
        "[2] Ultralytics. ultralytics/ultralytics: Ultralytics YOLO11, YOLOv8, YOLOv5 and YOLOv10[CP/OL]. [2026-12-23]. https://github.com/ultralytics/ultralytics.",
        "[3] ZHANG Y, SUN P, JIANG Y, et al. ByteTrack: Multi-Object Tracking by Associating Every Detection Box[EB/OL]. arXiv:2110.06864, 2021[2026-12-23]. https://arxiv.org/abs/2110.06864.",
        "[4] Roboflow. supervision: We write your reusable computer vision tools[CP/OL]. [2026-12-23]. https://github.com/roboflow/supervision.",
    ]
    for r in refs:
        p = doc.add_paragraph(style="Normal")
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.line_spacing = 1.25
        p.paragraph_format.left_indent = Cm(0.74)
        p.paragraph_format.first_line_indent = Cm(-0.74)
        fmt_run(p.add_run(r), size=10.5)

    return doc


def main() -> None:
    doc = build_document()
    doc.save(str(OUT))
    print(f"written: {OUT}")


if __name__ == "__main__":
    main()