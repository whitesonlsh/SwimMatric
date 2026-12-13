import io
import json
import math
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
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    """
    Parse one Suomei-format Excel workbook (supports 1..N sheets, male/female blocks,
    dedicated unit-level relay registration block, inherited unit names across sheets,
    sparse event columns, exhibition group detection).
    Returns (athletes_rows, units_meta, relay_regs, parse_notes).
    """
    athletes: List[Dict[str, Any]] = []
    units_meta: List[Dict[str, Any]] = []
    relay_regs: List[Dict[str, Any]] = []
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
        in_relay_block = False
        relay_cols: Dict[str, int] = {}
        name_col: int = 1
        sid_col: int = 0
        sheet_athletes: List[Dict[str, Any]] = []
        sheet_relays: List[Dict[str, Any]] = []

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

            # Detect dedicated unit-level relay registration table header (must have separate event + count columns)
            cleaned_cells = [re.sub(r"\s+", "", c) for c in cells]
            ev_col_idx = next((i for i, c in enumerate(cleaned_cells[:6]) if "接力项目" in c and "报名（" not in c), -1)
            cnt_col_idx = next(
                (
                    i
                    for i, c in enumerate(cleaned_cells[:8])
                    if i != ev_col_idx
                    and "成绩" not in c
                    and any(k in c for k in ("报队数", "队数", "是否报名", "报名"))
                ),
                -1,
            )
            if ev_col_idx >= 0 and cnt_col_idx >= 0:
                gender = None
                in_relay_block = True
                relay_cols = {"event": ev_col_idx, "count": cnt_col_idx}
                for ci, cc in enumerate(cleaned_cells):
                    if ci in (ev_col_idx, cnt_col_idx):
                        continue
                    if "性别" in cc and "gender" not in relay_cols:
                        relay_cols["gender"] = ci
                    elif "成绩" in cc and "seed" not in relay_cols:
                        relay_cols["seed"] = ci
                    elif ("类型" in cc or "组别" in cc) and "type" not in relay_cols:
                        relay_cols["type"] = ci
                continue

            # Detect male/female table header row even if shifted right by a leading 序号 column
            # (While inside the dedicated relay block, bare '男子'/'女子' is the relay gender column, not an athlete header!)
            detected_header = False
            for ci in range(min(5, len(cells))):
                c_clean = re.sub(r"\s+", "", cells[ci])
                if "男子姓名" in c_clean or (not in_relay_block and c_clean == "男子"):
                    gender = "男"
                    in_relay_block = False
                    name_col = ci
                    sid_col = ci - 1 if ci >= 1 else -1
                    for sci in range(ci):
                        sc_clean = re.sub(r"\s+", "", cells[sci])
                        if any(k in sc_clean for k in ("学号", "ID", "编号", "证号")):
                            sid_col = sci
                            break
                    detected_header = True
                    break
                if "女子姓名" in c_clean or (not in_relay_block and c_clean == "女子"):
                    gender = "女"
                    in_relay_block = False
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
                in_relay_block = False
                continue

            if in_relay_block and "event" in relay_cols:
                ev_raw = cells[relay_cols["event"]] if relay_cols["event"] < len(cells) else ""
                if not ev_raw:
                    continue
                cnt_raw = cells[relay_cols["count"]] if ("count" in relay_cols and relay_cols["count"] < len(cells)) else ""
                cnt_clean = re.sub(r"\s+", "", cnt_raw)
                if not cnt_clean or cnt_clean in ("0", "否", "不报", "无", "-"):
                    continue
                if cnt_clean in ("是", "报", "报名", "√", "✓", "Y", "y", "true", "True"):
                    team_count = 1
                else:
                    m_cnt = re.search(r"\d+", cnt_clean)
                    team_count = int(m_cnt.group(0)) if m_cnt else 0
                if team_count <= 0:
                    continue

                g_raw = cells[relay_cols["gender"]] if ("gender" in relay_cols and relay_cols["gender"] < len(cells)) else ""
                if "男" in g_raw and "女" in g_raw or "混合" in g_raw or "男女" in ev_raw or "混合" in ev_raw and "混合泳" not in ev_raw.replace("男女混合", ""):
                    rg = "混合"
                elif "男" in g_raw or ev_raw.startswith(("男子", "男")):
                    rg = "男"
                elif "女" in g_raw or ev_raw.startswith(("女子", "女")):
                    rg = "女"
                else:
                    rg = "混合"

                ev_norm = normalize_event_name(ev_raw)
                if not ev_norm:
                    continue
                rtype = cells[relay_cols["type"]] if ("type" in relay_cols and relay_cols["type"] < len(cells)) else ""
                seed_str = cells[relay_cols["seed"]] if ("seed" in relay_cols and relay_cols["seed"] < len(cells)) else ""
                eff_unit_raw = unit_raw or file_unit_raw
                unit_name, short_name = normalize_unit_name(eff_unit_raw, rel_name, strip_prefix=strip_prefix)
                is_exh = any(kw in (group_raw + " " + rtype) for kw in ("测试", "专业", "特招", "高水平"))
                eff_group = group_raw.strip() if group_raw.strip() else "阳光组"
                if eff_group == "阳光杯":
                    eff_group = "阳光组"
                sheet_relays.append({
                    "source_file": rel_name,
                    "source_sheet": sn,
                    "unit_name": unit_name or "未命名单位",
                    "unit_short_name": short_name or unit_name or "未命名单位",
                    "group_name": eff_group,
                    "is_exhibition": is_exh,
                    "gender": rg,
                    "event_name": ev_norm,
                    "team_count": team_count,
                    "seed_time_str": seed_str,
                })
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

        if sheet_athletes or sheet_relays:
            eff_u_raw = unit_raw or file_unit_raw
            u_name, u_short = normalize_unit_name(eff_u_raw, rel_name, strip_prefix=strip_prefix)
            units_meta.append({
                "source_file": rel_name,
                "unit_name": u_name or "未命名单位",
                "short_name": u_short or u_name or "未命名单位",
                "leader": leader or file_leader,
                "coach": coach or file_coach,
                "staff": staff or file_staff,
                "contact": contact or file_contact,
            })
            athletes.extend(sheet_athletes)
            relay_regs.extend(sheet_relays)

    return athletes, units_meta, relay_regs, list(dict.fromkeys(notes))


def _audit_and_build_preview(
    db: Session,
    meet: Meet,
    raw_athletes: List[Dict[str, Any]],
    raw_units_meta: List[Dict[str, Any]],
    raw_relay_regs: List[Dict[str, Any]],
    file_reports: List[Dict[str, Any]],
    raw_parse_notes: List[Dict[str, str]],
) -> Dict[str, Any]:
    """Deduplicate raw parsed records and run full competition rule audit against `meet` config and events."""
    cfg = parse_meet_config(meet.config_json)
    meet_events = (
        db.query(Event)
        .filter(Event.meet_id == meet.id)
        .order_by(Event.sort_order, Event.event_no)
        .all()
    )
    valid_event_set = {(e.gender, e.name): e for e in meet_events}

    units_merged: Dict[str, Dict[str, Any]] = {}
    for um in raw_units_meta:
        un = um["unit_name"]
        if un not in units_merged:
            units_merged[un] = {k: v for k, v in um.items() if k != "source_file"}
        else:
            for k in ("leader", "coach", "staff", "contact"):
                if not units_merged[un].get(k) and um.get(k):
                    units_merged[un][k] = um[k]

    parse_notes: List[str] = [n["text"] for n in raw_parse_notes]

    # Deduplicate identical athletes across sheets/files, while merging complementary events when split across rows/sheets
    deduped: List[Dict[str, Any]] = []
    duplicates: List[Dict[str, Any]] = []
    seen: Dict[Tuple, Dict[str, Any]] = {}

    for a_orig in raw_athletes:
        a = {
            **a_orig,
            "events": list(a_orig.get("events", [])),
            "raw_events": list(a_orig.get("raw_events", [])),
            "event_normalizations": list(a_orig.get("event_normalizations", [])),
        }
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
        elif fr["raw_rows"] == 0 and fr.get("relay_rows", 0) == 0:
            warnings.append({
                "level": "warning",
                "code": "EMPTY_WORKBOOK",
                "message": f"文件「{fr['file']}」未识别到任何运动员或接力报名行，请核对是否为空表或表头格式不符",
            })

    if duplicates:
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
    relay_official_units: Dict[Tuple[str, str], Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    relay_exh_units: Dict[Tuple[str, str], Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    relay_athlete_mentions_exh: Dict[Tuple[str, str, str], List[str]] = defaultdict(list)

    for a in deduped:
        if a["event_normalizations"]:
            normalization_logs.append({
                "unit_name": a["unit_name"],
                "name": a["name"],
                "changes": a["event_normalizations"],
            })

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
                    relay_exh_units[(a["gender"], ev)][a["unit_name"]] = max(
                        relay_exh_units[(a["gender"], ev)][a["unit_name"]], 1
                    )
                    relay_athlete_mentions_exh[(a["unit_name"], a["gender"], ev)].append(a["name"])
                else:
                    event_exh_counts[(a["gender"], ev)] += 1
            else:
                unit_ev_official[(a["unit_name"], a["gender"], ev)].append(a["name"])
                if is_relay:
                    relay_official_units[(a["gender"], ev)][a["unit_name"]] = max(
                        relay_official_units[(a["gender"], ev)][a["unit_name"]], 1
                    )
                else:
                    event_official_counts[(a["gender"], ev)] += 1

    # Dedicated unit-level relay registrations (from updated Excel template)
    deduped_relays: List[Dict[str, Any]] = []
    seen_relay_keys: Dict[Tuple, Dict[str, Any]] = {}
    for rr in raw_relay_regs:
        rkey = (rr["unit_name"], rr["gender"], rr["event_name"], bool(rr["is_exhibition"]))
        if rkey in seen_relay_keys:
            seen_relay_keys[rkey]["team_count"] = max(seen_relay_keys[rkey]["team_count"], int(rr.get("team_count", 1)))
        else:
            cp = dict(rr)
            seen_relay_keys[rkey] = cp
            deduped_relays.append(cp)

    for rr in deduped_relays:
        ev_key = (rr["gender"], rr["event_name"])
        if valid_event_set and ev_key not in valid_event_set:
            warnings.append({
                "level": "error",
                "code": "UNKNOWN_EVENT",
                "message": f"「{rr['unit_name']}」接力报项「{format_event_full_name(rr['gender'], rr['event_name'])}」不在当前赛事赛程中",
            })
        cnt = max(1, int(rr.get("team_count", 1)))
        if rr["is_exhibition"]:
            relay_exh_units[ev_key][rr["unit_name"]] = max(relay_exh_units[ev_key][rr["unit_name"]], cnt)
        else:
            relay_official_units[ev_key][rr["unit_name"]] = max(relay_official_units[ev_key][rr["unit_name"]], cnt)

    # Per-unit per-event individual quota check (no longer warning on relay member count since relays are unit-based!)
    for (u, g, ev), names in sorted(unit_ev_official.items()):
        if "接力" not in ev and len(names) > max_unit_ev:
            warnings.append({
                "level": "error",
                "code": "OVER_UNIT_QUOTA",
                "message": f"「{u}」在 {g}子{ev} 报了 {len(names)} 人（限 {max_unit_ev} 人）：{'、'.join(names)}",
            })

    for (u, g, ev), names in sorted(relay_athlete_mentions_exh.items()):
        if len(names) > 4:
            warnings.append({
                "level": "info",
                "code": "EXHIBITION_RELAY_SIZE",
                "message": f"「{u}（测试组）」{g}子{ev} 原表有 {len(names)} 人勾报接力（导入时可按 1 队或每 4 人拆分为多队，均不绑定具体棒次）",
            })

    # Event summary & < 3 entries check
    event_summary = []
    for ev in meet_events:
        key = (ev.gender, ev.name)
        if ev.is_relay:
            off_cnt = sum(relay_official_units.get(key, {}).values())
            exh_cnt = sum(relay_exh_units.get(key, {}).values())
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
        "relay_registrations": deduped_relays,
        "raw_athletes": raw_athletes,
        "raw_units_meta": raw_units_meta,
        "raw_relay_regs": raw_relay_regs,
        "raw_parse_notes": raw_parse_notes,
        "duplicates_removed": duplicates,
        "event_summary": event_summary,
        "warnings": warnings,
        "parse_notes": parse_notes,
        "normalization_logs": normalization_logs,
        "stats": {
            "file_count": len(file_reports),
            "unit_count": len(units_merged),
            "total_athletes": len(deduped),
            "official_athletes": sum(1 for a in deduped if not a["is_exhibition"]),
            "exhibition_athletes": sum(1 for a in deduped if a["is_exhibition"]),
            "duplicates_removed_count": len(duplicates),
            "error_count": sum(1 for w in warnings if w["level"] == "error"),
            "warning_count": sum(1 for w in warnings if w["level"] == "warning"),
        },
    }


def preview_and_audit_workbooks(
    db: Session,
    meet: Meet,
    files: List[Tuple[str, bytes]],
    strip_prefix: Optional[str] = None,
    existing_preview: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Parse multiple Excel workbooks (optionally merging with an existing preview),
    deduplicate identical rows across sheets/files, and run full competition rule audit.
    """
    cfg = parse_meet_config(meet.config_json)
    eff_prefix = strip_prefix if strip_prefix is not None else cfg.get("strip_school_prefix", "")

    all_raw_athletes: List[Dict[str, Any]] = []
    all_raw_units_meta: List[Dict[str, Any]] = []
    all_raw_relay_regs: List[Dict[str, Any]] = []
    raw_parse_notes: List[Dict[str, str]] = []
    file_reports: List[Dict[str, Any]] = []

    if existing_preview:
        incoming_names = {rel_name for rel_name, _ in files}
        # Preserve previous files unless overwritten by a newly uploaded file with the exact same name
        all_raw_athletes.extend(
            a for a in (existing_preview.get("raw_athletes") or existing_preview.get("athletes") or [])
            if a.get("source_file") not in incoming_names
        )
        all_raw_units_meta.extend(
            u for u in (existing_preview.get("raw_units_meta") or [])
            if u.get("source_file") not in incoming_names
        )
        all_raw_relay_regs.extend(
            r for r in (existing_preview.get("raw_relay_regs") or existing_preview.get("relay_registrations") or [])
            if r.get("source_file") not in incoming_names
        )
        raw_parse_notes.extend(
            n for n in (existing_preview.get("raw_parse_notes") or [])
            if isinstance(n, dict) and n.get("source_file") not in incoming_names
        )
        file_reports.extend(
            fr for fr in (existing_preview.get("files") or [])
            if fr.get("file") not in incoming_names
        )

    for rel_name, content in files:
        try:
            sheets = read_excel_sheets_from_bytes(rel_name, content)
            aths, u_metas, r_regs, notes = parse_suomei_workbook(rel_name, sheets, strip_prefix=eff_prefix)
            all_raw_athletes.extend(aths)
            all_raw_units_meta.extend(u_metas)
            all_raw_relay_regs.extend(r_regs)
            for nt in notes:
                raw_parse_notes.append({"source_file": rel_name, "text": nt})
            units_in_file = sorted(set([a["unit_name"] for a in aths] + [r["unit_name"] for r in r_regs]))
            file_reports.append({
                "file": rel_name,
                "status": "ok",
                "raw_rows": len(aths),
                "relay_rows": len(r_regs),
                "units": units_in_file,
            })
        except Exception as exc:
            file_reports.append({
                "file": rel_name,
                "status": "error",
                "error": str(exc),
                "raw_rows": 0,
                "relay_rows": 0,
                "units": [],
            })

    return _audit_and_build_preview(
        db,
        meet,
        all_raw_athletes,
        all_raw_units_meta,
        all_raw_relay_regs,
        file_reports,
        raw_parse_notes,
    )


def reaudit_preview_excluding_files(
    db: Session,
    meet: Meet,
    preview_data: Dict[str, Any],
    remove_files: List[str],
) -> Optional[Dict[str, Any]]:
    """Remove specific staged file(s) from a preview payload and re-run deduplication & audit."""
    drop = set(remove_files or [])
    rem_reports = [fr for fr in (preview_data.get("files") or []) if fr.get("file") not in drop]
    if not rem_reports:
        return None
    rem_athletes = [
        a for a in (preview_data.get("raw_athletes") or preview_data.get("athletes") or [])
        if a.get("source_file") not in drop
    ]
    rem_units = [
        u for u in (preview_data.get("raw_units_meta") or [])
        if u.get("source_file") not in drop
    ]
    if not rem_units and preview_data.get("units"):
        # Fallback for old cached drafts without raw_units_meta
        kept_unit_names = {a["unit_name"] for a in rem_athletes}
        rem_units = [u for u in preview_data["units"] if u.get("unit_name") in kept_unit_names]
    rem_relays = [
        r for r in (preview_data.get("raw_relay_regs") or preview_data.get("relay_registrations") or [])
        if r.get("source_file") not in drop
    ]
    rem_notes = [
        n for n in (preview_data.get("raw_parse_notes") or [])
        if isinstance(n, dict) and n.get("source_file") not in drop
    ]
    return _audit_and_build_preview(
        db,
        meet,
        rem_athletes,
        rem_units,
        rem_relays,
        rem_reports,
        rem_notes,
    )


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

    # Build relay team entries (unit-based: default to empty relay_members_json so lineups are submitted before the race!)
    relay_team_counts: Dict[Tuple[int, int, int, bool], int] = {}
    relay_seed_map: Dict[Tuple[int, int, int, bool], str] = {}

    for (ev_id, unit_id, grp_id, is_exh), members in relay_buckets.items():
        cnt = math.ceil(len(members) / 4) if (auto_split_relay_teams and len(members) > 4) else 1
        relay_team_counts[(ev_id, unit_id, grp_id, is_exh)] = max(
            relay_team_counts.get((ev_id, unit_id, grp_id, is_exh), 0), cnt
        )

    # Also merge explicit unit-level relay registrations from the new template section
    for rr in preview_data.get("relay_registrations", []):
        un = rr["unit_name"]
        if un not in units_by_name:
            u = Unit(
                meet_id=meet.id,
                name=un,
                short_name=rr.get("unit_short_name") or un,
                sort_order=len(units_by_name) + 1,
            )
            db.add(u)
            db.flush()
            units_by_name[un] = u
        unit = units_by_name[un]
        is_exh = bool(rr.get("is_exhibition", False))
        grp = get_or_create_group(rr.get("group_name", "阳光组"), is_exh)
        ev = get_or_create_event(rr["gender"], rr["event_name"])
        rkey = (ev.id, unit.id, grp.id, is_exh)
        relay_team_counts[rkey] = max(relay_team_counts.get(rkey, 0), max(1, int(rr.get("team_count", 1))))
        if rr.get("seed_time_str"):
            relay_seed_map[rkey] = str(rr["seed_time_str"]).strip()

    units_by_id = {u.id: u for u in units_by_name.values()}
    labels = ["A队", "B队", "C队", "D队"]
    for (ev_id, unit_id, grp_id, is_exh), team_cnt in relay_team_counts.items():
        u = units_by_id[unit_id]
        # Remove existing relay entry for this unit+event+is_exh if re-importing
        db.query(Entry).filter(
            Entry.meet_id == meet.id,
            Entry.event_id == ev_id,
            Entry.unit_id == unit_id,
            Entry.is_relay_team == True,  # noqa: E712
            Entry.is_exhibition == is_exh,
        ).delete()

        seed_s = relay_seed_map.get((ev_id, unit_id, grp_id, is_exh), "")
        seed_ms = None
        if seed_s:
            try:
                seed_ms = parse_time_to_ms(seed_s)
            except ValueError:
                seed_ms = None

        for ci in range(team_cnt):
            if team_cnt > 1:
                suffix = labels[ci] if ci < len(labels) else f"{ci+1}队"
                label = f"{u.name}{suffix}"
            else:
                label = f"{u.name}"
            db.add(Entry(
                meet_id=meet.id,
                event_id=ev_id,
                unit_id=unit_id,
                group_id=grp_id,
                athlete_id=None,
                is_relay_team=True,
                relay_team_label=label,
                relay_members_json="[]",
                seed_time_ms=seed_ms,
                seed_time_str=seed_s,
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
