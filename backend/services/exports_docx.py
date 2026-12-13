import io
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional

import docx
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from sqlalchemy.orm import Session

from backend.models import Athlete, Entry, Event, Heat, LaneAssignment, Meet, Official, Unit
from backend.schemas import format_event_full_name, parse_meet_config
from backend.services.scoring import (
    compute_medal_table,
    compute_team_standings,
    get_all_events_ranked_results,
    get_awards_list,
    get_event_ranked_results,
)

# Pure monochrome B&W laser-print palette (used everywhere except color certificates)
BW_BLACK = (0, 0, 0)
BW_MUTED = (95, 95, 95)
BW_HDR_FILL = "F0F0F0"
BW_SUB_FILL = "F7F7F7"
BW_BORDER_COLOR = "444444"
BW_BORDER_SZ = "4"  # 0.5pt hairline border — crisp on B&W laser printers


def _set_run_font(run, font_name="宋体", size_pt=10.5, bold=False, color_rgb=BW_BLACK):
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.bold = bold
    if color_rgb is not None:
        run.font.color.rgb = RGBColor(*color_rgb)
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:eastAsia"), font_name)
    rFonts.set(qn("w:ascii"), font_name)
    rFonts.set(qn("w:hAnsi"), font_name)


def _add_p(doc, text="", size_pt=10.5, bold=False, align=WD_ALIGN_PARAGRAPH.LEFT,
           space_before=0, space_after=4, font_name="宋体", color_rgb=BW_BLACK, line_spacing=None,
           keep_with_next=False):
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_before = Pt(space_before)
    p.paragraph_format.space_after = Pt(space_after)
    if keep_with_next:
        p.paragraph_format.keep_with_next = True
    if line_spacing:
        p.paragraph_format.line_spacing = line_spacing
    if text:
        run = p.add_run(text)
        _set_run_font(run, font_name=font_name, size_pt=size_pt, bold=bold, color_rgb=color_rgb)
    return p


def _add_bookmark(paragraph, bm_name: str, bm_id: int):
    """Insert valid OOXML bookmarkStart (after pPr if present) and bookmarkEnd inside paragraph."""
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(bm_id))
    start.set(qn("w:name"), bm_name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(bm_id))
    p_el = paragraph._p
    pPr = p_el.find(qn("w:pPr"))
    if pPr is not None:
        pPr.addnext(start)
    else:
        p_el.insert(0, start)
    p_el.append(end)


def _add_field_run(paragraph, field_instr: str, placeholder: str = "", font_name="宋体", size_pt=10.5, color_rgb=BW_BLACK):
    """Insert a live Word field (e.g. 'PAGE' or 'PAGEREF bm_stats')."""
    r_begin = paragraph.add_run()
    _set_run_font(r_begin, font_name=font_name, size_pt=size_pt, color_rgb=color_rgb)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    r_begin._r.append(fld_begin)

    r_instr = paragraph.add_run()
    _set_run_font(r_instr, font_name=font_name, size_pt=size_pt, color_rgb=color_rgb)
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {field_instr} "
    r_instr._r.append(instr)

    r_sep = paragraph.add_run()
    _set_run_font(r_sep, font_name=font_name, size_pt=size_pt, color_rgb=color_rgb)
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    r_sep._r.append(fld_sep)

    if placeholder:
        r_val = paragraph.add_run(placeholder)
        _set_run_font(r_val, font_name=font_name, size_pt=size_pt, color_rgb=color_rgb)

    r_end = paragraph.add_run()
    _set_run_font(r_end, font_name=font_name, size_pt=size_pt, color_rgb=color_rgb)
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    r_end._r.append(fld_end)


def _enable_update_fields_on_open(doc: docx.Document):
    """Ask Word/WPS to auto-refresh TOC/PAGEREF/PAGE fields upon opening."""
    settings = doc.settings.element
    if settings.find(qn("w:updateFields")) is None:
        upd = OxmlElement("w:updateFields")
        upd.set(qn("w:val"), "true")
        settings.append(upd)


def _configure_section_footer(section, show_page_num: bool = True, restart_page_at_1: bool = False):
    """Add crisp monochrome footer with centered page number only."""
    section.footer.is_linked_to_previous = False
    if restart_page_at_1:
        sectPr = section._sectPr
        pgNumType = sectPr.find(qn("w:pgNumType"))
        if pgNumType is None:
            pgNumType = OxmlElement("w:pgNumType")
            sectPr.append(pgNumType)
        pgNumType.set(qn("w:start"), "1")

    p = section.footer.paragraphs[0]
    p.text = ""
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(0)

    if show_page_num:
        r_left = p.add_run("- ")
        _set_run_font(r_left, font_name="宋体", size_pt=9.5, color_rgb=BW_BLACK)
        _add_field_run(p, "PAGE", placeholder="1", font_name="宋体", size_pt=9.5, color_rgb=BW_BLACK)
        r_right = p.add_run(" -")
        _set_run_font(r_right, font_name="宋体", size_pt=9.5, color_rgb=BW_BLACK)


def _set_table_borders(table, color=BW_BORDER_COLOR, sz=BW_BORDER_SZ, repeat_header=True):
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideV w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(borders)
    # Prevent mid-row page splits across all rows & repeat header row on multi-page tables
    for ri, row in enumerate(table.rows):
        trPr = row._tr.get_or_add_trPr()
        if trPr.find(qn("w:cantSplit")) is None:
            trPr.append(OxmlElement("w:cantSplit"))
        if ri == 0 and repeat_header and len(table.rows) > 1:
            if trPr.find(qn("w:tblHeader")) is None:
                trPr.append(OxmlElement("w:tblHeader"))
            for cell in row.cells:
                for p in cell.paragraphs:
                    p.paragraph_format.keep_with_next = True


def _set_fina_table_borders(table, repeat_header=True):
    """FINA / Singolym clean three-line table borders (top/header-bottom/bottom rules, no vertical clutter)."""
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="10" w:space="0" w:color="000000"/>'
        f'<w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'<w:bottom w:val="single" w:sz="10" w:space="0" w:color="000000"/>'
        f'<w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'<w:insideH w:val="single" w:sz="2" w:space="0" w:color="E0E0E0"/>'
        f'<w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(borders)
    for ri, row in enumerate(table.rows):
        trPr = row._tr.get_or_add_trPr()
        if trPr.find(qn("w:cantSplit")) is None:
            trPr.append(OxmlElement("w:cantSplit"))
        if ri == 0:
            if repeat_header and len(table.rows) > 1 and trPr.find(qn("w:tblHeader")) is None:
                trPr.append(OxmlElement("w:tblHeader"))
            for cell in row.cells:
                tcPr = cell._tc.get_or_add_tcPr()
                tcBorders = parse_xml(
                    f'<w:tcBorders {nsdecls("w")}>'
                    f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
                    f'</w:tcBorders>'
                )
                tcPr.append(tcBorders)
                for p in cell.paragraphs:
                    p.paragraph_format.keep_with_next = True


def _set_borderless_table(table):
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'<w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'<w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'<w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'<w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'<w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(borders)


def _add_reference_event_result_block(
    doc: docx.Document,
    meet: Meet,
    data: Dict[str, Any],
    use_short: bool = False,
    compact: bool = False,
):
    """
    Render one event's metadata header & FINA-style three-line results table matching the reference image:
      - Row 1 header: Left '第X场，第Y项' (no date/start_time!), Right 'YYYY-MM-DD'
      - Row 2 header: Left '项目全称', Center '赛次', Right '场馆'
      - Columns: 名次 | 组/道 | 单位 | 运动员 | [R.T.] | [50M..] | 成绩 | [落后] | [得分] | [备注] (NO 组排名!)
    """
    pool_tag = "（25米短池）" if meet.pool_length == 25 else ""
    sess_short = data.get("session_short") or ""
    left_top = "，".join(x for x in (sess_short, f"第{data['event_no']}项") if x)
    right_top = data.get("session_date") or ""
    right_bot = f"{data.get('venue') or meet.venue or ''}{pool_tag}"

    hdr_tbl = doc.add_table(rows=2, cols=3)
    hdr_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_borderless_table(hdr_tbl)
    hdr_sz = 9.0 if compact else 9.5
    _fill_cell(hdr_tbl.rows[0].cells[0], left_top, size_pt=hdr_sz, bold=True, align=WD_ALIGN_PARAGRAPH.LEFT)
    _fill_cell(hdr_tbl.rows[0].cells[1], "", size_pt=hdr_sz, align=WD_ALIGN_PARAGRAPH.CENTER)
    _fill_cell(hdr_tbl.rows[0].cells[2], right_top, size_pt=hdr_sz, align=WD_ALIGN_PARAGRAPH.RIGHT)
    _fill_cell(hdr_tbl.rows[1].cells[0], data.get("full_name", ""), size_pt=hdr_sz, bold=True, align=WD_ALIGN_PARAGRAPH.LEFT)
    _fill_cell(hdr_tbl.rows[1].cells[1], data.get("round_type", ""), size_pt=hdr_sz, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
    _fill_cell(hdr_tbl.rows[1].cells[2], right_bot, size_pt=hdr_sz, align=WD_ALIGN_PARAGRAPH.RIGHT)
    for row in hdr_tbl.rows:
        for cell in row.cells:
            _set_cell_margins(cell, top=20, bottom=20, left=20, right=20)
            for p in cell.paragraphs:
                p.paragraph_format.keep_with_next = True

    show_rt = bool(data.get("enable_rt"))
    split_dists: List[int] = data.get("split_distances") or [] if data.get("enable_splits") else []
    show_splits = len(split_dists) > 0
    show_behind = bool(data.get("show_behind"))
    show_points = bool(data.get("has_points"))
    show_remarks = bool(data.get("has_remarks"))

    headers = ["名次", "组/道", "单位", "运动员"]
    if show_rt:
        headers.append("R.T.")
    if show_splits:
        headers.extend([f"{d}M" for d in split_dists])
    headers.append("成绩")
    if show_behind:
        headers.append("落后")
    if show_points:
        headers.append("得分")
    if show_remarks:
        headers.append("备注")

    items = data.get("items", [])
    tbl = doc.add_table(rows=len(items) + 1, cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_fina_table_borders(tbl)

    base_sz = 8.0 if (compact or len(split_dists) >= 4) else 9.0
    for ci, h in enumerate(headers):
        align = WD_ALIGN_PARAGRAPH.LEFT if h in ("单位", "运动员", "备注") else WD_ALIGN_PARAGRAPH.CENTER
        _fill_cell(tbl.rows[0].cells[ci], h, size_pt=base_sz, bold=True, align=align)
        _set_cell_margins(tbl.rows[0].cells[ci], top=45, bottom=45, left=45, right=45)

    for ri, it in enumerate(items, 1):
        row = tbl.rows[ri].cells
        col = 0
        rk_txt = f"{it['overall_rank']}(并)" if (it.get("overall_rank") and it.get("is_tied")) else (str(it["overall_rank"]) if it.get("overall_rank") else "")
        hl = f"{it['heat_no']}/{it['lane_no']}" if it.get("heat_no") else ""
        if it.get("is_relay_team"):
            unit_txt = it.get("name") or it.get("unit_name") or ""
            ath_txt = "、".join(m.get("name", "") for m in (it.get("relay_members") or []) if m.get("name"))
        else:
            unit_txt = (it.get("unit_short_name") or it.get("unit_name") or "") if use_short else (it.get("unit_name") or "")
            ath_txt = it.get("name") or ""

        _fill_cell(row[col], rk_txt, size_pt=base_sz, bold=bool(it.get("overall_rank") and it["overall_rank"] <= 3))
        col += 1
        _fill_cell(row[col], hl, size_pt=base_sz)
        col += 1
        _fill_cell(row[col], unit_txt, size_pt=base_sz, align=WD_ALIGN_PARAGRAPH.LEFT)
        col += 1
        _fill_cell(row[col], ath_txt, size_pt=base_sz, bold=True, align=WD_ALIGN_PARAGRAPH.LEFT)
        col += 1

        if show_rt:
            _fill_cell(row[col], it.get("reaction_time_str") or "", size_pt=base_sz)
            col += 1

        if show_splits:
            sp_map = {int(s["distance"]): s for s in (it.get("splits") or []) if s.get("distance")}
            for d in split_dists:
                sp = sp_map.get(d)
                cell = row[col]
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                _set_cell_margins(cell, top=35, bottom=35, left=35, right=35)
                p = cell.paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.space_before = Pt(0.5)
                p.paragraph_format.space_after = Pt(0.5)
                if sp:
                    r1 = p.add_run(sp.get("cum_str") or "")
                    _set_run_font(r1, font_name="宋体", size_pt=base_sz, color_rgb=BW_BLACK)
                    if sp.get("lap_str"):
                        p.add_run().add_break()
                        r2 = p.add_run(f"({sp['lap_str']})")
                        _set_run_font(r2, font_name="宋体", size_pt=max(7.0, base_sz - 0.8), color_rgb=BW_MUTED)
                col += 1

        _fill_cell(row[col], it.get("result_time_str") or "", size_pt=base_sz, bold=True)
        col += 1

        if show_behind:
            _fill_cell(row[col], it.get("behind_str") or "", size_pt=base_sz)
            col += 1
        if show_points:
            pts_s = f"{it['points']:g}" if it.get("points") else ""
            _fill_cell(row[col], pts_s, size_pt=base_sz)
            col += 1
        if show_remarks:
            _fill_cell(row[col], it.get("remark") or "", size_pt=base_sz, align=WD_ALIGN_PARAGRAPH.LEFT)
            col += 1


def _shade_cell(cell, fill_hex=BW_HDR_FILL):
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _set_cell_margins(cell, top=50, bottom=50, left=70, right=70):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = parse_xml(
        f'<w:tcMar {nsdecls("w")}>'
        f'<w:top w:w="{top}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/>'
        f'<w:right w:w="{right}" w:type="dxa"/>'
        f'</w:tcMar>'
    )
    tcPr.append(tcMar)


def _fill_cell(cell, text, size_pt=9.0, bold=False, align=WD_ALIGN_PARAGRAPH.CENTER,
               fill_hex=None, color_rgb=BW_BLACK, font_name="宋体"):
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    _set_cell_margins(cell)
    if fill_hex:
        _shade_cell(cell, fill_hex)
    p = cell.paragraphs[0]
    p.alignment = align
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(1)
    run = p.add_run(str(text) if text is not None else "")
    _set_run_font(run, font_name=font_name, size_pt=size_pt, bold=bold, color_rgb=color_rgb)


def _configure_a4_margins(section, top=2.0, bottom=2.0, left=1.7, right=1.7, landscape=False):
    if landscape:
        section.orientation = WD_ORIENT.LANDSCAPE
        section.page_width = Cm(29.7)
        section.page_height = Cm(21.0)
    else:
        section.orientation = WD_ORIENT.PORTRAIT
        section.page_width = Cm(21.0)
        section.page_height = Cm(29.7)
    section.top_margin = Cm(top)
    section.bottom_margin = Cm(bottom)
    section.left_margin = Cm(left)
    section.right_margin = Cm(right)


def _save_doc_bytes(doc: docx.Document) -> bytes:
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _unit_display(unit: Optional[Unit], use_short: bool = False) -> str:
    if not unit:
        return ""
    if use_short and unit.short_name:
        return unit.short_name
    return unit.name


def _split_cover_title(name: str) -> List[str]:
    """Split long meet titles into 2 balanced lines matching the 2025 SCUT cover."""
    s = (name or "").strip()
    if len(s) > 14:
        for suffix in ("游泳挑战赛", "游泳锦标赛", "游泳运动会", "游泳比赛", "水上运动会", "水运会"):
            if s.endswith(suffix) and len(s) > len(suffix) + 2:
                line1 = s[: -len(suffix)].strip()
                # Add space after leading 4-digit year if followed directly by '年' (matching 2025 cover)
                if len(line1) >= 5 and line1[:4].isdigit() and line1[4] == "年":
                    line1 = line1[:4] + " " + line1[4:]
                return [line1, suffix]
    return [s]


def export_program_docx(db: Session, meet: Meet) -> bytes:
    """
    Generate monochrome B&W laser-print-ready 《秩序册.docx》:
      - Section 0 (unnumbered): Cover strictly matching 2025 SCUT layout & margins + TOC with live PAGEREF numbers
      - Section 1 (numbered starting from page 1 with centered '- N -'):
        Regulations -> Officials (if any) -> Team Statistics -> Team Rosters -> Schedule -> Heat/Lane Start Lists
    """
    cfg = parse_meet_config(meet.config_json)
    use_short = bool(cfg.get("use_short_unit_name_in_heats", False))
    lane_count = max(3, min(10, int(meet.lane_count or 8)))
    admission = int(cfg.get("admission_count", 8))

    doc = docx.Document()
    _enable_update_fields_on_open(doc)
    sec0 = doc.sections[0]
    # Exact 2025 cover margins: T=2.54cm, B=2.54cm, L=1.82cm, R=1.82cm
    _configure_a4_margins(sec0, top=2.54, bottom=2.54, left=1.82, right=1.82)

    # ---- 1. COVER PAGE (strictly matching 2025 SCUT reference layout) ----
    if meet.cover_logo_path and Path(meet.cover_logo_path).exists():
        p_logo = _add_p(doc, align=WD_ALIGN_PARAGRAPH.CENTER, space_before=0, space_after=0, line_spacing=1.0)
        p_logo.add_run().add_picture(meet.cover_logo_path, width=Cm(13.78))
    else:
        _add_p(doc, "", space_before=36)

    title_lines = _split_cover_title(meet.name)
    p_title = _add_p(doc, align=WD_ALIGN_PARAGRAPH.CENTER, space_before=4, space_after=2, line_spacing=1.4)
    for ti, tline in enumerate(title_lines):
        if ti > 0:
            p_title.add_run().add_break()
        r_t = p_title.add_run(tline)
        _set_run_font(r_t, font_name="楷体", size_pt=26, bold=False, color_rgb=BW_BLACK)

    if meet.cover_image_path and Path(meet.cover_image_path).exists():
        p_art = _add_p(doc, align=WD_ALIGN_PARAGRAPH.CENTER, space_before=0, space_after=0, line_spacing=1.4)
        p_art.add_run().add_picture(meet.cover_image_path, height=Cm(9.97))
    else:
        _add_p(doc, "秩  序  册", size_pt=44, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER,
               space_before=55, space_after=65, font_name="楷体")

    # 1 blank spacer line + 5 left-aligned indented metadata lines (exact 2025 geometry: left_indent=3.56cm, 楷体 14pt, 1.73x)
    _add_p(doc, "", size_pt=14, space_before=0, space_after=0, font_name="楷体", line_spacing=1.73)

    pool_tag = "（25米短池）" if meet.pool_length == 25 else ""
    cover_meta_lines = []
    if meet.organizer:
        cover_meta_lines.append(f"主办单位：{meet.organizer}")
    if meet.undertaker:
        cover_meta_lines.append(f"承办单位：{meet.undertaker}")
    if meet.co_organizer:
        cover_meta_lines.append(f"协办单位：{meet.co_organizer}")
    if meet.date_display or meet.start_date:
        cover_meta_lines.append(f"竞赛时间：{meet.date_display or meet.start_date}")
    if meet.venue:
        cover_meta_lines.append(f"竞赛地点：{meet.venue}{pool_tag}")

    for meta_line in cover_meta_lines:
        pm = _add_p(doc, meta_line, size_pt=14, bold=False, align=WD_ALIGN_PARAGRAPH.LEFT,
                    space_before=0, space_after=0, font_name="楷体", color_rgb=BW_BLACK, line_spacing=1.73)
        pm.paragraph_format.left_indent = Cm(3.56)

    doc.add_page_break()

    # ---- 2. TABLE OF CONTENTS (matching 2025 clean dotted layout + live Word PAGEREF bookmarks) ----
    officials = db.query(Official).filter(Official.meet_id == meet.id).order_by(Official.sort_order, Official.id).all()
    has_reg = bool(meet.regulations_text and meet.regulations_text.strip())

    _add_p(doc, "目  录", size_pt=18, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER,
           space_before=12, space_after=28, font_name="黑体")

    toc_entries = []
    if has_reg:
        toc_entries.append((f"{meet.name}竞赛规程", "bm_reg"))
    if officials:
        toc_entries.append(("大会组织机构与裁判员名单", "bm_officials"))
    toc_entries.extend([
        ("参赛队统计", "bm_stats"),
        ("代表队名单", "bm_roster"),
        ("竞赛日程", "bm_sched"),
        ("项目分组表", "bm_heats"),
    ])

    usable_cm = sec0.page_width.cm - sec0.left_margin.cm - sec0.right_margin.cm
    toc_inset = 0.8
    for title_str, bm_name in toc_entries:
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(toc_inset)
        p.paragraph_format.right_indent = Cm(toc_inset)
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(14)
        p.paragraph_format.tab_stops.add_tab_stop(Cm(usable_cm - toc_inset), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        r_t = p.add_run(title_str + "\t")
        _set_run_font(r_t, font_name="宋体", size_pt=13, bold=False)
        _add_field_run(p, f"PAGEREF {bm_name}", placeholder="1", font_name="宋体", size_pt=13)

    # ---- BODY SECTION (starts page numbering from 1!) ----
    sec_body = doc.add_section(WD_SECTION.NEW_PAGE)
    _configure_a4_margins(sec_body, top=2.0, bottom=2.0, left=1.7, right=1.7)
    _configure_section_footer(sec_body, show_page_num=True, restart_page_at_1=True)

    bm_counter = 1

    # ---- 3. REGULATIONS (matching 2025 typography: 18pt bold title, 12pt 宋体 body) ----
    if has_reg:
        p_reg = _add_p(doc, f"{meet.name}竞赛规程", size_pt=17, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER,
                       space_after=14, font_name="黑体")
        _add_bookmark(p_reg, "bm_reg", bm_counter)
        bm_counter += 1
        for raw_line in meet.regulations_text.splitlines():
            clean = raw_line.strip().replace("**", "")
            if not clean or clean == "竞赛规程":
                continue
            is_heading = (
                clean.startswith(("一、", "二、", "三、", "四、", "五、", "六、", "七、", "八、", "九、", "十、", "十一、", "十二、"))
                or clean in ("竞赛项目", "参赛条件", "竞赛办法", "录取名次及计分办法", "报名方式", "其它事项", "其他事项")
            )
            p_line = _add_p(
                doc,
                clean,
                size_pt=11.5 if is_heading else 11.0,
                bold=is_heading,
                space_before=5 if is_heading else 0,
                space_after=3,
                font_name="宋体",
                line_spacing=1.25,
                keep_with_next=is_heading,
            )
            if not is_heading and not clean.startswith(("邮箱：", "联系人：", "电话：", "邮件统一命名：")):
                p_line.paragraph_format.first_line_indent = Cm(0.75)
        doc.add_page_break()

    # ---- 4. OFFICIALS (if any) ----
    if officials:
        p_off = _add_p(doc, "大会组织机构与裁判员名单", size_pt=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER,
                       space_after=10, font_name="黑体")
        _add_bookmark(p_off, "bm_officials", bm_counter)
        bm_counter += 1
        by_cat = defaultdict(list)
        for o in officials:
            by_cat[o.category or "工作人员"].append(o)
        for cat, rows in by_cat.items():
            _add_p(doc, cat, size_pt=12, bold=True, space_before=8, space_after=4, font_name="黑体", keep_with_next=True)
            tbl = doc.add_table(rows=len(rows) + 1, cols=4)
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            _set_table_borders(tbl)
            for ci, h in enumerate(["职务", "姓名", "等级/单位", "备注"]):
                _fill_cell(tbl.rows[0].cells[ci], h, size_pt=9.5, bold=True, fill_hex=BW_HDR_FILL)
            for ri, o in enumerate(rows, 1):
                _fill_cell(tbl.rows[ri].cells[0], o.role, size_pt=9.5)
                _fill_cell(tbl.rows[ri].cells[1], o.name, size_pt=9.5, bold=True)
                _fill_cell(tbl.rows[ri].cells[2], " / ".join(x for x in (o.level, o.organization) if x), size_pt=9.0)
                _fill_cell(tbl.rows[ri].cells[3], o.remark, size_pt=9.0)
        doc.add_page_break()

    # Load core data
    units = db.query(Unit).filter(Unit.meet_id == meet.id).order_by(Unit.sort_order, Unit.id).all()
    unit_map = {u.id: u for u in units}
    athletes = db.query(Athlete).filter(Athlete.meet_id == meet.id).order_by(Athlete.unit_id, Athlete.is_exhibition, Athlete.gender, Athlete.id).all()
    athlete_map = {a.id: a for a in athletes}
    events = (
        db.query(Event)
        .filter(Event.meet_id == meet.id, Event.status != "cancelled")
        .order_by(Event.sort_order, Event.event_no)
        .all()
    )
    event_map = {e.id: e for e in events}
    entries = db.query(Entry).filter(Entry.meet_id == meet.id).all()
    entry_map = {e.id: e for e in entries}

    ath_events: Dict[int, List[str]] = defaultdict(list)
    unit_relay_counts: Dict[int, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for ent in entries:
        ev = event_map.get(ent.event_id)
        if not ev:
            continue
        if ent.is_relay_team:
            r_lbl = format_event_full_name(ev.gender, ev.name) + ("(测试)" if ent.is_exhibition else "")
            unit_relay_counts[ent.unit_id][r_lbl] += 1
        elif ent.athlete_id:
            if ev.name not in ath_events[ent.athlete_id]:
                ath_events[ent.athlete_id].append(ev.name)

    aths_by_unit: Dict[int, List[Athlete]] = defaultdict(list)
    for a in athletes:
        aths_by_unit[a.unit_id].append(a)

    # ---- 5. PARTICIPATING TEAMS STATISTICS ----
    p_stats = _add_p(doc, "参 赛 队 统 计", size_pt=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER,
                     space_after=10, font_name="黑体")
    _add_bookmark(p_stats, "bm_stats", bm_counter)
    bm_counter += 1

    stat_tbl = doc.add_table(rows=len(units) + 2, cols=5)
    stat_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(stat_tbl)
    for ci, h in enumerate(["序号", "参赛单位", "男子人数", "女子人数", "合计"]):
        _fill_cell(stat_tbl.rows[0].cells[ci], h, size_pt=10, bold=True, fill_hex=BW_HDR_FILL)
    total_m = 0
    total_f = 0
    for idx, u in enumerate(units, 1):
        ulist = aths_by_unit.get(u.id, [])
        m_cnt = sum(1 for a in ulist if a.gender == "男")
        f_cnt = sum(1 for a in ulist if a.gender == "女")
        exh_cnt = sum(1 for a in ulist if a.is_exhibition)
        total_m += m_cnt
        total_f += f_cnt
        u_label = f"{u.name}（含测试{exh_cnt}人）" if exh_cnt > 0 else u.name
        _fill_cell(stat_tbl.rows[idx].cells[0], idx, size_pt=9.5)
        _fill_cell(stat_tbl.rows[idx].cells[1], u_label, size_pt=9.5, align=WD_ALIGN_PARAGRAPH.LEFT)
        _fill_cell(stat_tbl.rows[idx].cells[2], m_cnt, size_pt=9.5)
        _fill_cell(stat_tbl.rows[idx].cells[3], f_cnt, size_pt=9.5)
        _fill_cell(stat_tbl.rows[idx].cells[4], m_cnt + f_cnt, size_pt=9.5, bold=True)
    last = stat_tbl.rows[-1]
    _fill_cell(last.cells[0], "总计", size_pt=10, bold=True, fill_hex=BW_SUB_FILL)
    _fill_cell(last.cells[1], f"共 {len(units)} 个代表队", size_pt=10, bold=True, fill_hex=BW_SUB_FILL)
    _fill_cell(last.cells[2], f"{total_m}人", size_pt=10, bold=True, fill_hex=BW_SUB_FILL)
    _fill_cell(last.cells[3], f"{total_f}人", size_pt=10, bold=True, fill_hex=BW_SUB_FILL)
    _fill_cell(last.cells[4], f"{total_m + total_f}人", size_pt=10, bold=True, fill_hex=BW_SUB_FILL)

    doc.add_page_break()

    # ---- 6. TEAM ROSTERS ----
    p_roster = _add_p(doc, "代 表 队 名 单", size_pt=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER,
                      space_after=10, font_name="黑体")
    _add_bookmark(p_roster, "bm_roster", bm_counter)
    bm_counter += 1

    for u in units:
        ulist = aths_by_unit.get(u.id, [])
        if not ulist:
            continue
        _add_p(doc, f"{u.name}（{len(ulist)}人）", size_pt=11.5, bold=True, space_before=8, space_after=2, font_name="黑体", keep_with_next=True)
        meta_parts = []
        if u.leader:
            meta_parts.append(f"领队：{u.leader}")
        if u.coach:
            meta_parts.append(f"教练：{u.coach}")
        if u.staff:
            meta_parts.append(f"工作人员：{u.staff}")
        if meta_parts:
            _add_p(doc, "    ".join(meta_parts), size_pt=9.5, space_after=3, keep_with_next=True)
        u_relays = [
            f"{lbl}×{cnt}队" if cnt > 1 else lbl
            for lbl, cnt in unit_relay_counts.get(u.id, {}).items()
        ]
        if u_relays:
            _add_p(doc, f"接力报名：{'、'.join(u_relays)}", size_pt=9.5, bold=False, space_after=3, keep_with_next=True)

        men = [a for a in ulist if a.gender == "男"]
        women = [a for a in ulist if a.gender == "女"]
        ordered_rows = men + women
        tbl = doc.add_table(rows=len(ordered_rows) + 1, cols=4)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_borders(tbl)
        for ci, h in enumerate(["性别", "姓名", "参赛项目", "备注"]):
            _fill_cell(tbl.rows[0].cells[ci], h, size_pt=9.0, bold=True, fill_hex=BW_HDR_FILL)
        for ri, a in enumerate(ordered_rows, 1):
            evs_str = "、".join(ath_events.get(a.id, []))
            _fill_cell(tbl.rows[ri].cells[0], "男子" if a.gender == "男" else "女子", size_pt=9.0)
            _fill_cell(tbl.rows[ri].cells[1], a.name, size_pt=9.5, bold=True)
            _fill_cell(tbl.rows[ri].cells[2], evs_str, size_pt=9.0, align=WD_ALIGN_PARAGRAPH.LEFT)
            _fill_cell(tbl.rows[ri].cells[3], "测试" if a.is_exhibition else (a.remark or ""), size_pt=8.5)

    doc.add_page_break()

    # ---- 7. COMPETITION SCHEDULE ----
    p_sched = _add_p(doc, "竞 赛 日 程", size_pt=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER,
                     space_after=6, font_name="黑体")
    _add_bookmark(p_sched, "bm_sched", bm_counter)
    bm_counter += 1

    heats_by_ev: Dict[int, List[Heat]] = defaultdict(list)
    for h in db.query(Heat).filter(Heat.meet_id == meet.id).order_by(Heat.event_id, Heat.heat_no).all():
        heats_by_ev[h.event_id].append(h)

    entries_by_ev: Dict[int, List[Entry]] = defaultdict(list)
    for ent in entries:
        entries_by_ev[ent.event_id].append(ent)

    session_groups: List[tuple] = []
    for ev in events:
        sl = ev.session_label or meet.session_label or ""
        if not session_groups or session_groups[-1][0] != sl:
            session_groups.append((sl, [ev]))
        else:
            session_groups[-1][1].append(ev)

    for sl, s_events in session_groups:
        if sl:
            _add_p(doc, sl, size_pt=11, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_before=6, space_after=6, keep_with_next=True)
        sched_tbl = doc.add_table(rows=len(s_events) + 1, cols=6)
        sched_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_borders(sched_tbl)
        for ci, h in enumerate(["序号", "性别", "比赛项目", "赛次", "人数/队数", "组数"]):
            _fill_cell(sched_tbl.rows[0].cells[ci], h, size_pt=9.5, bold=True, fill_hex=BW_HDR_FILL)
        for idx, ev in enumerate(s_events, 1):
            ev_entries = entries_by_ev.get(ev.id, [])
            ev_heats = heats_by_ev.get(ev.id, [])
            unit_lbl = "队" if ev.is_relay else "人"
            exh_cnt = sum(1 for e in ev_entries if e.is_exhibition)
            cnt_str = f"{len(ev_entries)}{unit_lbl}" + (f"（含测试{exh_cnt}）" if exh_cnt else "")
            heat_str = "并组" if ev.combined_with_event_id else f"共{len(ev_heats)}组"
            _fill_cell(sched_tbl.rows[idx].cells[0], f"{ev.event_no}", size_pt=9.5)
            _fill_cell(sched_tbl.rows[idx].cells[1], f"{ev.gender}子" if ev.gender in ("男", "女") else ev.gender, size_pt=9.5)
            _fill_cell(sched_tbl.rows[idx].cells[2], ev.name, size_pt=9.5, align=WD_ALIGN_PARAGRAPH.LEFT)
            _fill_cell(sched_tbl.rows[idx].cells[3], ev.round_type, size_pt=9.5)
            _fill_cell(sched_tbl.rows[idx].cells[4], cnt_str, size_pt=9.0)
            _fill_cell(sched_tbl.rows[idx].cells[5], heat_str, size_pt=9.5)

    doc.add_page_break()

    # ---- 8. HEAT / LANE START LISTS ----
    p_heats = _add_p(doc, "项 目 分 组 表", size_pt=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER,
                     space_after=6, font_name="黑体")
    _add_bookmark(p_heats, "bm_heats", bm_counter)
    bm_counter += 1

    lanes_by_heat: Dict[int, Dict[int, LaneAssignment]] = defaultdict(dict)
    for la in db.query(LaneAssignment).filter(LaneAssignment.meet_id == meet.id).all():
        lanes_by_heat[la.heat_id][la.lane_no] = la

    lane_headers = ["组/道"] + [f"第{i}道" for i in range(1, lane_count + 1)]
    last_sl = None

    for ev in events:
        if ev.combined_with_event_id is not None:
            continue
        ev_heats = heats_by_ev.get(ev.id, [])
        if not ev_heats:
            continue
        cur_sl = ev.session_label or meet.session_label or ""
        if cur_sl and cur_sl != last_sl:
            _add_p(doc, cur_sl, size_pt=10.5, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_before=4, space_after=6, keep_with_next=True)
            last_sl = cur_sl
        ev_entries = list(entries_by_ev.get(ev.id, []))
        for sec_ev in events:
            if sec_ev.combined_with_event_id == ev.id:
                ev_entries.extend(entries_by_ev.get(sec_ev.id, []))
        unit_lbl = "队" if ev.is_relay else "人"
        title_text = (
            f"{ev.event_no}、{ev_heats[0].combined_label}"
            if ev_heats[0].is_combined and ev_heats[0].combined_label
            else f"{ev.event_no}、{format_event_full_name(ev.gender, ev.name)}  {ev.round_type}"
        )
        meta_text = f"{len(ev_entries)}{unit_lbl}/{len(ev_heats)}组/取{admission}名"
        _add_p(doc, f"{title_text}    [{meta_text}]", size_pt=10.5, bold=True,
               space_before=8, space_after=3, font_name="黑体", keep_with_next=True)

        tbl = doc.add_table(rows=1 + len(ev_heats), cols=lane_count + 1)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_borders(tbl)
        for ci, h in enumerate(lane_headers):
            _fill_cell(tbl.rows[0].cells[ci], h, size_pt=8.5, bold=True, fill_hex=BW_HDR_FILL)

        for hi, heat in enumerate(ev_heats, 1):
            row_cells = tbl.rows[hi].cells
            _fill_cell(row_cells[0], f"第{heat.heat_no}组", size_pt=8.5, bold=True, fill_hex=BW_SUB_FILL)
            hmap = lanes_by_heat.get(heat.id, {})
            for ln in range(1, lane_count + 1):
                la = hmap.get(ln)
                if not la:
                    _fill_cell(row_cells[ln], "", size_pt=8.0)
                    continue
                ent = entry_map.get(la.entry_id)
                if not ent:
                    _fill_cell(row_cells[ln], "", size_pt=8.0)
                    continue
                unit = unit_map.get(ent.unit_id)
                u_str = _unit_display(unit, use_short=use_short)
                ev_tag = ""
                if heat.is_combined:
                    sub_ev = event_map.get(la.event_id)
                    if sub_ev:
                        short_ev = f"{sub_ev.gender}{sub_ev.name}" if sub_ev.gender in ("男", "女") else sub_ev.name
                        ev_tag = f"\n[{short_ev}]"
                if ent.is_relay_team:
                    line1 = ent.relay_team_label or u_str
                    if ent.is_exhibition:
                        line1 += "(测试)"
                    cell_text = line1 + ev_tag
                else:
                    ath = athlete_map.get(ent.athlete_id)
                    nm = ath.name if ath else ""
                    if ent.is_exhibition:
                        nm += "(测试)"
                    cell_text = f"{nm}\n{u_str}{ev_tag}"
                _fill_cell(row_cells[ln], cell_text, size_pt=8.0)

    return _save_doc_bytes(doc)


def export_call_sheet_docx(db: Session, meet: Meet) -> bytes:
    """Generate monochrome B&W 《检录单.docx》 for marshalling desk check-in."""
    lane_count = max(3, min(10, int(meet.lane_count or 8)))
    doc = docx.Document()
    _configure_a4_margins(doc.sections[0], top=1.5, bottom=1.5, left=1.5, right=1.5)
    _configure_section_footer(doc.sections[0], show_page_num=True)

    units = {u.id: u for u in db.query(Unit).filter(Unit.meet_id == meet.id).all()}
    athletes = {a.id: a for a in db.query(Athlete).filter(Athlete.meet_id == meet.id).all()}
    entries = {e.id: e for e in db.query(Entry).filter(Entry.meet_id == meet.id).all()}
    events = (
        db.query(Event)
        .filter(Event.meet_id == meet.id, Event.status != "cancelled")
        .order_by(Event.sort_order, Event.event_no)
        .all()
    )
    event_map = {e.id: e for e in events}
    heats_by_ev = defaultdict(list)
    for h in db.query(Heat).filter(Heat.meet_id == meet.id).order_by(Heat.event_id, Heat.heat_no).all():
        heats_by_ev[h.event_id].append(h)
    lanes_by_heat = defaultdict(dict)
    for la in db.query(LaneAssignment).filter(LaneAssignment.meet_id == meet.id).all():
        lanes_by_heat[la.heat_id][la.lane_no] = la

    first_ev = True
    for ev in events:
        if ev.combined_with_event_id is not None:
            continue
        ev_heats = heats_by_ev.get(ev.id, [])
        if not ev_heats:
            continue
        if not first_ev:
            doc.add_page_break()
        first_ev = False

        _add_p(doc, f"{meet.name} — 检录单", size_pt=14, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4, font_name="黑体", keep_with_next=True)
        title = ev_heats[0].combined_label if (ev_heats[0].is_combined and ev_heats[0].combined_label) else f"第 {ev.event_no} 项：{format_event_full_name(ev.gender, ev.name)}（{ev.round_type}）"
        _add_p(doc, f"{title}    共 {len(ev_heats)} 组", size_pt=11, bold=True, space_after=6, font_name="黑体", keep_with_next=True)

        for heat in ev_heats:
            _add_p(doc, f"第 {heat.heat_no} 组", size_pt=10, bold=True, space_before=6, space_after=2, keep_with_next=True)
            tbl = doc.add_table(rows=lane_count + 1, cols=6)
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            _set_table_borders(tbl)
            for ci, h in enumerate(["泳道", "姓名/接力队", "学号/队员", "代表队", "检录打钩", "备注"]):
                _fill_cell(tbl.rows[0].cells[ci], h, size_pt=9.0, bold=True, fill_hex=BW_HDR_FILL)
            hmap = lanes_by_heat.get(heat.id, {})
            for ln in range(1, lane_count + 1):
                la = hmap.get(ln)
                row = tbl.rows[ln].cells
                _fill_cell(row[0], f"{ln}道", size_pt=9.0, bold=True)
                if not la or la.entry_id not in entries:
                    for c in range(1, 6):
                        _fill_cell(row[c], "", size_pt=8.5)
                    continue
                ent = entries[la.entry_id]
                u = units.get(ent.unit_id)
                if ent.is_relay_team:
                    mems = json.loads(ent.relay_members_json or "[]")
                    nm = ent.relay_team_label or (u.name if u else "")
                    sub = "、".join(m.get("name", "") for m in mems) if mems else "1棒____ 2棒____ 3棒____ 4棒____"
                else:
                    ath = athletes.get(ent.athlete_id)
                    nm = ath.name if ath else ""
                    sub = ath.student_id if ath else ""
                rem_parts = []
                if ent.is_exhibition:
                    rem_parts.append("测试")
                if heat.is_combined and la.event_id in event_map:
                    sev = event_map[la.event_id]
                    rem_parts.append(f"{sev.gender}{sev.name}" if sev.gender in ("男", "女") else sev.name)
                _fill_cell(row[1], nm, size_pt=9.5, bold=True)
                _fill_cell(row[2], sub, size_pt=8.5)
                _fill_cell(row[3], u.name if u else "", size_pt=9.0)
                _fill_cell(row[4], "□ 到场   □ 请假   □ 弃权", size_pt=8.5)
                _fill_cell(row[5], " / ".join(rem_parts), size_pt=8.0)
        _add_p(doc, "检录员签字：____________________      核对时间：____________", size_pt=9.5, space_before=12)

    return _save_doc_bytes(doc)


def export_timing_sheet_docx(db: Session, meet: Meet, event_id: Optional[int] = None) -> bytes:
    """
    Generate monochrome B&W 《游泳成绩记录表.docx》 in A4 Landscape:
      - Horizontal lanes 1..N across columns aligned directly with pool lanes
      - Single roomy handwriting cell per lane (no watch 1/2/3 split)
      - 2 heats per A4 Landscape page, clean signature line
      - Supports optional single-event export via `event_id`
    """
    lane_count = max(3, min(10, int(meet.lane_count or 8)))
    doc = docx.Document()
    _configure_a4_margins(doc.sections[0], top=1.2, bottom=1.2, left=1.2, right=1.2, landscape=True)
    _configure_section_footer(doc.sections[0], show_page_num=True)

    units = {u.id: u for u in db.query(Unit).filter(Unit.meet_id == meet.id).all()}
    athletes = {a.id: a for a in db.query(Athlete).filter(Athlete.meet_id == meet.id).all()}
    entries = {e.id: e for e in db.query(Entry).filter(Entry.meet_id == meet.id).all()}
    all_events_map = {e.id: e for e in db.query(Event).filter(Event.meet_id == meet.id).all()}
    q = db.query(Event).filter(Event.meet_id == meet.id, Event.status != "cancelled")
    if event_id is not None:
        target = db.query(Event).filter(Event.id == event_id, Event.meet_id == meet.id).first()
        primary_id = target.combined_with_event_id if (target and target.combined_with_event_id) else event_id
        q = q.filter(Event.id == primary_id)
    events = q.order_by(Event.sort_order, Event.event_no).all()
    heats_by_ev = defaultdict(list)
    for h in db.query(Heat).filter(Heat.meet_id == meet.id).order_by(Heat.event_id, Heat.heat_no).all():
        heats_by_ev[h.event_id].append(h)
    lanes_by_heat = defaultdict(dict)
    for la in db.query(LaneAssignment).filter(LaneAssignment.meet_id == meet.id).all():
        lanes_by_heat[la.heat_id][la.lane_no] = la

    def _set_row_height(row, cm_val: float):
        trPr = row._tr.get_or_add_trPr()
        trHeight = parse_xml(f'<w:trHeight {nsdecls("w")} w:val="{int(cm_val * 567)}" w:hRule="atLeast"/>')
        trPr.append(trHeight)

    card_idx = 0
    for ev in events:
        if ev.combined_with_event_id is not None:
            continue
        ev_heats = heats_by_ev.get(ev.id, [])
        for heat in ev_heats:
            if card_idx > 0 and card_idx % 2 == 0:
                doc.add_page_break()
            elif card_idx > 0:
                _add_p(doc, "- - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -",
                       size_pt=8, align=WD_ALIGN_PARAGRAPH.CENTER, space_before=8, space_after=8, color_rgb=BW_MUTED)
            card_idx += 1

            title = heat.combined_label if (heat.is_combined and heat.combined_label) else f"第 {ev.event_no} 项 {format_event_full_name(ev.gender, ev.name)}（{ev.round_type}）"
            _add_p(doc, f"{meet.name} — 游泳成绩记录表", size_pt=12.5, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=2, font_name="黑体", keep_with_next=True)
            _add_p(doc, f"{title}　　第 {heat.heat_no} / {len(ev_heats)} 组", size_pt=10.5, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4, keep_with_next=True)

            tbl = doc.add_table(rows=5, cols=lane_count + 1)
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            _set_table_borders(tbl)

            row_labels = ["泳道", "姓名", "代表队", "比赛成绩", "名次/备注"]
            for ri, lbl in enumerate(row_labels):
                _fill_cell(tbl.rows[ri].cells[0], lbl, size_pt=9.5, bold=True, fill_hex=BW_HDR_FILL if ri == 0 else BW_SUB_FILL)

            _set_row_height(tbl.rows[0], 0.75)
            _set_row_height(tbl.rows[1], 0.90)
            _set_row_height(tbl.rows[2], 0.85)
            _set_row_height(tbl.rows[3], 1.50)
            _set_row_height(tbl.rows[4], 0.95)

            hmap = lanes_by_heat.get(heat.id, {})
            for ln in range(1, lane_count + 1):
                _fill_cell(tbl.rows[0].cells[ln], f"第{ln}道", size_pt=9.5, bold=True, fill_hex=BW_HDR_FILL)
                la = hmap.get(ln)
                if not la or la.entry_id not in entries:
                    for ri in range(1, 5):
                        _fill_cell(tbl.rows[ri].cells[ln], "", size_pt=9.0)
                    continue
                ent = entries[la.entry_id]
                u = units.get(ent.unit_id)
                if ent.is_relay_team:
                    nm = ent.relay_team_label or (u.name if u else "")
                else:
                    ath = athletes.get(ent.athlete_id)
                    nm = ath.name if ath else ""
                if ent.is_exhibition:
                    nm += "(测试)"
                rem_parts = []
                if ent.is_exhibition:
                    rem_parts.append("测试")
                if heat.is_combined and la.event_id in all_events_map:
                    sev = all_events_map[la.event_id]
                    rem_parts.append(f"{sev.gender}{sev.name}" if sev.gender in ("男", "女") else sev.name)
                _fill_cell(tbl.rows[1].cells[ln], nm, size_pt=9.5, bold=True)
                _fill_cell(tbl.rows[2].cells[ln], (u.short_name or u.name) if u else "", size_pt=8.5)
                _fill_cell(tbl.rows[3].cells[ln], "", size_pt=10.5)
                _fill_cell(tbl.rows[4].cells[ln], " ".join(rem_parts), size_pt=8.0)

            _add_p(
                doc,
                "计时员 / 裁判签字：________________________",
                size_pt=9.0,
                align=WD_ALIGN_PARAGRAPH.RIGHT,
                space_before=5,
                space_after=2,
            )

    return _save_doc_bytes(doc)


def export_bulletin_docx(db: Session, meet: Meet, event_id: Optional[int] = None) -> bytes:
    """Generate monochrome B&W A4 《汇总成绩公告.docx》 matching the FINA/Singolym reference layout."""
    cfg = parse_meet_config(meet.config_json)
    use_short = bool(cfg.get("use_short_unit_name_in_heats", False))

    doc = docx.Document()
    _configure_a4_margins(doc.sections[0], top=1.5, bottom=1.5, left=1.5, right=1.5)
    _configure_section_footer(doc.sections[0], show_page_num=False)

    if event_id is not None:
        all_data = get_all_events_ranked_results(db, meet, event_ids=[event_id], include_cancelled=False)
    else:
        all_data = get_all_events_ranked_results(db, meet, include_cancelled=False)

    first = True
    for data in all_data:
        items = data.get("items", [])
        if event_id is None and not any(it["status"] != "PENDING" for it in items):
            continue
        if not first:
            doc.add_page_break()
        first = False

        _add_p(doc, meet.name, size_pt=13, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=2, font_name="黑体", keep_with_next=True)
        _add_p(doc, "汇 总 成 绩 公 告", size_pt=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER,
               space_after=8, font_name="黑体", keep_with_next=True)

        _add_reference_event_result_block(doc, meet, data, use_short=use_short, compact=False)

        # Reference-style bordered notes box
        _add_p(doc, "", space_before=6, space_after=2)
        notes_tbl = doc.add_table(rows=1, cols=1)
        notes_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_borders(notes_tbl, color="000000", sz="4", repeat_header=False)
        legend_parts = []
        if data.get("enable_rt"):
            legend_parts.append("R.T.-出发时间")
        legend_parts.extend(["DNS-弃权", "DSQ-犯规"])
        _fill_cell(
            notes_tbl.rows[0].cells[0],
            f"注释：\n{'    '.join(legend_parts)}",
            size_pt=8.5,
            align=WD_ALIGN_PARAGRAPH.LEFT,
        )

        _add_p(doc, "记录员：________________    总裁判长审核签字：________________    公告时间：____________",
               size_pt=9.0, align=WD_ALIGN_PARAGRAPH.RIGHT, space_before=12)

    return _save_doc_bytes(doc)


def export_results_book_docx(db: Session, meet: Meet) -> bytes:
    """Generate monochrome B&W 《比赛成绩册.docx》 with numbered body pages."""
    doc = docx.Document()
    _enable_update_fields_on_open(doc)
    _configure_a4_margins(doc.sections[0], top=2.0, bottom=2.0, left=1.7, right=1.7)

    # Cover (unnumbered)
    _add_p(doc, "", space_before=50)
    _add_p(doc, meet.name, size_pt=22, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=30, font_name="楷体")
    _add_p(doc, "成  绩  册", size_pt=40, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=60, font_name="楷体")
    if meet.organizer:
        _add_p(doc, f"主办单位：{meet.organizer}", size_pt=13, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6, font_name="楷体")
    if meet.undertaker:
        _add_p(doc, f"承办单位：{meet.undertaker}", size_pt=13, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6, font_name="楷体")
    if meet.date_display or meet.start_date:
        _add_p(doc, f"竞赛日期：{meet.date_display or meet.start_date}", size_pt=13, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6, font_name="楷体")
    if meet.venue:
        _add_p(doc, f"竞赛地点：{meet.venue}", size_pt=13, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=24, font_name="楷体")

    sec_body = doc.add_section(WD_SECTION.NEW_PAGE)
    _configure_a4_margins(sec_body, top=1.8, bottom=1.8, left=1.5, right=1.5)
    _configure_section_footer(sec_body, show_page_num=True, restart_page_at_1=True)

    # 1. 团体总分(名次)表
    standings = compute_team_standings(db, meet)
    _add_p(doc, "团体总分(名次)表", size_pt=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=10, font_name="黑体")
    cols = ["名次", "参赛单位", "男子总分", "女子总分", "总分"]
    tbl = doc.add_table(rows=len(standings) + 1, cols=len(cols))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(tbl)
    for ci, h in enumerate(cols):
        _fill_cell(tbl.rows[0].cells[ci], h, size_pt=10, bold=True, fill_hex=BW_HDR_FILL)
    for ri, s in enumerate(standings, 1):
        rk = "取消" if s["disqualified_team"] else (str(s["rank"]) if s["rank"] else "-")
        row = tbl.rows[ri].cells
        _fill_cell(row[0], rk, size_pt=9.5, bold=(s["rank"] is not None and s["rank"] <= 8))
        _fill_cell(row[1], s["unit_name"], size_pt=9.5, align=WD_ALIGN_PARAGRAPH.LEFT)
        _fill_cell(row[2], f"{s['men_points']:g}", size_pt=9.5)
        _fill_cell(row[3], f"{s['women_points']:g}", size_pt=9.5)
        _fill_cell(row[4], f"{s['total_points']:g}", size_pt=10, bold=True)
    doc.add_page_break()

    # 2. 奖牌统计表
    medals = compute_medal_table(db, meet)
    _add_p(doc, "奖 牌 统 计", size_pt=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=10, font_name="黑体")
    mtbl = doc.add_table(rows=len(medals) + 1, cols=6)
    mtbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(mtbl)
    for ci, h in enumerate(["名次", "参赛单位", "金牌数", "银牌数", "铜牌数", "合计"]):
        _fill_cell(mtbl.rows[0].cells[ci], h, size_pt=10, bold=True, fill_hex=BW_HDR_FILL)
    for ri, m in enumerate(medals, 1):
        row = mtbl.rows[ri].cells
        _fill_cell(row[0], m["rank"] or "-", size_pt=9.5)
        _fill_cell(row[1], m["unit_name"], size_pt=9.5, align=WD_ALIGN_PARAGRAPH.LEFT)
        _fill_cell(row[2], m["gold"], size_pt=9.5, bold=True)
        _fill_cell(row[3], m["silver"], size_pt=9.5)
        _fill_cell(row[4], m["bronze"], size_pt=9.5)
        _fill_cell(row[5], m["total"], size_pt=9.5, bold=True)
    doc.add_page_break()

    # 3. 比赛项目(名次)成绩表 (Reference-aligned, NO 组排名 column)
    cfg = parse_meet_config(meet.config_json)
    use_short = bool(cfg.get("use_short_unit_name_in_heats", False))
    _add_p(doc, "比赛项目(名次)成绩表", size_pt=16, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=8, font_name="黑体", keep_with_next=True)
    events = (
        db.query(Event)
        .filter(Event.meet_id == meet.id, Event.status != "cancelled")
        .order_by(Event.sort_order, Event.event_no)
        .all()
    )
    res_by_eid = {r["event_id"]: r for r in get_all_events_ranked_results(db, meet, include_cancelled=False)}
    all_ev_results = []
    first_ev_res = True
    for ev in events:
        res = res_by_eid.get(ev.id, {})
        all_ev_results.append((ev, res))
        items = res.get("items", [])
        if not items:
            continue
        if not first_ev_res:
            _add_p(doc, "", space_before=4, space_after=4)
        first_ev_res = False
        _add_reference_event_result_block(doc, meet, res, use_short=use_short, compact=True)

    # 4. 比赛项目(名次)统计表 (Landscape section for Top-8 matrix — bucketed by actual rank 1..8!)
    sec_land = doc.add_section(WD_SECTION.NEW_PAGE)
    _configure_a4_margins(sec_land, top=1.4, bottom=1.4, left=1.2, right=1.2, landscape=True)
    _configure_section_footer(sec_land, show_page_num=True)
    _add_p(doc, "比赛项目(名次)统计表（前八名汇总）", size_pt=15, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER,
           space_after=8, font_name="黑体", keep_with_next=True)
    st_tbl = doc.add_table(rows=len(all_ev_results) + 1, cols=10)
    st_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(st_tbl)
    for ci, h in enumerate(["项目", "性别", "第一名", "第二名", "第三名", "第四名", "第五名", "第六名", "第七名", "第八名"]):
        _fill_cell(st_tbl.rows[0].cells[ci], h, size_pt=8.5, bold=True, fill_hex=BW_HDR_FILL)
    for ri, (ev, res) in enumerate(all_ev_results, 1):
        row = st_tbl.rows[ri].cells
        _fill_cell(row[0], ev.name, size_pt=8.0, bold=True)
        _fill_cell(row[1], f"{ev.gender}子" if ev.gender in ("男", "女") else ev.gender, size_pt=8.0)
        eff_adm = res.get("effective_admission", 8)
        by_rank: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        for it in res.get("items", []):
            if not it["is_exhibition"] and it["overall_rank"] and 1 <= it["overall_rank"] <= min(8, eff_adm):
                by_rank[it["overall_rank"]].append(it)
        for rank_no in range(1, 9):
            bucket = by_rank.get(rank_no, [])
            if bucket:
                tie_prefix = "(并列)\n" if len(bucket) > 1 else ""
                cell_s = tie_prefix + "\n---\n".join(
                    f"{it['name']}\n{it['unit_short_name']}\n{it['result_time_str']}" for it in bucket
                )
                _fill_cell(row[1 + rank_no], cell_s, size_pt=7.5)
            else:
                _fill_cell(row[1 + rank_no], "", size_pt=7.5)

    return _save_doc_bytes(doc)


def export_certificates_docx(
    db: Session,
    meet: Meet,
    scope: str = "all",
    mode: str = "full",
    max_rank: int = 8,
) -> bytes:
    """Batch generate A4 Landscape certificates (.docx) — keeps full color for certificates."""
    cfg = parse_meet_config(meet.config_json)
    cert_cfg = cfg.get("certificate_layout", {})
    org_title = cert_cfg.get("org_title") or meet.organizer or "运动会组委会"
    cert_date = cert_cfg.get("cert_date") or meet.date_display or meet.start_date or ""

    awards_data = get_awards_list(db, meet, max_rank=max_rank)
    records = []
    if scope in ("all", "team"):
        records.extend(awards_data["team_awards"])
    if scope in ("all", "individual"):
        records.extend(awards_data["individual_awards"])
    if scope in ("all", "relay"):
        records.extend(awards_data["relay_awards"])

    doc = docx.Document()
    if mode == "overlay":
        _configure_a4_margins(doc.sections[0], top=0.5, bottom=0.5, left=0.5, right=0.5, landscape=True)
    else:
        _configure_a4_margins(doc.sections[0], top=2.0, bottom=2.0, left=2.5, right=2.5, landscape=True)

    if not records:
        _add_p(doc, "当前暂无符合条件的获奖记录，请先录入比赛成绩。", size_pt=14, align=WD_ALIGN_PARAGRAPH.CENTER)
        return _save_doc_bytes(doc)

    fields_cfg = cert_cfg.get("fields", {})

    def _add_positioned_overlay_line(text_val: str, x_mm: float, y_mm: float, size_pt: float, is_bold: bool):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        pPr = p._p.get_or_add_pPr()
        x_twips = max(0, int(round(float(x_mm) * 56.6929)))
        y_twips = max(0, int(round(float(y_mm) * 56.6929)))
        framePr = parse_xml(
            f'<w:framePr {nsdecls("w")} w:wrap="notBeside" w:vAnchor="page" w:hAnchor="page" '
            f'w:x="{x_twips}" w:y="{y_twips}"/>'
        )
        pPr.insert(0, framePr)
        run = p.add_run(text_val)
        _set_run_font(run, font_name="楷体", size_pt=float(size_pt), bold=bool(is_bold))

    for idx, rec in enumerate(records):
        if idx > 0 and mode == "full":
            doc.add_page_break()
        elif idx > 0 and mode == "overlay":
            doc.add_section(WD_SECTION.NEW_PAGE)
            _configure_a4_margins(doc.sections[-1], top=0.5, bottom=0.5, left=0.5, right=0.5, landscape=True)

        if mode == "full":
            frame = doc.add_table(rows=1, cols=1)
            frame.alignment = WD_TABLE_ALIGNMENT.CENTER
            _set_table_borders(frame, color="B8860B", sz="18", repeat_header=False)
            cell = frame.rows[0].cells[0]
            _set_cell_margins(cell, top=500, bottom=500, left=600, right=600)

            p0 = cell.paragraphs[0]
            p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p0.paragraph_format.space_after = Pt(18)
            r0 = p0.add_run("荣  誉  证  书")
            _set_run_font(r0, font_name="黑体", size_pt=38, bold=True, color_rgb=(178, 34, 34))

            if rec["award_type"] == "team":
                recipient = f"{rec['unit_name']}："
                body = f"在 {meet.name} 中，团结拼搏、成绩优异，荣获"
                highlight = f"团体总分 {rec['rank_label']}（总分 {rec['total_points']:g} 分）"
                sub = "特发此证，以资鼓励。"
            elif rec["award_type"] == "relay":
                m_names = "、".join(m.get("name", "") for m in rec.get("relay_members", []))
                recipient = f"{rec['unit_name']}" + (f"（{m_names}）：" if m_names else "：")
                body = f"在 {meet.name} 比赛中表现突出，荣获"
                highlight = f"{rec['event_name']}  {rec['rank_label']}（成绩：{rec['result_time_str']}）"
                sub = "特发此证，以资鼓励。"
            else:
                recipient = f"{rec['unit_name']}  {rec['name']} 同学："
                body = f"在 {meet.name} 比赛中奋勇争先，荣获"
                highlight = f"{rec['event_name']}  {rec['rank_label']}（成绩：{rec['result_time_str']}）"
                sub = "特发此证，以资鼓励。"

            p1 = cell.add_paragraph()
            p1.paragraph_format.space_before = Pt(16)
            p1.paragraph_format.space_after = Pt(12)
            _set_run_font(p1.add_run(recipient), font_name="楷体", size_pt=20, bold=True)

            p2 = cell.add_paragraph()
            p2.paragraph_format.first_line_indent = Cm(1.4)
            p2.paragraph_format.space_after = Pt(14)
            _set_run_font(p2.add_run(body), font_name="楷体", size_pt=18)

            p3 = cell.add_paragraph()
            p3.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p3.paragraph_format.space_after = Pt(16)
            _set_run_font(p3.add_run(highlight), font_name="黑体", size_pt=22, bold=True, color_rgb=(178, 34, 34))

            p4 = cell.add_paragraph()
            p4.paragraph_format.first_line_indent = Cm(1.4)
            p4.paragraph_format.space_after = Pt(36)
            _set_run_font(p4.add_run(sub), font_name="楷体", size_pt=18)

            p5 = cell.add_paragraph()
            p5.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p5.paragraph_format.space_after = Pt(6)
            _set_run_font(p5.add_run(org_title), font_name="楷体", size_pt=16, bold=True)

            p6 = cell.add_paragraph()
            p6.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            _set_run_font(p6.add_run(cert_date), font_name="楷体", size_pt=15)
        else:
            if rec["award_type"] == "team":
                recipient = f"{rec['unit_name']}："
                body_txt = f"在 {meet.name} 中，团结拼搏、成绩优异，荣获"
                ev_rank_txt = f"团体总分  {rec['rank_label']}（总分 {rec['total_points']:g} 分）"
                score_txt = ""
            elif rec["award_type"] == "relay":
                m_names = "、".join(m.get("name", "") for m in rec.get("relay_members", []))
                recipient = f"{rec['unit_name']}" + (f"（{m_names}）：" if m_names else "：")
                body_txt = f"在 {meet.name} 比赛中奋勇争先，荣获"
                ev_rank_txt = f"{rec['event_name']}  {rec['rank_label']}"
                score_txt = f"比赛成绩：{rec['result_time_str']}" if rec.get("result_time_str") else ""
            else:
                recipient = f"{rec['unit_name']}  {rec['name']} 同学："
                body_txt = f"在 {meet.name} 比赛中奋勇争先，荣获"
                ev_rank_txt = f"{rec['event_name']}  {rec['rank_label']}"
                score_txt = f"比赛成绩：{rec['result_time_str']}" if rec.get("result_time_str") else ""

            text_map = {
                "recipient": recipient,
                "body": body_txt,
                "event_rank": ev_rank_txt,
                "score": score_txt,
                "issuer": org_title,
                "date": cert_date,
            }
            defaults = {
                "recipient": {"x": 55, "y": 78, "size": 22, "bold": True},
                "body": {"x": 55, "y": 98, "size": 16, "bold": False},
                "event_rank": {"x": 55, "y": 115, "size": 20, "bold": True},
                "score": {"x": 55, "y": 132, "size": 14, "bold": False},
                "issuer": {"x": 190, "y": 162, "size": 14, "bold": False},
                "date": {"x": 205, "y": 174, "size": 14, "bold": False},
            }
            for fk, txt_val in text_map.items():
                if not txt_val:
                    continue
                f_spec = fields_cfg.get(fk) or defaults[fk]
                _add_positioned_overlay_line(
                    txt_val,
                    x_mm=f_spec.get("x", defaults[fk]["x"]),
                    y_mm=f_spec.get("y", defaults[fk]["y"]),
                    size_pt=f_spec.get("size", defaults[fk]["size"]),
                    is_bold=f_spec.get("bold", defaults[fk]["bold"]),
                )

    return _save_doc_bytes(doc)
