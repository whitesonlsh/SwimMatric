import io
import json
from collections import defaultdict
from typing import Dict, List

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy.orm import Session

from backend.models import Athlete, Entry, Event, Heat, LaneAssignment, Meet, Unit
from backend.schemas import format_event_full_name, parse_meet_config
from backend.services.scoring import (
    compute_medal_table,
    compute_team_standings,
    get_all_events_ranked_results,
    get_awards_list,
)


THIN = Side(style="thin", color="555555")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
FILL_HDR = PatternFill("solid", fgColor="EFEFEF")
FILL_SUB = PatternFill("solid", fgColor="F7F7F7")
FILL_EXH = None
FONT_TITLE = Font(name="宋体", size=14, bold=True, color="000000")
FONT_SUB = Font(name="宋体", size=11, bold=True, color="000000")
FONT_HDR = Font(name="宋体", size=10, bold=True, color="000000")
FONT_BODY = Font(name="宋体", size=9.5, color="000000")
FONT_BOLD = Font(name="宋体", size=9.5, bold=True, color="000000")
ALIGN_CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
ALIGN_LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)


def _style_cell(cell, font=FONT_BODY, align=ALIGN_CENTER, fill=None, border=BORDER):
    cell.font = font
    cell.alignment = align
    if fill:
        cell.fill = fill
    if border:
        cell.border = border


def _save_wb_bytes(wb: openpyxl.Workbook) -> bytes:
    for ws in wb.worksheets:
        ws.oddFooter.center.text = "- &P -"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_program_xlsx(db: Session, meet: Meet) -> bytes:
    """
    Generate 《秩序册.xlsx》 matching the 4-sheet 2025 reference structure:
      - 参赛队统计
      - 代表队名单
      - 竞赛日程
      - 项目分组表
    """
    cfg = parse_meet_config(meet.config_json)
    use_short = bool(cfg.get("use_short_unit_name_in_heats", False))
    lane_count = max(3, min(10, int(meet.lane_count or 8)))
    admission = int(cfg.get("admission_count", 8))

    wb = openpyxl.Workbook()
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

    aths_by_unit = defaultdict(list)
    for a in athletes:
        aths_by_unit[a.unit_id].append(a)

    ath_events = defaultdict(list)
    unit_relay_counts = defaultdict(lambda: defaultdict(int))
    entries_by_ev = defaultdict(list)
    for ent in entries:
        entries_by_ev[ent.event_id].append(ent)
        ev = event_map.get(ent.event_id)
        if not ev:
            continue
        if ent.is_relay_team:
            r_lbl = format_event_full_name(ev.gender, ev.name) + ("(测试)" if ent.is_exhibition else "")
            unit_relay_counts[ent.unit_id][r_lbl] += 1
        elif ent.athlete_id and ev.name not in ath_events[ent.athlete_id]:
            ath_events[ent.athlete_id].append(ev.name)

    # Sheet 1: 参赛队统计
    ws1 = wb.active
    ws1.title = "参赛队统计"
    ws1.merge_cells("A1:E1")
    ws1["A1"] = f"{meet.name} — 参赛队统计"
    _style_cell(ws1["A1"], font=FONT_TITLE, border=None)
    ws1.row_dimensions[1].height = 28

    headers1 = ["序号", "参赛单位", "男子人数", "女子人数", "合计"]
    for ci, h in enumerate(headers1, 1):
        _style_cell(ws1.cell(3, ci, h), font=FONT_HDR, fill=FILL_HDR)
    tot_m = tot_f = 0
    for idx, u in enumerate(units, 1):
        ul = aths_by_unit.get(u.id, [])
        mc = sum(1 for a in ul if a.gender == "男")
        fc = sum(1 for a in ul if a.gender == "女")
        tot_m += mc
        tot_f += fc
        r = 3 + idx
        _style_cell(ws1.cell(r, 1, idx))
        _style_cell(ws1.cell(r, 2, u.name), align=ALIGN_LEFT)
        _style_cell(ws1.cell(r, 3, mc))
        _style_cell(ws1.cell(r, 4, fc))
        _style_cell(ws1.cell(r, 5, mc + fc), font=FONT_BOLD)
    tr = 4 + len(units)
    _style_cell(ws1.cell(tr, 1, "总计"), font=FONT_BOLD, fill=FILL_SUB)
    _style_cell(ws1.cell(tr, 2, f"共 {len(units)} 个代表队"), font=FONT_BOLD, fill=FILL_SUB)
    _style_cell(ws1.cell(tr, 3, tot_m), font=FONT_BOLD, fill=FILL_SUB)
    _style_cell(ws1.cell(tr, 4, tot_f), font=FONT_BOLD, fill=FILL_SUB)
    _style_cell(ws1.cell(tr, 5, tot_m + tot_f), font=FONT_BOLD, fill=FILL_SUB)
    for col, w in [(1, 8), (2, 32), (3, 12), (4, 12), (5, 12)]:
        ws1.column_dimensions[get_column_letter(col)].width = w

    # Sheet 2: 代表队名单
    ws2 = wb.create_sheet("代表队名单")
    ws2.merge_cells("A1:G1")
    ws2["A1"] = f"{meet.name} — 代表队名单"
    _style_cell(ws2["A1"], font=FONT_TITLE, border=None)
    row_i = 3
    for u in units:
        ul = aths_by_unit.get(u.id, [])
        if not ul:
            continue
        ws2.merge_cells(start_row=row_i, start_column=1, end_row=row_i, end_column=7)
        _style_cell(ws2.cell(row_i, 1, f"{u.name}（{len(ul)}人）"), font=FONT_SUB, align=ALIGN_LEFT, fill=FILL_HDR)
        row_i += 1
        meta = f"领队：{u.leader or '-'}    教练：{u.coach or '-'}    工作人员：{u.staff or '-'}"
        u_relays = [
            f"{lbl}×{cnt}队" if cnt > 1 else lbl
            for lbl, cnt in unit_relay_counts.get(u.id, {}).items()
        ]
        if u_relays:
            meta += f"    接力报名：{'、'.join(u_relays)}"
        ws2.merge_cells(start_row=row_i, start_column=1, end_row=row_i, end_column=7)
        _style_cell(ws2.cell(row_i, 1, meta), font=FONT_BODY, align=ALIGN_LEFT, fill=FILL_SUB)
        row_i += 1
        for a in [x for x in ul if x.gender == "男"] + [x for x in ul if x.gender == "女"]:
            evs = ath_events.get(a.id, [])
            _style_cell(ws2.cell(row_i, 1, "男子" if a.gender == "男" else "女子"))
            _style_cell(ws2.cell(row_i, 2, a.name + ("(测试)" if a.is_exhibition else "")), font=FONT_BOLD)
            for ci in range(5):
                _style_cell(ws2.cell(row_i, 3 + ci, evs[ci] if ci < len(evs) else ""))
            row_i += 1
        row_i += 1
    for col, w in [(1, 8), (2, 16), (3, 18), (4, 18), (5, 18), (6, 18), (7, 18)]:
        ws2.column_dimensions[get_column_letter(col)].width = w

    # Sheet 3: 竞赛日程
    ws3 = wb.create_sheet("竞赛日程")
    ws3.merge_cells("A1:F1")
    ws3["A1"] = f"{meet.name} — 竞赛日程"
    _style_cell(ws3["A1"], font=FONT_TITLE, border=None)

    heats_by_ev = defaultdict(list)
    for h in db.query(Heat).filter(Heat.meet_id == meet.id).order_by(Heat.event_id, Heat.heat_no).all():
        heats_by_ev[h.event_id].append(h)

    session_groups = []
    for ev in events:
        sl = ev.session_label or meet.session_label or ""
        if not session_groups or session_groups[-1][0] != sl:
            session_groups.append((sl, [ev]))
        else:
            session_groups[-1][1].append(ev)

    r3 = 3
    for sl, s_events in session_groups:
        if sl:
            ws3.merge_cells(start_row=r3, start_column=1, end_row=r3, end_column=6)
            _style_cell(ws3.cell(r3, 1, sl), font=FONT_SUB, align=ALIGN_LEFT, fill=FILL_SUB)
            r3 += 1
        for ci, h in enumerate(["序号", "性别", "比赛项目", "赛次", "人数/队数", "组数"], 1):
            _style_cell(ws3.cell(r3, ci, h), font=FONT_HDR, fill=FILL_HDR)
        r3 += 1
        for ev in s_events:
            ev_e = entries_by_ev.get(ev.id, [])
            ev_h = heats_by_ev.get(ev.id, [])
            ulbl = "队" if ev.is_relay else "人"
            _style_cell(ws3.cell(r3, 1, ev.event_no))
            _style_cell(ws3.cell(r3, 2, f"{ev.gender}子" if ev.gender in ("男", "女") else ev.gender))
            _style_cell(ws3.cell(r3, 3, ev.name), align=ALIGN_LEFT)
            _style_cell(ws3.cell(r3, 4, ev.round_type))
            _style_cell(ws3.cell(r3, 5, f"{len(ev_e)}{ulbl}"))
            _style_cell(ws3.cell(r3, 6, "并组" if ev.combined_with_event_id else f"共{len(ev_h)}组"))
            r3 += 1
        r3 += 1
    for col, w in [(1, 8), (2, 10), (3, 24), (4, 10), (5, 14), (6, 12)]:
        ws3.column_dimensions[get_column_letter(col)].width = w

    # Sheet 4: 项目分组表
    ws4 = wb.create_sheet("项目分组表")
    last_col = get_column_letter(lane_count + 1)
    ws4.merge_cells(f"A1:{last_col}1")
    ws4["A1"] = f"{meet.name} — 项目分组表"
    _style_cell(ws4["A1"], font=FONT_TITLE, border=None)

    lanes_by_heat = defaultdict(dict)
    for la in db.query(LaneAssignment).filter(LaneAssignment.meet_id == meet.id).all():
        lanes_by_heat[la.heat_id][la.lane_no] = la

    r = 3
    for ev in events:
        if ev.combined_with_event_id is not None:
            continue
        ev_h = heats_by_ev.get(ev.id, [])
        if not ev_h:
            continue
        ev_e = list(entries_by_ev.get(ev.id, []))
        for sec_ev in events:
            if sec_ev.combined_with_event_id == ev.id:
                ev_e.extend(entries_by_ev.get(sec_ev.id, []))
        ulbl = "队" if ev.is_relay else "人"
        ws4.merge_cells(start_row=r, start_column=1, end_row=r, end_column=lane_count + 1)
        title = (
            f"{ev.event_no}、{ev_h[0].combined_label}    [{len(ev_e)}{ulbl}/{len(ev_h)}组/取{admission}名]"
            if ev_h[0].is_combined and ev_h[0].combined_label
            else f"{ev.event_no}、{format_event_full_name(ev.gender, ev.name)}  {ev.round_type}    [{len(ev_e)}{ulbl}/{len(ev_h)}组/取{admission}名]"
        )
        _style_cell(ws4.cell(r, 1, title), font=FONT_SUB, align=ALIGN_LEFT, fill=FILL_HDR)
        r += 1
        _style_cell(ws4.cell(r, 1, "组/泳道"), font=FONT_HDR, fill=FILL_SUB)
        for ln in range(1, lane_count + 1):
            _style_cell(ws4.cell(r, ln + 1, f"第{ln}道"), font=FONT_HDR, fill=FILL_SUB)
        r += 1
        for heat in ev_h:
            hmap = lanes_by_heat.get(heat.id, {})
            ws4.merge_cells(start_row=r, start_column=1, end_row=r + 1, end_column=1)
            _style_cell(ws4.cell(r, 1, f"{heat.heat_no}组"), font=FONT_BOLD, fill=FILL_SUB)
            for ln in range(1, lane_count + 1):
                la = hmap.get(ln)
                if not la or la.entry_id not in entry_map:
                    _style_cell(ws4.cell(r, ln + 1, ""))
                    _style_cell(ws4.cell(r + 1, ln + 1, ""))
                    continue
                ent = entry_map[la.entry_id]
                u = unit_map.get(ent.unit_id)
                u_str = (u.short_name or u.name) if (use_short and u) else (u.name if u else "")
                fill = FILL_EXH if ent.is_exhibition else None
                ev_tag = ""
                if heat.is_combined and la.event_id in event_map:
                    sev = event_map[la.event_id]
                    ev_tag = f" [{sev.gender}{sev.name}]" if sev.gender in ("男", "女") else f" [{sev.name}]"
                if ent.is_relay_team:
                    top_txt = (ent.relay_team_label or u_str) + ("(测试)" if ent.is_exhibition else "") + ev_tag
                    bot_txt = ""
                else:
                    ath = athlete_map.get(ent.athlete_id)
                    top_txt = (ath.name if ath else "") + ("(测试)" if ent.is_exhibition else "")
                    bot_txt = u_str + ev_tag
                _style_cell(ws4.cell(r, ln + 1, top_txt), font=FONT_BOLD, fill=fill)
                _style_cell(ws4.cell(r + 1, ln + 1, bot_txt), font=FONT_BODY, fill=fill)
            r += 2
        r += 1

    ws4.column_dimensions["A"].width = 10
    for ln in range(1, lane_count + 1):
        ws4.column_dimensions[get_column_letter(ln + 1)].width = 16

    return _save_wb_bytes(wb)


def export_results_book_xlsx(db: Session, meet: Meet) -> bytes:
    """
    Generate 《比赛成绩册.xlsx》 matching 2025 reference's 4 sheets + unit-event points breakdown:
      - 团体总分表
      - 奖牌统计
      - 项目成绩表
      - 项目名次表
      - 单位项目得分分布
    """
    wb = openpyxl.Workbook()

    # 1. 团体总分表
    standings = compute_team_standings(db, meet)
    ws1 = wb.active
    ws1.title = "团体总分表"
    ws1.merge_cells("A1:E1")
    ws1["A1"] = f"{meet.name} — 团体总分(名次)表"
    _style_cell(ws1["A1"], font=FONT_TITLE, border=None)
    for ci, h in enumerate(["名次", "参赛单位", "男子总分", "女子总分", "总分"], 1):
        _style_cell(ws1.cell(3, ci, h), font=FONT_HDR, fill=FILL_HDR)
    for idx, s in enumerate(standings, 1):
        r = 3 + idx
        _style_cell(ws1.cell(r, 1, "取消" if s["disqualified_team"] else (s["rank"] or "-")), font=FONT_BOLD)
        _style_cell(ws1.cell(r, 2, s["unit_name"]), align=ALIGN_LEFT)
        _style_cell(ws1.cell(r, 3, s["men_points"]))
        _style_cell(ws1.cell(r, 4, s["women_points"]))
        _style_cell(ws1.cell(r, 5, s["total_points"]), font=FONT_BOLD)
    for col, w in [(1, 8), (2, 30), (3, 12), (4, 12), (5, 12)]:
        ws1.column_dimensions[get_column_letter(col)].width = w

    # 2. 奖牌统计
    medals = compute_medal_table(db, meet)
    ws2 = wb.create_sheet("奖牌统计")
    ws2.merge_cells("A1:F1")
    ws2["A1"] = f"{meet.name} — 奖牌统计"
    _style_cell(ws2["A1"], font=FONT_TITLE, border=None)
    for ci, h in enumerate(["名次", "参赛单位", "金牌数", "银牌数", "铜牌数", "合计"], 1):
        _style_cell(ws2.cell(3, ci, h), font=FONT_HDR, fill=FILL_HDR)
    for idx, m in enumerate(medals, 1):
        r = 3 + idx
        _style_cell(ws2.cell(r, 1, m["rank"] or "-"))
        _style_cell(ws2.cell(r, 2, m["unit_name"]), align=ALIGN_LEFT)
        _style_cell(ws2.cell(r, 3, m["gold"]), font=FONT_BOLD)
        _style_cell(ws2.cell(r, 4, m["silver"]))
        _style_cell(ws2.cell(r, 5, m["bronze"]))
        _style_cell(ws2.cell(r, 6, m["total"]), font=FONT_BOLD)
    for col, w in [(1, 8), (2, 30), (3, 10), (4, 10), (5, 10), (6, 10)]:
        ws2.column_dimensions[get_column_letter(col)].width = w

    # 3. 项目成绩表 (Reference-aligned: NO 组名次 column, dynamic R.T. / splits / 落后 / 得分 / 备注)
    cfg = parse_meet_config(meet.config_json)
    use_short = bool(cfg.get("use_short_unit_name_in_heats", False))
    pool_tag = "（25米短池）" if meet.pool_length == 25 else ""
    ws3 = wb.create_sheet("项目成绩表")

    events = (
        db.query(Event)
        .filter(Event.meet_id == meet.id, Event.status != "cancelled")
        .order_by(Event.sort_order, Event.event_no)
        .all()
    )
    res_by_eid = {r["event_id"]: r for r in get_all_events_ranked_results(db, meet, include_cancelled=False)}
    ev_results = []
    unit_ev_pts = defaultdict(lambda: defaultdict(float))
    max_cols_used = 7
    r = 3
    for ev in events:
        res = res_by_eid.get(ev.id, {})
        ev_results.append((ev, res))
        items = res.get("items", [])
        if not items:
            continue

        show_rt = bool(res.get("enable_rt"))
        split_dists = res.get("split_distances") or [] if res.get("enable_splits") else []
        show_splits = len(split_dists) > 0
        show_behind = bool(res.get("show_behind"))
        show_points = bool(res.get("has_points"))
        show_remarks = bool(res.get("has_remarks"))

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

        ncols = len(headers)
        max_cols_used = max(max_cols_used, ncols)
        sess_short = res.get("session_short") or ""
        left_top = "，".join(x for x in (sess_short, f"第{ev.event_no}项") if x)
        date_str = res.get("session_date") or ""
        venue_str = f"{res.get('venue') or meet.venue or ''}{pool_tag}"
        hdr_line = f"{left_top}  {res['full_name']}（{ev.round_type}）"
        meta_right = "  ".join(x for x in (date_str, venue_str) if x)
        if meta_right:
            hdr_line += f"    [{meta_right}]"

        ws3.merge_cells(start_row=r, start_column=1, end_row=r, end_column=ncols)
        _style_cell(ws3.cell(r, 1, hdr_line), font=FONT_SUB, align=ALIGN_LEFT, fill=FILL_HDR)
        r += 1
        for ci, h in enumerate(headers, 1):
            _style_cell(ws3.cell(r, ci, h), font=FONT_HDR, fill=FILL_SUB)
        r += 1
        for it in items:
            if it["points"]:
                unit_ev_pts[it["unit_name"]][ev.id] += it["points"]
            fill = FILL_EXH if it["is_exhibition"] else None
            rk_txt = f"{it['overall_rank']}(并)" if (it["overall_rank"] and it.get("is_tied")) else (it["overall_rank"] or "")
            hl = f"{it['heat_no']}/{it['lane_no']}" if it.get("heat_no") else ""
            if it.get("is_relay_team"):
                unit_txt = it.get("name") or it.get("unit_name") or ""
                ath_txt = "、".join(m.get("name", "") for m in (it.get("relay_members") or []) if m.get("name"))
            else:
                unit_txt = (it.get("unit_short_name") or it.get("unit_name") or "") if use_short else (it.get("unit_name") or "")
                ath_txt = it.get("name") or ""

            col_i = 1
            _style_cell(ws3.cell(r, col_i, rk_txt), font=FONT_BOLD, fill=fill)
            col_i += 1
            _style_cell(ws3.cell(r, col_i, hl), fill=fill)
            col_i += 1
            _style_cell(ws3.cell(r, col_i, unit_txt), align=ALIGN_LEFT, fill=fill)
            col_i += 1
            _style_cell(ws3.cell(r, col_i, ath_txt), font=FONT_BOLD, align=ALIGN_LEFT, fill=fill)
            col_i += 1
            if show_rt:
                _style_cell(ws3.cell(r, col_i, it.get("reaction_time_str") or ""), fill=fill)
                col_i += 1
            if show_splits:
                sp_map = {int(s["distance"]): s for s in (it.get("splits") or []) if s.get("distance")}
                for d in split_dists:
                    sp = sp_map.get(d)
                    sp_txt = ""
                    if sp:
                        sp_txt = sp.get("cum_str") or ""
                        if sp.get("lap_str"):
                            sp_txt += f"\n({sp['lap_str']})"
                    _style_cell(ws3.cell(r, col_i, sp_txt), fill=fill)
                    col_i += 1
                ws3.row_dimensions[r].height = 28
            _style_cell(ws3.cell(r, col_i, it["result_time_str"]), font=FONT_BOLD, fill=fill)
            col_i += 1
            if show_behind:
                _style_cell(ws3.cell(r, col_i, it.get("behind_str") or ""), fill=fill)
                col_i += 1
            if show_points:
                _style_cell(ws3.cell(r, col_i, it["points"] if it["points"] else ""), fill=fill)
                col_i += 1
            if show_remarks:
                _style_cell(ws3.cell(r, col_i, it["remark"]), align=ALIGN_LEFT, fill=fill)
                col_i += 1
            r += 1
        r += 1

    ws3.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_cols_used)
    ws3["A1"] = f"{meet.name} — 比赛项目(名次)成绩表"
    _style_cell(ws3["A1"], font=FONT_TITLE, border=None)
    ws3.column_dimensions["A"].width = 8
    ws3.column_dimensions["B"].width = 9
    ws3.column_dimensions["C"].width = 24
    ws3.column_dimensions["D"].width = 18
    for col in range(5, max_cols_used + 1):
        ws3.column_dimensions[get_column_letter(col)].width = 13

    # 4. 项目名次表 (Top-8 horizontal matrix bucketed by actual rank 1..8)
    ws4 = wb.create_sheet("项目名次表")
    ws4.merge_cells("A1:J1")
    ws4["A1"] = f"{meet.name} — 比赛项目(名次)统计表"
    _style_cell(ws4["A1"], font=FONT_TITLE, border=None)
    for ci, h in enumerate(["项目", "性别", "第一名", "第二名", "第三名", "第四名", "第五名", "第六名", "第七名", "第八名"], 1):
        _style_cell(ws4.cell(3, ci, h), font=FONT_HDR, fill=FILL_HDR)
    r = 4
    for ev, res in ev_results:
        eff_adm = res.get("effective_admission", 8)
        by_rank: Dict[int, List[dict]] = defaultdict(list)
        for it in res.get("items", []):
            if not it["is_exhibition"] and it["overall_rank"] and 1 <= it["overall_rank"] <= min(8, eff_adm):
                by_rank[it["overall_rank"]].append(it)
        ws4.merge_cells(start_row=r, start_column=1, end_row=r + 2, end_column=1)
        ws4.merge_cells(start_row=r, start_column=2, end_row=r + 2, end_column=2)
        _style_cell(ws4.cell(r, 1, ev.name), font=FONT_BOLD)
        _style_cell(ws4.cell(r, 2, f"{ev.gender}子" if ev.gender in ("男", "女") else ev.gender))
        for rank_no in range(1, 9):
            col_i = 2 + rank_no
            bucket = by_rank.get(rank_no, [])
            if bucket:
                names_s = " / ".join(it["name"] for it in bucket)
                if len(bucket) > 1:
                    names_s += "(并)"
                units_s = " / ".join(it["unit_short_name"] for it in bucket)
                times_s = " / ".join(it["result_time_str"] for it in bucket)
                _style_cell(ws4.cell(r, col_i, names_s), font=FONT_BOLD)
                _style_cell(ws4.cell(r + 1, col_i, units_s))
                _style_cell(ws4.cell(r + 2, col_i, times_s))
            else:
                for dr in range(3):
                    _style_cell(ws4.cell(r + dr, col_i, ""))
        r += 3
    for col, w in [(1, 20), (2, 8)] + [(c, 15) for c in range(3, 11)]:
        ws4.column_dimensions[get_column_letter(col)].width = w

    # 5. 单位项目得分分布 (Suomei 单位项目分数分布 parity!)
    ws5 = wb.create_sheet("单位项目得分分布")
    ws5.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(events) + 3)
    ws5["A1"] = f"{meet.name} — 单位项目得分分布表"
    _style_cell(ws5["A1"], font=FONT_TITLE, border=None)
    _style_cell(ws5.cell(3, 1, "名次"), font=FONT_HDR, fill=FILL_HDR)
    _style_cell(ws5.cell(3, 2, "参赛单位"), font=FONT_HDR, fill=FILL_HDR)
    _style_cell(ws5.cell(3, 3, "总分"), font=FONT_HDR, fill=FILL_HDR)
    for idx, ev in enumerate(events, 4):
        lbl = f"{ev.gender}{ev.name}" if ev.gender in ("男", "女") else ev.name
        _style_cell(ws5.cell(3, idx, lbl), font=FONT_HDR, fill=FILL_HDR)
    for ri, s in enumerate(standings, 4):
        rk_disp = "取消" if s["disqualified_team"] else (s["rank"] or "-")
        _style_cell(ws5.cell(ri, 1, rk_disp))
        _style_cell(ws5.cell(ri, 2, s["unit_name"]), align=ALIGN_LEFT)
        _style_cell(ws5.cell(ri, 3, s["total_points"]), font=FONT_BOLD)
        for ci, ev in enumerate(events, 4):
            val = unit_ev_pts[s["unit_name"]].get(ev.id, 0.0)
            _style_cell(ws5.cell(ri, ci, round(val, 2) if val else ""))
    ws5.column_dimensions["A"].width = 7
    ws5.column_dimensions["B"].width = 26
    ws5.column_dimensions["C"].width = 9

    return _save_wb_bytes(wb)


def export_awards_xlsx(db: Session, meet: Meet, max_rank: int = 8) -> bytes:
    """Generate 《获奖名单汇总表.xlsx》 with student IDs for certificates & SCUT Zongce bonus."""
    wb = openpyxl.Workbook()
    awards = get_awards_list(db, meet, max_rank=max_rank)

    # Sheet 1: 个人获奖名单
    ws1 = wb.active
    ws1.title = "个人获奖名单"
    for ci, h in enumerate(["项目序号", "比赛项目", "名次", "姓名", "学号", "学院/单位", "成绩", "得分"], 1):
        _style_cell(ws1.cell(1, ci, h), font=FONT_HDR, fill=FILL_HDR)
    for ri, a in enumerate(awards["individual_awards"], 2):
        _style_cell(ws1.cell(ri, 1, a["event_no"]))
        _style_cell(ws1.cell(ri, 2, a["event_name"]), align=ALIGN_LEFT)
        _style_cell(ws1.cell(ri, 3, a["rank_label"]), font=FONT_BOLD)
        _style_cell(ws1.cell(ri, 4, a["name"]), font=FONT_BOLD)
        _style_cell(ws1.cell(ri, 5, a["student_id"]))
        _style_cell(ws1.cell(ri, 6, a["unit_name"]), align=ALIGN_LEFT)
        _style_cell(ws1.cell(ri, 7, a["result_time_str"]))
        _style_cell(ws1.cell(ri, 8, a["points"]))
    for col, w in [(1, 10), (2, 20), (3, 10), (4, 14), (5, 18), (6, 28), (7, 12), (8, 8)]:
        ws1.column_dimensions[get_column_letter(col)].width = w

    # Sheet 2: 接力获奖名单 (expanded per member for easy Zongce & cert printing!)
    ws2 = wb.create_sheet("接力获奖名单")
    for ci, h in enumerate(["项目序号", "比赛项目", "名次", "学院/队伍", "队员姓名", "学号", "成绩", "得分"], 1):
        _style_cell(ws2.cell(1, ci, h), font=FONT_HDR, fill=FILL_HDR)
    ri = 2
    for a in awards["relay_awards"]:
        mems = a.get("relay_members") or [{"name": "", "student_id": ""}]
        for m in mems:
            _style_cell(ws2.cell(ri, 1, a["event_no"]))
            _style_cell(ws2.cell(ri, 2, a["event_name"]), align=ALIGN_LEFT)
            _style_cell(ws2.cell(ri, 3, a["rank_label"]), font=FONT_BOLD)
            _style_cell(ws2.cell(ri, 4, a["name"] or a["unit_name"]), align=ALIGN_LEFT)
            _style_cell(ws2.cell(ri, 5, m.get("name", "")), font=FONT_BOLD)
            _style_cell(ws2.cell(ri, 6, m.get("student_id", "")))
            _style_cell(ws2.cell(ri, 7, a["result_time_str"]))
            _style_cell(ws2.cell(ri, 8, a["points"]))
            ri += 1
    for col, w in [(1, 10), (2, 22), (3, 10), (4, 26), (5, 14), (6, 18), (7, 12), (8, 8)]:
        ws2.column_dimensions[get_column_letter(col)].width = w

    # Sheet 3: 团体前八
    ws3 = wb.create_sheet("团体总分获奖")
    for ci, h in enumerate(["名次", "参赛单位", "男子总分", "女子总分", "总分"], 1):
        _style_cell(ws3.cell(1, ci, h), font=FONT_HDR, fill=FILL_HDR)
    for ri, a in enumerate(awards["team_awards"], 2):
        _style_cell(ws3.cell(ri, 1, a["rank_label"]), font=FONT_BOLD)
        _style_cell(ws3.cell(ri, 2, a["unit_name"]), align=ALIGN_LEFT)
        _style_cell(ws3.cell(ri, 3, a["men_points"]))
        _style_cell(ws3.cell(ri, 4, a["women_points"]))
        _style_cell(ws3.cell(ri, 5, a["total_points"]), font=FONT_BOLD)
    for col, w in [(1, 10), (2, 30), (3, 12), (4, 12), (5, 12)]:
        ws3.column_dimensions[get_column_letter(col)].width = w

    # Sheet 4: 全体参赛人员名单 (for Zongce participation verification!)
    ws4 = wb.create_sheet("全体参赛运动员(综测核对)")
    for ci, h in enumerate(["序号", "学院/单位", "学号", "姓名", "性别", "组别/备注"], 1):
        _style_cell(ws4.cell(1, ci, h), font=FONT_HDR, fill=FILL_HDR)
    units = {u.id: u for u in db.query(Unit).filter(Unit.meet_id == meet.id).all()}
    athletes = db.query(Athlete).filter(Athlete.meet_id == meet.id).order_by(Athlete.unit_id, Athlete.gender, Athlete.id).all()
    for ri, a in enumerate(athletes, 2):
        _style_cell(ws4.cell(ri, 1, ri - 1))
        _style_cell(ws4.cell(ri, 2, units[a.unit_id].name if a.unit_id in units else ""), align=ALIGN_LEFT)
        _style_cell(ws4.cell(ri, 3, a.student_id))
        _style_cell(ws4.cell(ri, 4, a.name), font=FONT_BOLD)
        _style_cell(ws4.cell(ri, 5, a.gender))
        _style_cell(ws4.cell(ri, 6, "测试" if a.is_exhibition else "阳光组"))
    for col, w in [(1, 8), (2, 28), (3, 18), (4, 14), (5, 8), (6, 14)]:
        ws4.column_dimensions[get_column_letter(col)].width = w

    return _save_wb_bytes(wb)


def export_registration_template_xlsx(db: Session, meet: Meet) -> bytes:
    """Export a clean, modern Suomei-compatible .xlsx registration template with event dropdowns."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "报名表"

    ws.merge_cells("A1:L1")
    ws["A1"] = f"{meet.name}报名表"
    _style_cell(ws["A1"], font=FONT_TITLE, border=None)
    ws.row_dimensions[1].height = 28

    meta_labels = ["参赛单位：", "领  队：", "教  练：", "工作人员：", "联系方式：", "比赛组别："]
    for idx, lbl in enumerate(meta_labels, 3):
        _style_cell(ws.cell(idx, 1, lbl), font=FONT_HDR, align=ALIGN_LEFT, fill=FILL_SUB)
        ws.merge_cells(start_row=idx, start_column=3, end_row=idx, end_column=6)
        _style_cell(ws.cell(idx, 3, "阳光组" if "组别" in lbl else ""), align=ALIGN_LEFT)

    # Men block
    men_headers = ["ID号", "男子姓名", "参赛项目1", "参赛项目2", "参赛项目3", "参赛项目4", "参赛项目5", "类型", "出生日期", "身高", "体重", "骨龄"]
    for ci, h in enumerate(men_headers, 1):
        _style_cell(ws.cell(9, ci, h), font=FONT_HDR, fill=FILL_HDR)
    for r in range(10, 20):
        for ci in range(1, 13):
            _style_cell(ws.cell(r, ci, ""))

    # Women block
    women_headers = ["ID号", "女子姓名", "参赛项目1", "参赛项目2", "参赛项目3", "参赛项目4", "参赛项目5", "类型", "出生日期", "身高", "体重", "骨龄"]
    for ci, h in enumerate(women_headers, 1):
        _style_cell(ws.cell(21, ci, h), font=FONT_HDR, fill=FILL_HDR)
    for r in range(22, 32):
        for ci in range(1, 13):
            _style_cell(ws.cell(r, ci, ""))

    # Event dropdowns from current meet events (individual events for athlete rows + dedicated unit relay section below)
    events = db.query(Event).filter(Event.meet_id == meet.id, Event.status != "cancelled").order_by(Event.sort_order).all()
    men_evs = sorted(set(e.name for e in events if not e.is_relay and e.gender in ("男", "混合")))
    women_evs = sorted(set(e.name for e in events if not e.is_relay and e.gender in ("女", "混合")))
    relay_evs = [e for e in events if e.is_relay]
    if men_evs or women_evs:
        ws_list = wb.create_sheet("_项目列表")
        ws_list.sheet_state = "hidden"
        for idx, nm in enumerate(men_evs, 1):
            ws_list.cell(idx, 1, nm)
        for idx, nm in enumerate(women_evs, 1):
            ws_list.cell(idx, 2, nm)
        if men_evs:
            dv_m = DataValidation(type="list", formula1=f"='_项目列表'!$A$1:$A${len(men_evs)}", allow_blank=True)
            ws.add_data_validation(dv_m)
            dv_m.add("C10:G19")
        if women_evs:
            dv_w = DataValidation(type="list", formula1=f"='_项目列表'!$B$1:$B${len(women_evs)}", allow_blank=True)
            ws.add_data_validation(dv_w)
            dv_w.add("C22:G31")

    dv_t = DataValidation(type="list", formula1='"比赛,测试"', allow_blank=True)
    ws.add_data_validation(dv_t)
    dv_t.add("H10:H19")
    dv_t.add("H22:H31")

    cur_r = 34
    if relay_evs:
        ws.merge_cells(start_row=cur_r, start_column=1, end_row=cur_r, end_column=6)
        _style_cell(
            ws.cell(cur_r, 1, "接力项目报名（以单位为单位报名，无需填写具体棒次人选，开赛前另行提交）"),
            font=FONT_HDR,
            align=ALIGN_LEFT,
            fill=FILL_SUB,
            border=None,
        )
        cur_r += 1
        relay_headers = ["性别", "接力项目", "报队数(填1/2或留空)", "类型", "报名成绩(可选)"]
        for ci, h in enumerate(relay_headers, 1):
            _style_cell(ws.cell(cur_r, ci, h), font=FONT_HDR, fill=FILL_HDR)
        cur_r += 1
        rel_start_r = cur_r
        for rev in relay_evs:
            g_lbl = "男子" if rev.gender == "男" else ("女子" if rev.gender == "女" else rev.gender)
            _style_cell(ws.cell(cur_r, 1, g_lbl))
            _style_cell(ws.cell(cur_r, 2, rev.name), align=ALIGN_LEFT)
            _style_cell(ws.cell(cur_r, 3, ""))
            _style_cell(ws.cell(cur_r, 4, "比赛"))
            _style_cell(ws.cell(cur_r, 5, ""))
            cur_r += 1
        dv_t.add(f"D{rel_start_r}:D{cur_r - 1}")
        cur_r += 1

    _style_cell(ws.cell(cur_r, 1, "填报说明："), font=FONT_HDR, align=ALIGN_LEFT, border=None)
    _style_cell(ws.cell(cur_r + 1, 1, "1. 请直接填写学院规范全称、领队及联系方式；如需更多行可自由插入行。"), align=ALIGN_LEFT, border=None)
    _style_cell(ws.cell(cur_r + 2, 1, "2. 个人参赛项目可直接点击下拉框选择；“类型”不填默认为比赛，专业/测试选手请填“测试”。"), align=ALIGN_LEFT, border=None)
    _style_cell(ws.cell(cur_r + 3, 1, "3. 接力项目只需在下方接力报名区填写报队数，具体上场队员和棒次在接力场次开赛前提交即可（须在本次报名名单中）。"), align=ALIGN_LEFT, border=None)

    for col, w in [(1, 16), (2, 12), (3, 18), (4, 18), (5, 18), (6, 18), (7, 18), (8, 10), (9, 12), (10, 8), (11, 8), (12, 8)]:
        ws.column_dimensions[get_column_letter(col)].width = w

    return _save_wb_bytes(wb)
