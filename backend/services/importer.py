import io
import json
import os
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
import xlrd
from sqlalchemy.orm import Session

from backend.models import Athlete, CompetitionGroup, Entry, Event, Meet, Unit
from backend.schemas import format_event_full_name, parse_meet_config
from backend.services.scoring import parse_time_to_ms


# Standard university short-distance 19-event swimming schedule template
UNIVERSITY_STANDARD_EVENTS = [
    (1, "男", "50米自由泳", "自由泳", 50, False),
    (2, "女", "50米自由泳", "自由泳", 50, False),
    (3, "男", "50米蝶泳", "蝶泳", 50, False),
    (4, "女", "50米蝶泳", "蝶泳", 50, False),
    (5, "男", "50米蛙泳", "蛙泳", 50, False),
    (6, "女", "50米蛙泳", "蛙泳", 50, False),
    (7, "男", "50米仰泳", "仰泳", 50, False),
    (8, "女", "50米仰泳", "仰泳", 50, False),
    (9, "男", "100米自由泳", "自由泳", 100, False),
    (10, "女", "100米自由泳", "自由泳", 100, False),
    (11, "男", "100米蝶泳", "蝶泳", 100, False),
    (12, "男", "100米蛙泳", "蛙泳", 100, False),
    (13, "女", "100米蛙泳", "蛙泳", 100, False),
    (14, "男", "100米仰泳", "仰泳", 100, False),
    (15, "女", "100米仰泳", "仰泳", 100, False),
    (16, "男", "4×50米自由泳接力", "自由泳", 200, True),
    (17, "女", "4×50米自由泳接力", "自由泳", 200, True),
    (18, "男", "4×50米混合泳接力", "混合泳", 200, True),
    (19, "女", "4×50米混合泳接力", "混合泳", 200, True),
]

COMMON_UNIT_SHORT_NAMES = {
    "材料科学与工程学院": "材料学院",
    "机械与汽车工程学院": "机械学院",
    "土木与交通学院": "土交学院",
    "计算机科学与工程学院": "计算机学院",
    "自动化科学与工程学院": "自动化学院",
    "电子与信息学院": "电信学院",
    "轻工科学与工程学院": "轻工学院",
    "化学与化工学院": "化工学院",
    "食品科学与工程学院": "食品学院",
    "物理与光电学院": "物理学院",
    "环境与能源学院": "环能学院",
    "生物工程与科学学院": "生物学院",
    "生物科学与工程学院": "生物学院",
    "经济与金融学院": "经金学院",
    "工商管理学院": "工商学院",
    "公共管理学院": "公管学院",
    "法学院（知识产权学院）": "法学院",
}


def normalize_cell(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, float):
        if val.is_integer():
            return str(int(val)).strip()
        return str(val).strip()
    return str(val).strip()


def normalize_event_name(raw: str) -> str:
    """Normalize diverse user-entered event strings into standard canonical names."""
    s = re.sub(r"\s+", "", str(raw or "").strip())
    if not s:
        return ""
    # Strip leading gender prefix
    s = re.sub(r"^(男子|女子|男女混合|混合|男|女)", "", s)
    # Normalize relay separators
    s = s.replace("*", "×").replace("x", "×").replace("X", "×").replace("＊", "×")
    # Fix common typos
    s = s.replace("自游泳", "自由泳").replace("自由游", "自由泳").replace("蛙游", "蛙泳")
    s = s.replace("仰游", "仰泳").replace("蝶游", "蝶泳")
    s = s.replace("M", "米").replace("m", "米")
    # Fix missing 米 in relay & individual (prevent partial-digit backtracking!)
    s = re.sub(r"^(4×\d+)(?![\d米])", r"\1米", s)
    s = re.sub(r"^(\d+)(?![\d米×])", r"\1米", s)
    # Expand short single-char stroke aliases (e.g. 50蝶 -> 50米蝶泳, 100自 -> 100米自由泳, 4×50米自接 -> 4×50米自由泳接力)
    short_stroke = {"自": "自由泳", "蛙": "蛙泳", "仰": "仰泳", "蝶": "蝶泳", "混": "混合泳"}
    m_ind = re.fullmatch(r"(\d+米)([自蛙仰蝶混])", s)
    if m_ind:
        s = m_ind.group(1) + short_stroke[m_ind.group(2)]
    m_rel = re.fullmatch(r"(4×\d+米)([自混])(?:接|接力)?", s)
    if m_rel:
        s = m_rel.group(1) + short_stroke[m_rel.group(2)] + "接力"
    # Expand common Suomei abbreviations
    abbrev = {
        "4×50米自接": "4×50米自由泳接力",
        "4×50米混接": "4×50米混合泳接力",
        "4×100米自接": "4×100米自由泳接力",
        "4×100米混接": "4×100米混合泳接力",
        "4×200米自接": "4×200米自由泳接力",
        "4×50米自由泳": "4×50米自由泳接力",
        "4×50米混合泳": "4×50米混合泳接力",
        "4×100米自由泳": "4×100米自由泳接力",
        "4×100米混合泳": "4×100米混合泳接力",
        "4×200米自由泳": "4×200米自由泳接力",
    }
    if s in abbrev:
        s = abbrev[s]
    return s


def normalize_unit_name(raw_unit: str, fallback_filename: str = "", strip_prefix: str = "") -> Tuple[str, str]:
    """Return (canonical_full_name, suggested_short_name)."""
    u = re.sub(r"\s+", "", (raw_unit or "").strip())
    if not u and fallback_filename:
        # Infer college/organization name from filename or parent folder
        fn = fallback_filename
        m = re.search(r"([\u4e00-\u9fff（）()]+?(?:学院|书院|系|部|中心|俱乐部|队)(?:（[\u4e00-\u9fff]+）)?)", fn)
        if m:
            u = m.group(1)
            # Clean leading competition title remnants
            u = re.sub(r"^(?:20\d\d年?)?(?:[\u4e00-\u9fff]*?杯)?(?:游泳)?(?:挑战赛|锦标赛|运动会|比赛)?(?:报名表?|报名)?[+\-—_]*", "", u)
    if strip_prefix and u.startswith(strip_prefix) and len(u) > len(strip_prefix):
        u = u[len(strip_prefix):]
    u = u.strip("+-—_ ")
    short = COMMON_UNIT_SHORT_NAMES.get(u, u)
    return u, short


def infer_event_meta(name: str) -> Tuple[str, int, bool]:
    """Infer (stroke, distance, is_relay) from normalized event name."""
    is_relay = "接力" in name or "×" in name
    stroke = "其他"
    for st in ("自由泳", "仰泳", "蛙泳", "蝶泳", "混合泳"):
        if st in name:
            stroke = st
            break
    if is_relay:
        m = re.search(r"(\d+)×(\d+)", name)
        dist = int(m.group(1)) * int(m.group(2)) if m else 200
    else:
        m = re.search(r"(\d+)", name)
        dist = int(m.group(1)) if m else 50
    return stroke, dist, is_relay


def read_excel_sheets_from_bytes(filename: str, content: bytes) -> Dict[str, List[List[str]]]:
    """Pure-Python reader for both .xlsx (openpyxl) and .xls (xlrd). Zero Office COM dependency."""
    lower = filename.lower()
    sheets: Dict[str, List[List[str]]] = {}
    if lower.endswith(".xlsx") or lower.endswith(".xlsm"):
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
        for sn in wb.sheetnames:
            if sn.startswith("_"):
                continue
            ws = wb[sn]
            rows = []
            max_c = min(ws.max_column or 15, 20)
            for r in range(1, (ws.max_row or 0) + 1):
                rows.append([normalize_cell(ws.cell(r, c).value) for c in range(1, max_c + 1)])
            sheets[sn] = rows
    elif lower.endswith(".xls"):
        wb = xlrd.open_workbook(file_contents=content)
        for sn in wb.sheet_names():
            ws = wb.sheet_by_name(sn)
            rows = []
            max_c = min(ws.ncols, 20)
            for r in range(ws.nrows):
                rows.append([normalize_cell(ws.cell_value(r, c)) for c in range(max_c)])
            sheets[sn] = rows
    else:
        raise ValueError(f"不支持的文件格式: {filename}（仅支持 .xls / .xlsx）")
    return sheets


def parse_suomei_workbook(
    rel_name: str,
    sheets: Dict[str, List[List[str]]],
    strip_prefix: str = "",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    """
    Parse one Suomei-format Excel workbook (supports 1..N sheets, male/female blocks,
    inherited unit names across sheets, sparse event columns, exhibition group detection).
    Returns (athletes_rows, units_meta, parse_notes).
    """
    athletes: List[Dict[str, Any]] = []
    units_meta: List[Dict[str, Any]] = []
    notes: List[str] = []

    file_unit_raw = ""
    file_leader = ""
    file_coach = ""
    file_staff = ""
    file_contact = ""

    for sn, rows in sheets.items():
        unit_raw = ""
        group_raw = ""
        leader = ""
        coach = ""
        staff = ""
        contact = ""
        gender: Optional[str] = None
        name_col: int = 1
        sid_col: int = 0
        sheet_athletes: List[Dict[str, Any]] = []

        for ri, cells in enumerate(rows, 1):
            if not any(cells):
                continue
            c0 = re.sub(r"\s+", "", cells[0])
            # Locate first non-empty metadata value in cols 1..6
            meta_val = ""
            for x in cells[1:7]:
                if x:
                    meta_val = x
                    break

            if c0.startswith("参赛单位"):
                unit_raw = meta_val
                if unit_raw and not file_unit_raw:
                    file_unit_raw = unit_raw
                continue
            if c0.startswith("领队"):
                leader = meta_val
                if leader and not file_leader:
                    file_leader = leader
                continue
            if c0.startswith("教练"):
                coach = meta_val
                if coach and not file_coach:
                    file_coach = coach
                continue
            if c0.startswith("工作人员"):
                staff = meta_val
                if staff and not file_staff:
                    file_staff = staff
                continue
            if c0.startswith("联系方式") or c0.startswith("联系电话"):
                contact = meta_val
                if contact and not file_contact:
                    file_contact = contact
                continue
            if c0.startswith("比赛组别") or c0.startswith("组别"):
                group_raw = meta_val
                continue

            # Detect male/female table header row even if shifted right by a leading 序号 column
            detected_header = False
            for ci in range(min(5, len(cells))):
                c_clean = re.sub(r"\s+", "", cells[ci])
                if "男子姓名" in c_clean or c_clean == "男子":
                    gender = "男"
                    name_col = ci
                    sid_col = ci - 1 if ci >= 1 else -1
                    # Prefer explicit 学号/ID column if present to the left of name_col
                    for sci in range(ci):
                        sc_clean = re.sub(r"\s+", "", cells[sci])
                        if any(k in sc_clean for k in ("学号", "ID", "编号", "证号")):
                            sid_col = sci
                            break
                    detected_header = True
                    break
                if "女子姓名" in c_clean or c_clean == "女子":
                    gender = "女"
                    name_col = ci
                    sid_col = ci - 1 if ci >= 1 else -1
                    for sci in range(ci):
                        sc_clean = re.sub(r"\s+", "", cells[sci])
                        if any(k in sc_clean for k in ("学号", "ID", "编号", "证号")):
                            sid_col = sci
                            break
                    detected_header = True
                    break
            if detected_header:
                continue

            if c0.startswith("电子报名补充说明") or c0.startswith("备注") or c0.startswith("填报说明") or "索美软件" in "".join(cells):
                gender = None
                continue

            if gender in ("男", "女"):
                sid = cells[sid_col] if (0 <= sid_col < len(cells)) else ""
                name = re.sub(r"\s+", "", cells[name_col]) if len(cells) > name_col else ""
                if not name or name in ("男子姓名", "女子姓名", "姓名"):
                    continue
                ev_start = name_col + 1
                ev_end = ev_start + 5
                raw_evs = [cells[i] for i in range(ev_start, min(ev_end, len(cells))) if cells[i]]
                norm_evs = []
                ev_changes = []
                for re_ev in raw_evs:
                    ne = normalize_event_name(re_ev)
                    if ne:
                        norm_evs.append(ne)
                        if ne != re_ev:
                            ev_changes.append(f"{re_ev}→{ne}")

                atype = cells[ev_end] if len(cells) > ev_end else ""
                birth_date = cells[ev_end + 1] if len(cells) > ev_end + 1 else ""
                height = cells[ev_end + 2] if len(cells) > ev_end + 2 else ""
                weight = cells[ev_end + 3] if len(cells) > ev_end + 3 else ""
                bone_age = cells[ev_end + 4] if len(cells) > ev_end + 4 else ""

                eff_unit_raw = unit_raw or file_unit_raw
                unit_name, short_name = normalize_unit_name(eff_unit_raw, rel_name, strip_prefix=strip_prefix)
                if not eff_unit_raw and unit_name:
                    notes.append(f"{rel_name} [{sn}] 单位栏为空，已从文件名推断为「{unit_name}」")

                is_exh = any(kw in (group_raw + " " + atype) for kw in ("测试", "专业", "特招", "高水平"))
                eff_group = group_raw.strip() if group_raw.strip() else "阳光组"
                if eff_group == "阳光杯":
                    eff_group = "阳光组"
                    notes.append(f"{rel_name} [{sn}] 组别「阳光杯」已规范为「阳光组」")

                sheet_athletes.append({
                    "source_file": rel_name,
                    "source_sheet": sn,
                    "unit_name": unit_name or "未命名单位",
                    "unit_short_name": short_name or unit_name or "未命名单位",
                    "group_name": eff_group,
                    "is_exhibition": is_exh,
                    "student_id": sid,
                    "name": name,
                    "gender": gender,
                    "raw_events": raw_evs,
                    "events": norm_evs,
                    "event_normalizations": ev_changes,
                    "type_raw": atype,
                    "birth_date": birth_date,
                    "height": height,
                    "weight": weight,
                    "bone_age": bone_age,
                })

        if sheet_athletes:
            eff_u_raw = unit_raw or file_unit_raw
            u_name, u_short = normalize_unit_name(eff_u_raw, rel_name, strip_prefix=strip_prefix)
            units_meta.append({
                "unit_name": u_name or "未命名单位",
                "short_name": u_short or u_name or "未命名单位",
                "leader": leader or file_leader,
                "coach": coach or file_coach,
                "staff": staff or file_staff,
                "contact": contact or file_contact,
            })
            athletes.extend(sheet_athletes)

    return athletes, units_meta, list(dict.fromkeys(notes))


def preview_and_audit_workbooks(
    db: Session,
    meet: Meet,
    files: List[Tuple[str, bytes]],
    strip_prefix: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Parse multiple Excel workbooks, deduplicate identical rows across sheets/files,
    and run full competition rule audit against `meet` config and events.
    """
    cfg = parse_meet_config(meet.config_json)
    eff_prefix = strip_prefix if strip_prefix is not None else cfg.get("strip_school_prefix", "")

    meet_events = (
        db.query(Event)
        .filter(Event.meet_id == meet.id)
        .order_by(Event.sort_order, Event.event_no)
        .all()
    )
    valid_event_set = {(e.gender, e.name): e for e in meet_events}

    all_raw_athletes: List[Dict[str, Any]] = []
    units_merged: Dict[str, Dict[str, Any]] = {}
    parse_notes: List[str] = []
    file_reports: List[Dict[str, Any]] = []

    for rel_name, content in files:
        try:
            sheets = read_excel_sheets_from_bytes(rel_name, content)
            aths, u_metas, notes = parse_suomei_workbook(rel_name, sheets, strip_prefix=eff_prefix)
            all_raw_athletes.extend(aths)
            parse_notes.extend(notes)
            for um in u_metas:
                un = um["unit_name"]
                if un not in units_merged:
                    units_merged[un] = dict(um)
                else:
                    for k in ("leader", "coach", "staff", "contact"):
                        if not units_merged[un].get(k) and um.get(k):
                            units_merged[un][k] = um[k]
            file_reports.append({
                "file": rel_name,
                "status": "ok",
                "raw_rows": len(aths),
                "units": sorted(set(a["unit_name"] for a in aths)),
            })
        except Exception as exc:
            file_reports.append({
                "file": rel_name,
                "status": "error",
                "error": str(exc),
                "raw_rows": 0,
                "units": [],
            })

    # Deduplicate identical athletes across sheets/files, while merging complementary events when split across rows/sheets
    deduped: List[Dict[str, Any]] = []
    duplicates: List[Dict[str, Any]] = []
    seen: Dict[Tuple, Dict[str, Any]] = {}

    for a in all_raw_athletes:
        key = (a["unit_name"], a["gender"], a["name"], a["student_id"], a["is_exhibition"])
        if key in seen:
            existing = seen[key]
            new_evs = [ev for ev in a["events"] if ev not in existing["events"]]
            if new_evs:
                existing["events"].extend(new_evs)
                existing["raw_events"].extend(a["raw_events"])
                existing["event_normalizations"].extend(a["event_normalizations"])
                parse_notes.append(
                    f"「{a['unit_name']}」{a['name']} 在 {a['source_file']} [{a['source_sheet']}] 的附加报项（{'、'.join(new_evs)}）已自动合并"
                )
            else:
                duplicates.append({
                    "unit_name": a["unit_name"],
                    "name": a["name"],
                    "gender": a["gender"],
                    "student_id": a["student_id"],
                    "source_file": a["source_file"],
                    "source_sheet": a["source_sheet"],
                    "kept_from": f"{existing['source_file']} [{existing['source_sheet']}]",
                })
        else:
            seen[key] = a
            deduped.append(a)

    # Rule auditing
    max_ind = int(cfg.get("max_individual_events_per_athlete", 2))
    max_unit_ev = int(cfg.get("max_athletes_per_unit_event", 2))
    min_entries = int(cfg.get("min_entries_to_hold", 3))

    warnings: List[Dict[str, Any]] = []
    normalization_logs: List[Dict[str, Any]] = []

    for fr in file_reports:
        if fr["status"] == "error":
            warnings.append({
                "level": "error",
                "code": "FILE_READ_ERROR",
                "message": f"文件「{fr['file']}」读取失败：{fr.get('error', '')}",
            })
        elif fr["raw_rows"] == 0:
            warnings.append({
                "level": "warning",
                "code": "EMPTY_WORKBOOK",
                "message": f"文件「{fr['file']}」未识别到任何运动员报名行，请核对是否为空表或表头格式不符",
            })

    if duplicates:
        # Group duplicates by unit/file for cleaner display
        by_dup_unit = defaultdict(int)
        for d in duplicates:
            by_dup_unit[d["unit_name"]] += 1
        for un, cnt in by_dup_unit.items():
            warnings.append({
                "level": "info",
                "code": "DUPLICATE_REMOVED",
                "message": f"「{un}」检测到 {cnt} 条重复报名行（跨 Sheet 或重复文件），已自动去重",
            })

    # Per-athlete checks
    unit_ev_official: Dict[Tuple[str, str, str], List[str]] = defaultdict(list)
    unit_ev_exh: Dict[Tuple[str, str, str], List[str]] = defaultdict(list)
    event_official_counts: Dict[Tuple[str, str], int] = defaultdict(int)
    event_exh_counts: Dict[Tuple[str, str], int] = defaultdict(int)
    relay_official_units: Dict[Tuple[str, str], Dict[str, List[str]]] = defaultdict(lambda: defaultdict(list))
    relay_exh_units: Dict[Tuple[str, str], Dict[str, List[str]]] = defaultdict(lambda: defaultdict(list))

    for a in deduped:
        if a["event_normalizations"]:
            normalization_logs.append({
                "unit_name": a["unit_name"],
                "name": a["name"],
                "changes": a["event_normalizations"],
            })

        # Deduplicate duplicate event on same athlete
        unique_evs = list(dict.fromkeys(a["events"]))
        if len(unique_evs) < len(a["events"]):
            warnings.append({
                "level": "warning",
                "code": "DUPLICATE_ATHLETE_EVENT",
                "message": f"{a['unit_name']} {a['name']} 重复报了相同项目，已自动去重",
            })
            a["events"] = unique_evs

        if not a["events"]:
            warnings.append({
                "level": "warning",
                "code": "NO_EVENTS",
                "message": f"{a['unit_name']} {a['name']} 未填任何参赛项目",
            })

        personal_evs = [e for e in a["events"] if "接力" not in e]
        if not a["is_exhibition"] and len(personal_evs) > max_ind:
            warnings.append({
                "level": "error",
                "code": "OVER_MAX_INDIVIDUAL",
                "message": f"{a['unit_name']} {a['name']} 报了 {len(personal_evs)} 项个人项目（限报 {max_ind} 项）：{'、'.join(personal_evs)}",
            })

        for ev in a["events"]:
            if valid_event_set and (a["gender"], ev) not in valid_event_set:
                warnings.append({
                    "level": "error",
                    "code": "UNKNOWN_EVENT",
                    "message": f"{a['unit_name']} {a['gender']} {a['name']} 报项「{ev}」不在当前赛事赛程中",
                })
            is_relay = "接力" in ev
            if a["is_exhibition"]:
                unit_ev_exh[(a["unit_name"], a["gender"], ev)].append(a["name"])
                if is_relay:
                    relay_exh_units[(a["gender"], ev)][a["unit_name"]].append(a["name"])
                else:
                    event_exh_counts[(a["gender"], ev)] += 1
            else:
                unit_ev_official[(a["unit_name"], a["gender"], ev)].append(a["name"])
                if is_relay:
                    relay_official_units[(a["gender"], ev)][a["unit_name"]].append(a["name"])
                else:
                    event_official_counts[(a["gender"], ev)] += 1

    # Per-unit per-event quota & relay size
    for (u, g, ev), names in sorted(unit_ev_official.items()):
        if "接力" not in ev and len(names) > max_unit_ev:
            warnings.append({
                "level": "error",
                "code": "OVER_UNIT_QUOTA",
                "message": f"「{u}」在 {g}子{ev} 报了 {len(names)} 人（限 {max_unit_ev} 人）：{'、'.join(names)}",
            })
        if "接力" in ev and len(names) != 4:
            warnings.append({
                "level": "warning",
                "code": "RELAY_SIZE_MISMATCH",
                "message": f"「{u}」{g}子{ev} 报名人数为 {len(names)} 人（标准 4 人）：{'、'.join(names)}",
            })

    for (u, g, ev), names in sorted(unit_ev_exh.items()):
        if "接力" in ev and len(names) != 4:
            warnings.append({
                "level": "info",
                "code": "EXHIBITION_RELAY_SIZE",
                "message": f"「{u}（测试组）」{g}子{ev} 报了 {len(names)} 人（导入时可选择按 1 队或每 4 人拆分为多队）：{'、'.join(names)}",
            })

    # Event summary & < 3 entries check
    event_summary = []
    for ev in meet_events:
        key = (ev.gender, ev.name)
        if ev.is_relay:
            off_cnt = len(relay_official_units.get(key, {}))
            exh_cnt = len(relay_exh_units.get(key, {}))
            unit_label = "队"
        else:
            off_cnt = event_official_counts.get(key, 0)
            exh_cnt = event_exh_counts.get(key, 0)
            unit_label = "人"

        under_min = off_cnt < min_entries
        if under_min:
            warnings.append({
                "level": "error",
                "code": "UNDER_MIN_ENTRIES",
                "message": f"第 {ev.event_no} 项 {format_event_full_name(ev.gender, ev.name)} 正式组仅 {off_cnt} {unit_label}（规程少于 {min_entries} {unit_label}取消并允许改项）",
            })
        event_summary.append({
            "event_id": ev.id,
            "event_no": ev.event_no,
            "gender": ev.gender,
            "name": ev.name,
            "is_relay": ev.is_relay,
            "official_count": off_cnt,
            "exhibition_count": exh_cnt,
            "under_min": under_min,
        })

    return {
        "files": file_reports,
        "units": list(units_merged.values()),
        "athletes": deduped,
        "duplicates_removed": duplicates,
        "event_summary": event_summary,
        "warnings": warnings,
        "parse_notes": parse_notes,
        "normalization_logs": normalization_logs,
        "stats": {
            "file_count": len(files),
            "unit_count": len(units_merged),
            "total_athletes": len(deduped),
            "official_athletes": sum(1 for a in deduped if not a["is_exhibition"]),
            "exhibition_athletes": sum(1 for a in deduped if a["is_exhibition"]),
            "duplicates_removed_count": len(duplicates),
            "error_count": sum(1 for w in warnings if w["level"] == "error"),
            "warning_count": sum(1 for w in warnings if w["level"] == "warning"),
        },
    }


def scan_local_folder_files(folder_path: str) -> List[Tuple[str, bytes]]:
    """Recursively read all .xls / .xlsx files inside a local folder (ignoring ~$ temp files)."""
    p = Path(folder_path)
    if not p.exists() or not p.is_dir():
        raise ValueError(f"目录不存在: {folder_path}")
    out: List[Tuple[str, bytes]] = []
    for root, _, filenames in os.walk(p):
        for fn in sorted(filenames):
            if fn.startswith("~$"):
                continue
            if fn.lower().endswith((".xls", ".xlsx")):
                fp = Path(root) / fn
                rel = str(fp.relative_to(p))
                out.append((rel, fp.read_bytes()))
    return out


def commit_import_preview(
    db: Session,
    meet: Meet,
    preview_data: Dict[str, Any],
    replace_existing: bool = False,
    auto_split_relay_teams: bool = False,
) -> Dict[str, Any]:
    """Persist audited preview data into Units, Groups, Athletes, and Entries (individual + relay teams)."""
    if replace_existing:
        # Clear existing entries, heats, lanes, athletes, units (keep events/groups/meet config)
        from backend.models import Heat, LaneAssignment
        db.query(LaneAssignment).filter(LaneAssignment.meet_id == meet.id).delete()
        db.query(Heat).filter(Heat.meet_id == meet.id).delete()
        db.query(Entry).filter(Entry.meet_id == meet.id).delete()
        db.query(Athlete).filter(Athlete.meet_id == meet.id).delete()
        db.query(Unit).filter(Unit.meet_id == meet.id).delete()
        db.flush()

    # Ensure groups map
    groups_by_name: Dict[str, CompetitionGroup] = {
        g.name: g for g in db.query(CompetitionGroup).filter(CompetitionGroup.meet_id == meet.id).all()
    }

    def get_or_create_group(gname: str, is_exh: bool) -> CompetitionGroup:
        gname = gname.strip() or "阳光组"
        if gname not in groups_by_name:
            g = CompetitionGroup(
                meet_id=meet.id,
                name=gname,
                is_exhibition=is_exh,
                sort_order=len(groups_by_name) + 1,
            )
            db.add(g)
            db.flush()
            groups_by_name[gname] = g
        return groups_by_name[gname]

    # Ensure units map
    units_by_name: Dict[str, Unit] = {
        u.name: u for u in db.query(Unit).filter(Unit.meet_id == meet.id).all()
    }
    for um in preview_data.get("units", []):
        un = um["unit_name"]
        if un not in units_by_name:
            u = Unit(
                meet_id=meet.id,
                name=un,
                short_name=um.get("short_name") or un,
                leader=um.get("leader", ""),
                coach=um.get("coach", ""),
                staff=um.get("staff", ""),
                contact=um.get("contact", ""),
                sort_order=len(units_by_name) + 1,
            )
            db.add(u)
            db.flush()
            units_by_name[un] = u
        else:
            u = units_by_name[un]
            for fld in ("leader", "coach", "staff", "contact"):
                if not getattr(u, fld) and um.get(fld):
                    setattr(u, fld, um[fld])

    # Map existing events by (gender, name)
    events_by_key: Dict[Tuple[str, str], Event] = {
        (e.gender, e.name): e
        for e in db.query(Event).filter(Event.meet_id == meet.id).all()
    }

    def get_or_create_event(gender: str, ev_name: str) -> Event:
        key = (gender, ev_name)
        if key not in events_by_key:
            stroke, dist, is_relay = infer_event_meta(ev_name)
            next_no = max((e.event_no for e in events_by_key.values()), default=0) + 1
            ev = Event(
                meet_id=meet.id,
                event_no=next_no,
                name=ev_name,
                gender=gender,
                stroke=stroke,
                distance=dist,
                is_relay=is_relay,
                relay_size=4,
                round_type="决赛",
                session_date=meet.start_date,
                session_label=meet.session_label,
                sort_order=next_no,
            )
            db.add(ev)
            db.flush()
            events_by_key[key] = ev
        return events_by_key[key]

    # Track existing athletes for non-replace dedup
    existing_athletes: Dict[Tuple, Athlete] = {
        (a.unit_id, a.gender, a.name, a.student_id, a.is_exhibition): a
        for a in db.query(Athlete).filter(Athlete.meet_id == meet.id).all()
    }
    existing_ind_entries = {
        (e.event_id, e.athlete_id)
        for e in db.query(Entry).filter(Entry.meet_id == meet.id, Entry.is_relay_team == False).all()  # noqa: E712
    }

    created_athletes = 0
    created_entries = 0
    relay_buckets: Dict[Tuple[int, int, int, bool], List[Athlete]] = defaultdict(list)

    for a_row in preview_data.get("athletes", []):
        un = a_row["unit_name"]
        if un not in units_by_name:
            u = Unit(
                meet_id=meet.id,
                name=un,
                short_name=a_row.get("unit_short_name") or un,
                sort_order=len(units_by_name) + 1,
            )
            db.add(u)
            db.flush()
            units_by_name[un] = u
        unit = units_by_name[un]
        is_exh = bool(a_row.get("is_exhibition", False))
        grp = get_or_create_group(a_row.get("group_name", "阳光组"), is_exh)

        akey = (unit.id, a_row["gender"], a_row["name"], a_row.get("student_id", ""), is_exh)
        if akey in existing_athletes:
            ath = existing_athletes[akey]
        else:
            ath = Athlete(
                meet_id=meet.id,
                unit_id=unit.id,
                group_id=grp.id,
                student_id=a_row.get("student_id", ""),
                name=a_row["name"],
                gender=a_row["gender"],
                birth_date=a_row.get("birth_date", ""),
                height=a_row.get("height", ""),
                weight=a_row.get("weight", ""),
                bone_age=a_row.get("bone_age", ""),
                is_exhibition=is_exh,
                remark="测试" if is_exh else "",
            )
            db.add(ath)
            db.flush()
            existing_athletes[akey] = ath
            created_athletes += 1

        for ev_name in a_row.get("events", []):
            ev = get_or_create_event(a_row["gender"], ev_name)
            if ev.is_relay:
                relay_buckets[(ev.id, unit.id, grp.id, is_exh)].append(ath)
            else:
                if (ev.id, ath.id) not in existing_ind_entries:
                    ent = Entry(
                        meet_id=meet.id,
                        event_id=ev.id,
                        unit_id=unit.id,
                        group_id=grp.id,
                        athlete_id=ath.id,
                        is_relay_team=False,
                        is_exhibition=is_exh,
                        remark="测试" if is_exh else "",
                    )
                    db.add(ent)
                    existing_ind_entries.add((ev.id, ath.id))
                    created_entries += 1

    # Build relay team entries
    units_by_id = {u.id: u for u in units_by_name.values()}
    for (ev_id, unit_id, grp_id, is_exh), members in relay_buckets.items():
        u = units_by_id[unit_id]
        # Remove existing relay entry for this unit+event+is_exh if re-importing
        db.query(Entry).filter(
            Entry.meet_id == meet.id,
            Entry.event_id == ev_id,
            Entry.unit_id == unit_id,
            Entry.is_relay_team == True,  # noqa: E712
            Entry.is_exhibition == is_exh,
        ).delete()

        if auto_split_relay_teams and len(members) > 4:
            # Split into teams of 4 (A队, B队, ...)
            chunks = [members[i : i + 4] for i in range(0, len(members), 4)]
            labels = ["A队", "B队", "C队", "D队"]
            for ci, chunk in enumerate(chunks):
                suffix = labels[ci] if ci < len(labels) else f"{ci+1}队"
                label = f"{u.name}{suffix}"
                mem_json = json.dumps(
                    [{"athlete_id": m.id, "name": m.name, "student_id": m.student_id, "leg": idx + 1} for idx, m in enumerate(chunk)],
                    ensure_ascii=False,
                )
                db.add(Entry(
                    meet_id=meet.id,
                    event_id=ev_id,
                    unit_id=unit_id,
                    group_id=grp_id,
                    athlete_id=None,
                    is_relay_team=True,
                    relay_team_label=label,
                    relay_members_json=mem_json,
                    is_exhibition=is_exh,
                    remark="测试" if is_exh else "",
                ))
                created_entries += 1
        else:
            label = f"{u.name}"
            mem_json = json.dumps(
                [{"athlete_id": m.id, "name": m.name, "student_id": m.student_id, "leg": idx + 1} for idx, m in enumerate(members)],
                ensure_ascii=False,
            )
            db.add(Entry(
                meet_id=meet.id,
                event_id=ev_id,
                unit_id=unit_id,
                group_id=grp_id,
                athlete_id=None,
                is_relay_team=True,
                relay_team_label=label,
                relay_members_json=mem_json,
                is_exhibition=is_exh,
                remark="测试" if is_exh else "",
            ))
            created_entries += 1

    db.commit()
    return {
        "units_total": len(units_by_name),
        "athletes_created": created_athletes,
        "entries_created": created_entries,
    }


def audit_meet_entries(db: Session, meet: Meet) -> Dict[str, Any]:
    """Run live competition rule audit on currently saved database entries."""
    cfg = parse_meet_config(meet.config_json)
    max_ind = int(cfg.get("max_individual_events_per_athlete", 2))
    max_unit_ev = int(cfg.get("max_athletes_per_unit_event", 2))
    min_entries = int(cfg.get("min_entries_to_hold", 3))

    units = {u.id: u for u in db.query(Unit).filter(Unit.meet_id == meet.id).all()}
    athletes = {a.id: a for a in db.query(Athlete).filter(Athlete.meet_id == meet.id).all()}
    events = (
        db.query(Event)
        .filter(Event.meet_id == meet.id)
        .order_by(Event.sort_order, Event.event_no)
        .all()
    )
    entries = db.query(Entry).filter(Entry.meet_id == meet.id).all()

    warnings: List[Dict[str, Any]] = []

    # Athlete personal count
    ath_ind: Dict[int, List[str]] = defaultdict(list)
    unit_ev_map: Dict[Tuple[int, int], List[str]] = defaultdict(list)
    ev_off_cnt: Dict[int, int] = defaultdict(int)
    ev_exh_cnt: Dict[int, int] = defaultdict(int)
    ev_map = {e.id: e for e in events}

    for ent in entries:
        ev = ev_map.get(ent.event_id)
        if not ev or ev.status == "cancelled":
            continue
        if ent.is_exhibition:
            ev_exh_cnt[ev.id] += 1
        else:
            ev_off_cnt[ev.id] += 1
            if not ent.is_relay_team and ent.athlete_id in athletes:
                ath = athletes[ent.athlete_id]
                ath_ind[ath.id].append(f"{ev.gender}子{ev.name}")
                unit_ev_map[(ent.unit_id, ev.id)].append(ath.name)

    for aid, ev_list in ath_ind.items():
        if len(ev_list) > max_ind:
            ath = athletes[aid]
            u = units.get(ath.unit_id)
            warnings.append({
                "level": "error",
                "code": "OVER_MAX_INDIVIDUAL",
                "message": f"{u.name if u else ''} {ath.name} 报了 {len(ev_list)} 项个人项目（限 {max_ind} 项）：{'、'.join(ev_list)}",
            })

    for (uid, eid), names in unit_ev_map.items():
        if len(names) > max_unit_ev:
            u = units.get(uid)
            ev = ev_map.get(eid)
            warnings.append({
                "level": "error",
                "code": "OVER_UNIT_QUOTA",
                "message": f"「{u.name if u else ''}」在 {ev.gender}子{ev.name} 报了 {len(names)} 人（限 {max_unit_ev} 人）：{'、'.join(names)}",
            })

    for ev in events:
        if ev.status == "cancelled":
            continue
        cnt = ev_off_cnt.get(ev.id, 0)
        if cnt < min_entries:
            unit_lbl = "队" if ev.is_relay else "人"
            warnings.append({
                "level": "error",
                "code": "UNDER_MIN_ENTRIES",
                "message": f"第 {ev.event_no} 项 {format_event_full_name(ev.gender, ev.name)} 正式组仅 {cnt} {unit_lbl}（少于 {min_entries} {unit_lbl}）",
            })

    return {
        "warnings": warnings,
        "error_count": sum(1 for w in warnings if w["level"] == "error"),
        "warning_count": sum(1 for w in warnings if w["level"] == "warning"),
    }
