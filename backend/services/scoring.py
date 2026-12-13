import json
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from backend.models import Athlete, Entry, Event, Heat, LaneAssignment, Meet, Unit
from backend.schemas import format_event_full_name, parse_meet_config


def parse_time_to_ms(raw: Optional[str]) -> Optional[int]:
    """
    Parse swimming time strings into integer milliseconds.
    Supports:
      - Under 1 min: '25.37', '0:25.37', '00:25.37' -> 25370 ms
      - Over 1 min:  '1:07.57', '01:07.57', '1:07.5', '1:07:57' (mm:ss:cc) -> 67570 ms
      - Chinese symbols: '1：07.57', '1′07″57', '25″37', '25。37'
      - Fast numpad shorthand (>=4 pure digits):
        '2537' -> 25.37 (25370 ms)
        '10757' -> 1:07.57 (67570 ms)
        '120757' -> 12:07.57 (727570 ms)
    Returns None for empty string. Raises ValueError for malformed input.
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None

    # Normalize punctuation
    s = (
        s.replace("：", ":")
        .replace("′", ":")
        .replace("'", ":")
        .replace("″", ".")
        .replace('"', ".")
        .replace("。", ".")
        .replace("，", ".")
        .replace(",", ".")
        .replace(" ", "")
    )
    if s.endswith(".") and s.count(".") == 1 and ":" in s:
        s = s[:-1]

    # Pure digits shorthand: e.g. 2537 -> 25.37, 10757 -> 1:07.57
    if re.fullmatch(r"\d+", s):
        if len(s) < 4:
            raise ValueError(f"时间格式无效: '{raw}'（请输入如 25.37、1:07.57、1:07:57 或 4位以上简输 2537 / 10757）")
        cs = int(s[-2:])
        sec = int(s[-4:-2])
        mins = int(s[:-4]) if len(s) > 4 else 0
        if sec >= 60:
            raise ValueError(f"秒数不能大于等于 60: '{raw}'")
        return (mins * 60 + sec) * 1000 + cs * 10

    # Standard mm:ss.cc, mm:ss:cc (3 colon parts -> min:sec:centisec), or ss.cc
    if ":" in s:
        parts = s.split(":")
        if len(parts) == 2:
            mins_s, sec_s = parts
            if not re.fullmatch(r"\d+", mins_s):
                raise ValueError(f"时间格式无效: '{raw}'")
            mins = int(mins_s)
        elif len(parts) == 3:
            # In swimming, xx:xx:xx means minutes:seconds:centiseconds (e.g., 1:07:57 -> 1:07.57)
            mins_s, sec_part, frac_part = parts
            if not (re.fullmatch(r"\d+", mins_s) and re.fullmatch(r"\d+", sec_part) and re.fullmatch(r"\d+", frac_part)):
                raise ValueError(f"时间格式无效: '{raw}'")
            mins = int(mins_s)
            sec_s = f"{sec_part}.{frac_part}"
        else:
            raise ValueError(f"时间格式无效: '{raw}'")
    else:
        mins = 0
        sec_s = s

    m = re.fullmatch(r"(\d+)(?:\.(\d+))?", sec_s)
    if not m:
        raise ValueError(f"时间格式无效: '{raw}'")
    sec = int(m.group(1))
    frac = m.group(2) or "0"
    if sec >= 60:
        raise ValueError(f"秒数不能大于等于 60: '{raw}'（超过 1 分钟请使用分:秒格式，如 1:05.37 或简输 10537）")
    if len(frac) == 1:
        ms_frac = int(frac) * 100
    elif len(frac) == 2:
        ms_frac = int(frac) * 10
    else:
        ms_frac = int(round(float("0." + frac) * 1000))
    return (mins * 60 + sec) * 1000 + ms_frac


def format_ms_to_time(ms: Optional[int], always_minutes: bool = False) -> str:
    """Format milliseconds: < 1 min -> '25.37'; >= 1 min -> '1:07.57'."""
    if ms is None:
        return ""
    total_cs = int(round(ms / 10.0))
    cs = total_cs % 100
    total_sec = total_cs // 100
    sec = total_sec % 60
    mins = total_sec // 60
    if always_minutes or mins > 0:
        return f"{mins}:{sec:02d}.{cs:02d}"
    return f"{sec}.{cs:02d}"


def parse_rt_to_ms(raw: Optional[str]) -> Optional[int]:
    """
    Parse reaction time (R.T.) into integer milliseconds.
    Supports: '0.68', '.68', '68' (2-digit centisecond shorthand), '1.05', '-0.03'.
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    s = s.replace("。", ".").replace("，", ".").replace(",", ".").replace(" ", "")
    sign = 1
    if s.startswith("-"):
        sign = -1
        s = s[1:]
    elif s.startswith("+"):
        s = s[1:]
    if not s:
        raise ValueError(f"出发反应时格式无效: '{raw}'")
    if re.fullmatch(r"\d{2}", s):
        ms = sign * int(s) * 10
    else:
        if s.startswith("."):
            s = "0" + s
        m = re.fullmatch(r"(\d+)(?:\.(\d+))?", s)
        if not m:
            raise ValueError(f"出发反应时格式无效: '{raw}'（请输入如 0.68 或简输 68）")
        sec = int(m.group(1))
        frac = m.group(2) or "0"
        if len(frac) == 1:
            ms_frac = int(frac) * 100
        elif len(frac) == 2:
            ms_frac = int(frac) * 10
        else:
            ms_frac = int(round(float("0." + frac) * 1000))
        ms = sign * (sec * 1000 + ms_frac)
    if ms < -1000 or ms > 9990:
        raise ValueError(f"出发反应时超出合理范围 (-1.00 ~ 9.99): '{raw}'")
    return ms


def format_ms_to_rt(ms: Optional[int]) -> str:
    if ms is None:
        return ""
    sign = "-" if ms < 0 else ""
    total_cs = int(round(abs(ms) / 10.0))
    sec = total_cs // 100
    cs = total_cs % 100
    return f"{sign}{sec}.{cs:02d}"


def get_event_split_distances(pool_length: int, distance: int, long_step: int = 50) -> List[int]:
    """
    Determine split checkpoints for an event based on pool length (50m or 25m) and distance.
    - Single-length events (distance <= pool) return [] (no splits needed).
    - Events >= 400m allow configurable step (50m or 100m, or 25m if explicitly selected).
    - Other multi-length events step by pool_length (e.g. 50m pool: 100m->[50,100], 200m->[50,100,150,200];
      25m pool: 50m->[25,50], 100m->[25,50,75,100]).
    """
    pool = 25 if pool_length == 25 else 50
    dist = int(distance or 0)
    if dist <= pool:
        return []
    if dist >= 400:
        step = long_step if long_step in (25, 50, 100) else pool
        if pool == 50 and step == 25:
            step = 50
    else:
        step = pool
    pts = list(range(step, dist + 1, step))
    if not pts or pts[-1] != dist:
        pts.append(dist)
    return pts


def compute_splits_from_raw(raw_splits: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """
    Validate cumulative split times and compute per-segment lap times.
    Input items: {distance: int, cum_str: str}
    """
    if not raw_splits:
        return []
    ordered = sorted(
        [s for s in raw_splits if isinstance(s, dict) and s.get("distance")],
        key=lambda x: int(x["distance"]),
    )
    out: List[Dict[str, Any]] = []
    prev_cum_ms: Optional[int] = None
    prev_had_val = True  # First checkpoint lap == cum
    for idx, sp in enumerate(ordered):
        dist = int(sp["distance"])
        raw_str = str(sp.get("cum_str") or "").strip()
        if not raw_str:
            prev_had_val = False
            continue
        cum_ms = parse_time_to_ms(raw_str)
        if cum_ms is None:
            prev_had_val = False
            continue
        if prev_cum_ms is not None and cum_ms < prev_cum_ms:
            raise ValueError(f"{dist}M 分段时刻 ({format_ms_to_time(cum_ms)}) 不能早于前一段 ({format_ms_to_time(prev_cum_ms)})")
        if idx == 0:
            lap_ms: Optional[int] = cum_ms
        elif prev_had_val and prev_cum_ms is not None:
            lap_ms = cum_ms - prev_cum_ms
        else:
            lap_ms = None
        out.append({
            "distance": dist,
            "cum_ms": cum_ms,
            "cum_str": format_ms_to_time(cum_ms),
            "lap_ms": lap_ms,
            "lap_str": format_ms_to_time(lap_ms) if lap_ms is not None else "",
        })
        prev_cum_ms = cum_ms
        prev_had_val = True
    return out


def extract_short_session_label(session_label: Optional[str]) -> str:
    """Strip date/period/start_time from session label -> e.g. '第1场'."""
    s = (session_label or "").strip()
    if not s:
        return ""
    m = re.match(r"^(第\d+场|第[一二三四五六七八九十百]+场)", s)
    if m:
        return m.group(1)
    return re.split(r"[（(]", s)[0].strip()


def resolve_event_session_date(ev: Event, meet: Meet, cfg: Dict[str, Any]) -> str:
    """Resolve the competition date (YYYY-MM-DD) for an event's session."""
    sess_lbl = (ev.session_label or meet.session_label or "").strip()
    short_lbl = extract_short_session_label(sess_lbl)
    for s in cfg.get("sessions") or []:
        if not isinstance(s, dict):
            continue
        if s.get("label") == sess_lbl or (short_lbl and extract_short_session_label(s.get("label")) == short_lbl):
            if s.get("date"):
                return str(s["date"]).strip()
    if ev.session_date:
        return ev.session_date.strip()
    m_date = re.search(r"(20\d{2})[.\-/](\d{1,2})[.\-/](\d{1,2})", sess_lbl)
    if m_date:
        return f"{m_date.group(1)}-{int(m_date.group(2)):02d}-{int(m_date.group(3)):02d}"
    return (meet.start_date or meet.date_display or "").strip()


def compute_multi_watches_ms(watches: List[Optional[int]]) -> Optional[int]:
    """
    Generalized FINA/Chinese hand-timing median rule for N watches (1..8+):
      - Odd valid count (1, 3, 5...): middle value.
      - Even valid count (2, 4, 6...): average of the two middle values,
        rounding 0.005s up to the slower 0.01s (standard FINA half-up on centiseconds).
    """
    valid = sorted([w for w in watches if w is not None])
    n = len(valid)
    if n == 0:
        return None
    if n % 2 == 1:
        return valid[n // 2]
    avg = (valid[n // 2 - 1] + valid[n // 2]) / 2.0
    return int((avg + 5.0) // 10.0) * 10


def compute_hand_watches_ms(
    w1: Optional[int], w2: Optional[int], w3: Optional[int]
) -> Optional[int]:
    """FINA/Chinese hand-timing rule: 3 watches -> median; 2 watches -> average rounded to 0.01s; 1 -> value."""
    return compute_multi_watches_ms([w1, w2, w3])


def compute_effective_admission(cfg: Dict[str, Any], official_entries_count: int) -> int:
    admission_count = int(cfg.get("admission_count", 8))
    decrement_admission = bool(cfg.get("decrement_admission", False))
    decrement_delta = int(cfg.get("decrement_delta", 1))
    if decrement_admission and official_entries_count < admission_count:
        return max(0, official_entries_count - decrement_delta)
    return admission_count


def recalculate_event_results(db: Session, meet: Meet, event_id: int) -> None:
    """Recompute heat_rank, overall_rank, ties, points, penalties, and remarks for one event."""
    cfg = parse_meet_config(meet.config_json)
    event = db.query(Event).filter(Event.id == event_id, Event.meet_id == meet.id).first()
    if not event:
        return

    lanes: List[LaneAssignment] = (
        db.query(LaneAssignment)
        .filter(LaneAssignment.meet_id == meet.id, LaneAssignment.event_id == event_id)
        .all()
    )
    if not lanes:
        return

    entry_map: Dict[int, Entry] = {
        e.id: e
        for e in db.query(Entry).filter(Entry.meet_id == meet.id, Entry.event_id == event_id).all()
    }

    points_table: List[float] = [float(x) for x in cfg.get("points_table", [9, 7, 6, 5, 4, 3, 2, 1])]
    admission_count: int = int(cfg.get("admission_count", 8))
    decrement_admission: bool = bool(cfg.get("decrement_admission", False))
    decrement_delta: int = int(cfg.get("decrement_delta", 1))
    unexcused_penalty: float = abs(float(cfg.get("unexcused_dns_penalty", 2.0)))

    if event.points_multiplier is not None:
        multiplier = float(event.points_multiplier)
    elif event.is_relay:
        multiplier = float(cfg.get("relay_multiplier", 2.0))
    else:
        multiplier = 1.0

    official_entries_count = 0
    for la in lanes:
        entry = entry_map.get(la.entry_id)
        is_exh = bool(entry.is_exhibition) if entry else False
        if not is_exh:
            official_entries_count += 1
        la.heat_rank = None
        la.overall_rank = None
        la.is_tied = False
        la.points = 0.0
        la.penalty_points = 0.0
        la.record_bonus = 0.0
        la.grade_bonus = 0.0

        # Auto-format time string
        if la.result_time_ms is not None and la.status == "OK":
            la.result_time_str = format_ms_to_time(la.result_time_ms)
        elif la.status != "OK":
            la.result_time_ms = None
            la.result_time_str = ""

        # Remarks & status handling
        custom_note = (la.dq_reason or "").strip()
        if la.status == "DNS":
            la.remark = "测试/DNS" if is_exh else "DNS"
        elif la.status == "DNS_UNEXCUSED" and not is_exh:
            la.penalty_points = -unexcused_penalty
            la.remark = f"无故弃权(-{unexcused_penalty:g}分)" if unexcused_penalty > 0 else "DNS"
        elif la.status == "DNS_EXCUSED":
            la.remark = "测试/DNS" if is_exh else "DNS(请假)"
        elif la.status == "DNF":
            la.remark = "测试/DNF" if is_exh else "DNF"
        elif la.status == "DSQ":
            base = f"DSQ({custom_note})" if custom_note else "DSQ"
            la.remark = f"测试/{base}" if is_exh else base
        elif la.status == "OTHER":
            note_txt = custom_note or "其他"
            la.remark = f"测试/{note_txt}" if is_exh else note_txt
        elif la.status == "DQ_IMPERSONATION":
            la.remark = "冒名顶替(取消成绩及团体总分)"
            if entry:
                unit = db.query(Unit).filter(Unit.id == entry.unit_id).first()
                if unit:
                    unit.disqualified_team = True
                    unit.disqualified_reason = f"冒名顶替（{event.gender}{event.name}）"
        else:
            if is_exh:
                la.remark = f"测试/{custom_note}" if custom_note else "测试"
            else:
                la.remark = custom_note

    effective_admission = compute_effective_admission(cfg, official_entries_count)

    # 1. Heat ranking (per heat_id, official OK swimmers only)
    by_heat: Dict[int, List[LaneAssignment]] = defaultdict(list)
    for la in lanes:
        entry = entry_map.get(la.entry_id)
        if entry and not entry.is_exhibition and la.status == "OK" and la.result_time_ms is not None:
            by_heat[la.heat_id].append(la)

    for hid, h_lanes in by_heat.items():
        h_lanes.sort(key=lambda x: x.result_time_ms)
        idx = 0
        while idx < len(h_lanes):
            j = idx
            while j < len(h_lanes) and h_lanes[j].result_time_ms == h_lanes[idx].result_time_ms:
                j += 1
            rank = idx + 1
            for k in range(idx, j):
                h_lanes[k].heat_rank = rank
            idx = j

    # 2. Overall ranking & points (official OK swimmers across all heats)
    official_ok = [
        la
        for la in lanes
        if (entry_map.get(la.entry_id) and not entry_map[la.entry_id].is_exhibition)
        and la.status == "OK"
        and la.result_time_ms is not None
    ]
    official_ok.sort(key=lambda x: x.result_time_ms)

    idx = 0
    while idx < len(official_ok):
        j = idx
        while j < len(official_ok) and official_ok[j].result_time_ms == official_ok[idx].result_time_ms:
            j += 1
        rank = idx + 1
        tie_count = j - idx
        pts_sum = 0.0
        for pos in range(rank, rank + tie_count):
            if pos <= effective_admission and pos <= len(points_table):
                pts_sum += points_table[pos - 1]
        avg_pts = round((pts_sum / tie_count) * multiplier, 2) if tie_count > 0 else 0.0

        for k in range(idx, j):
            official_ok[k].overall_rank = rank
            official_ok[k].is_tied = tie_count > 1
            official_ok[k].points = avg_pts
        idx = j

    # Update heat & event completion status
    all_heats = db.query(Heat).filter(Heat.meet_id == meet.id, Heat.event_id == event_id).all()
    lanes_by_heat = defaultdict(list)
    for la in lanes:
        lanes_by_heat[la.heat_id].append(la)
    for h in all_heats:
        hl = lanes_by_heat.get(h.id, [])
        if hl and all(x.status != "PENDING" for x in hl):
            h.status = "finished"
        elif any(x.status != "PENDING" for x in hl):
            h.status = "in_progress"
        else:
            h.status = "scheduled"

    if lanes and all(x.status != "PENDING" for x in lanes):
        if event.status != "cancelled":
            event.status = "completed"
    elif event.status == "completed":
        event.status = "active"

    db.flush()


def recalculate_all_meet_results(db: Session, meet: Meet) -> None:
    events = db.query(Event).filter(Event.meet_id == meet.id).all()
    for ev in events:
        recalculate_event_results(db, meet, ev.id)
    db.commit()


def compute_team_standings(db: Session, meet: Meet) -> List[Dict[str, Any]]:
    """
    Compute team totals, men/women breakdown, manual adjustments (base_score),
    and tie-breakers (by 1st places, 2nd places...).
    Units with total_points <= 0 get rank = None (displayed as '-').
    """
    cfg = parse_meet_config(meet.config_json)
    max_place_slots = max(8, int(cfg.get("admission_count", 8)), len(cfg.get("points_table", [])))

    units = db.query(Unit).filter(Unit.meet_id == meet.id).order_by(Unit.sort_order, Unit.id).all()
    events = {
        e.id: e
        for e in db.query(Event).filter(Event.meet_id == meet.id, Event.status != "cancelled").all()
    }
    entries = {e.id: e for e in db.query(Entry).filter(Entry.meet_id == meet.id).all()}
    athletes = {a.id: a for a in db.query(Athlete).filter(Athlete.meet_id == meet.id).all()}
    lanes = db.query(LaneAssignment).filter(LaneAssignment.meet_id == meet.id).all()

    off_count_by_ev: Dict[int, int] = defaultdict(int)
    for la in lanes:
        ent = entries.get(la.entry_id)
        if ent and not ent.is_exhibition and la.event_id in events:
            off_count_by_ev[la.event_id] += 1
    eff_adm_by_ev = {eid: compute_effective_admission(cfg, off_count_by_ev.get(eid, 0)) for eid in events}

    stats: Dict[int, Dict[str, Any]] = {}
    ext_places: Dict[int, List[int]] = {}
    for u in units:
        ext_places[u.id] = [0] * max_place_slots
        stats[u.id] = {
            "unit_id": u.id,
            "unit_name": u.name,
            "short_name": u.short_name or u.name,
            "men_points": 0.0,
            "women_points": 0.0,
            "mixed_points": 0.0,
            "base_score": float(u.base_score or 0.0),
            "record_bonus": 0.0,
            "grade_bonus": 0.0,
            "penalty_points": 0.0,
            "penalties_detail": [],
            "raw_total": 0.0,
            "total_points": 0.0,
            "disqualified_team": bool(u.disqualified_team),
            "disqualified_reason": u.disqualified_reason or "",
            "place_counts": [0] * 8,
            "rank": None,
        }

    for la in lanes:
        entry = entries.get(la.entry_id)
        ev = events.get(la.event_id)
        if not entry or not ev or entry.unit_id not in stats:
            continue
        if entry.is_exhibition:
            continue

        st = stats[entry.unit_id]
        pts = float(la.points or 0.0)
        if ev.gender == "男":
            st["men_points"] = round(st["men_points"] + pts, 2)
        elif ev.gender == "女":
            st["women_points"] = round(st["women_points"] + pts, 2)
        else:
            st["mixed_points"] = round(st["mixed_points"] + pts, 2)

        st["record_bonus"] = round(st["record_bonus"] + float(la.record_bonus or 0.0), 2)
        st["grade_bonus"] = round(st["grade_bonus"] + float(la.grade_bonus or 0.0), 2)

        if la.penalty_points and la.penalty_points != 0:
            st["penalty_points"] = round(st["penalty_points"] + float(la.penalty_points), 2)
            who = entry.relay_team_label if entry.is_relay_team else (
                athletes[entry.athlete_id].name if entry.athlete_id in athletes else ""
            )
            st["penalties_detail"].append({
                "event_name": format_event_full_name(ev.gender, ev.name),
                "athlete_name": who,
                "points": float(la.penalty_points),
                "reason": la.remark or "无故弃权",
            })

        eff_adm = eff_adm_by_ev.get(ev.id, 8)
        if la.overall_rank and 1 <= la.overall_rank <= eff_adm:
            if la.overall_rank <= 8:
                st["place_counts"][la.overall_rank - 1] += 1
            if la.overall_rank <= max_place_slots:
                ext_places[entry.unit_id][la.overall_rank - 1] += 1

    scored = []
    zero_or_neg = []
    disqualified = []
    for st in stats.values():
        raw_total = round(
            st["men_points"]
            + st["women_points"]
            + st["mixed_points"]
            + st["base_score"]
            + st["record_bonus"]
            + st["grade_bonus"]
            + st["penalty_points"],
            2,
        )
        st["raw_total"] = raw_total
        if st["disqualified_team"]:
            st["total_points"] = 0.0
            disqualified.append(st)
        else:
            st["total_points"] = raw_total
            if raw_total > 0:
                scored.append(st)
            else:
                zero_or_neg.append(st)

    def sort_key(s: Dict[str, Any]) -> Tuple:
        return (s["total_points"],) + tuple(ext_places[s["unit_id"]])

    scored.sort(key=sort_key, reverse=True)

    idx = 0
    while idx < len(scored):
        j = idx
        while j < len(scored) and sort_key(scored[j]) == sort_key(scored[idx]):
            j += 1
        rank = idx + 1
        for k in range(idx, j):
            scored[k]["rank"] = rank
        idx = j

    zero_or_neg.sort(key=lambda s: (-s["total_points"], s["unit_name"]))
    for z in zero_or_neg:
        z["rank"] = None
    for d in disqualified:
        d["rank"] = None

    return scored + zero_or_neg + disqualified


def compute_medal_table(db: Session, meet: Meet) -> List[Dict[str, Any]]:
    cfg = parse_meet_config(meet.config_json)
    units = db.query(Unit).filter(Unit.meet_id == meet.id).order_by(Unit.sort_order, Unit.id).all()
    events = {
        e.id: e
        for e in db.query(Event).filter(Event.meet_id == meet.id, Event.status != "cancelled").all()
    }
    entries = {e.id: e for e in db.query(Entry).filter(Entry.meet_id == meet.id).all()}
    lanes = db.query(LaneAssignment).filter(LaneAssignment.meet_id == meet.id).all()

    off_count_by_ev: Dict[int, int] = defaultdict(int)
    for la in lanes:
        ent = entries.get(la.entry_id)
        if ent and not ent.is_exhibition and la.event_id in events:
            off_count_by_ev[la.event_id] += 1
    eff_adm_by_ev = {eid: compute_effective_admission(cfg, off_count_by_ev.get(eid, 0)) for eid in events}

    medals: Dict[int, Dict[str, Any]] = {}
    for u in units:
        medals[u.id] = {
            "unit_id": u.id,
            "unit_name": u.name,
            "short_name": u.short_name or u.name,
            "gold": 0,
            "silver": 0,
            "bronze": 0,
            "men_gold": 0,
            "men_silver": 0,
            "men_bronze": 0,
            "women_gold": 0,
            "women_silver": 0,
            "women_bronze": 0,
            "total": 0,
            "rank": None,
        }

    for la in lanes:
        entry = entries.get(la.entry_id)
        ev = events.get(la.event_id)
        if not entry or not ev or entry.is_exhibition or entry.unit_id not in medals:
            continue
        eff_adm = eff_adm_by_ev.get(ev.id, 8)
        if la.overall_rank not in (1, 2, 3) or la.overall_rank > eff_adm:
            continue
        m = medals[entry.unit_id]
        if la.overall_rank == 1:
            m["gold"] += 1
            if ev.gender == "男":
                m["men_gold"] += 1
            elif ev.gender == "女":
                m["women_gold"] += 1
        elif la.overall_rank == 2:
            m["silver"] += 1
            if ev.gender == "男":
                m["men_silver"] += 1
            elif ev.gender == "女":
                m["women_silver"] += 1
        elif la.overall_rank == 3:
            m["bronze"] += 1
            if ev.gender == "男":
                m["men_bronze"] += 1
            elif ev.gender == "女":
                m["women_bronze"] += 1
        m["total"] += 1

    has_medals = [r for r in medals.values() if r["total"] > 0]
    no_medals = [r for r in medals.values() if r["total"] == 0]
    has_medals.sort(key=lambda r: (r["gold"], r["silver"], r["bronze"], r["total"]), reverse=True)
    idx = 0
    while idx < len(has_medals):
        j = idx
        key = (has_medals[idx]["gold"], has_medals[idx]["silver"], has_medals[idx]["bronze"])
        while j < len(has_medals) and (has_medals[j]["gold"], has_medals[j]["silver"], has_medals[j]["bronze"]) == key:
            j += 1
        for k in range(idx, j):
            has_medals[k]["rank"] = idx + 1
        idx = j
    for r in no_medals:
        r["rank"] = None
    return has_medals + no_medals


def _build_ranked_dict_for_event(
    ev: Event,
    meet: Meet,
    cfg: Dict[str, Any],
    ev_lanes: List[LaneAssignment],
    entries: Dict[int, Entry],
    units: Dict[int, Unit],
    athletes: Dict[int, Athlete],
    heats: Dict[int, Heat],
) -> Dict[str, Any]:
    off_count = sum(
        1
        for la in ev_lanes
        if la.entry_id in entries and not entries[la.entry_id].is_exhibition
    )
    eff_adm = compute_effective_admission(cfg, off_count)

    # First place official time for '落后' (behind) calculation
    first_place_ms: Optional[int] = None
    for la in ev_lanes:
        ent = entries.get(la.entry_id)
        if ent and not ent.is_exhibition and la.status == "OK" and la.result_time_ms is not None:
            if first_place_ms is None or la.result_time_ms < first_place_ms:
                first_place_ms = la.result_time_ms

    enable_rt = bool(cfg.get("enable_rt", False))
    enable_splits = bool(cfg.get("enable_splits", False))
    show_behind = bool(cfg.get("show_behind", True))
    long_step = int(cfg.get("split_interval_400plus", 50))
    split_distances = (
        get_event_split_distances(meet.pool_length or 50, ev.distance or 50, long_step=long_step)
        if enable_splits
        else []
    )

    items = []
    for la in ev_lanes:
        entry = entries.get(la.entry_id)
        if not entry:
            continue
        unit = units.get(entry.unit_id)
        athlete = athletes.get(entry.athlete_id) if entry.athlete_id else None
        heat = heats.get(la.heat_id)
        relay_members = []
        if entry.is_relay_team:
            try:
                relay_members = json.loads(entry.relay_members_json or "[]")
            except Exception:
                relay_members = []
        splits_list = []
        try:
            splits_list = json.loads(la.splits_json or "[]")
        except Exception:
            splits_list = []

        display_name = (
            entry.relay_team_label
            if entry.is_relay_team
            else (athlete.name if athlete else "")
        )
        admitted = bool(
            not entry.is_exhibition
            and la.overall_rank is not None
            and la.overall_rank <= eff_adm
        )
        behind_ms: Optional[int] = None
        if (
            not entry.is_exhibition
            and la.status == "OK"
            and la.result_time_ms is not None
            and first_place_ms is not None
            and la.result_time_ms > first_place_ms
        ):
            behind_ms = la.result_time_ms - first_place_ms

        items.append({
            "lane_id": la.id,
            "entry_id": entry.id,
            "heat_no": heat.heat_no if heat else 0,
            "lane_no": la.lane_no,
            "athlete_id": athlete.id if athlete else None,
            "student_id": athlete.student_id if athlete else "",
            "bib_number": athlete.bib_number if athlete else "",
            "name": display_name,
            "relay_members": relay_members,
            "is_relay_team": entry.is_relay_team,
            "unit_id": entry.unit_id,
            "unit_name": unit.name if unit else "",
            "unit_short_name": (unit.short_name or unit.name) if unit else "",
            "is_exhibition": bool(entry.is_exhibition),
            "status": la.status,
            "result_time_ms": la.result_time_ms,
            "result_time_str": la.result_time_str or "",
            "reaction_time_ms": la.reaction_time_ms,
            "reaction_time_str": la.reaction_time_str or "",
            "splits": splits_list,
            "behind_ms": behind_ms,
            "behind_str": format_ms_to_time(behind_ms) if behind_ms is not None else "",
            "heat_rank": la.heat_rank,
            "overall_rank": la.overall_rank,
            "admitted": admitted,
            "effective_admission": eff_adm,
            "is_tied": bool(la.is_tied),
            "points": float(la.points or 0.0),
            "penalty_points": float(la.penalty_points or 0.0),
            "remark": la.remark or "",
        })

    def sort_key(it):
        if it["status"] == "OK" and not it["is_exhibition"]:
            return (0, it["overall_rank"] or 9999, it["result_time_ms"] or 99999999, it["heat_no"], it["lane_no"])
        if it["status"] == "OK" and it["is_exhibition"]:
            return (1, 0, it["result_time_ms"] or 99999999, it["heat_no"], it["lane_no"])
        if it["status"] != "PENDING" and not it["is_exhibition"]:
            return (2, 0, 0, it["heat_no"], it["lane_no"])
        if it["status"] != "PENDING" and it["is_exhibition"]:
            return (3, 0, 0, it["heat_no"], it["lane_no"])
        return (4, 0, 0, it["heat_no"], it["lane_no"])

    items.sort(key=sort_key)

    sess_raw = ev.session_label or meet.session_label or ""
    return {
        "event_id": ev.id,
        "event_no": ev.event_no,
        "name": ev.name,
        "gender": ev.gender,
        "full_name": format_event_full_name(ev.gender, ev.name),
        "distance": ev.distance,
        "round_type": ev.round_type,
        "is_relay": ev.is_relay,
        "status": ev.status,
        "session_label": sess_raw,
        "session_short": extract_short_session_label(sess_raw),
        "session_date": resolve_event_session_date(ev, meet, cfg),
        "venue": meet.venue or "",
        "pool_length": meet.pool_length or 50,
        "enable_rt": enable_rt,
        "enable_splits": enable_splits,
        "show_behind": show_behind,
        "split_distances": split_distances,
        "has_points": any(it["points"] > 0 for it in items),
        "has_remarks": any(bool(it["remark"]) for it in items),
        "effective_admission": eff_adm,
        "items": items,
    }


def get_all_events_ranked_results(
    db: Session,
    meet: Meet,
    event_ids: Optional[List[int]] = None,
    include_cancelled: bool = False,
) -> List[Dict[str, Any]]:
    """Batch-load ranked results across events in O(E + A) with 6 total queries instead of O(E * A) N+1 queries."""
    cfg = parse_meet_config(meet.config_json)
    q = db.query(Event).filter(Event.meet_id == meet.id)
    if not include_cancelled:
        q = q.filter(Event.status != "cancelled")
    if event_ids is not None:
        q = q.filter(Event.id.in_(event_ids))
    events = q.order_by(Event.sort_order, Event.event_no).all()
    if not events:
        return []

    units = {u.id: u for u in db.query(Unit).filter(Unit.meet_id == meet.id).all()}
    athletes = {a.id: a for a in db.query(Athlete).filter(Athlete.meet_id == meet.id).all()}
    entries = {e.id: e for e in db.query(Entry).filter(Entry.meet_id == meet.id).all()}
    heats = {h.id: h for h in db.query(Heat).filter(Heat.meet_id == meet.id).all()}
    lanes_by_ev: Dict[int, List[LaneAssignment]] = defaultdict(list)
    for la in db.query(LaneAssignment).filter(LaneAssignment.meet_id == meet.id).all():
        lanes_by_ev[la.event_id].append(la)

    return [
        _build_ranked_dict_for_event(ev, meet, cfg, lanes_by_ev.get(ev.id, []), entries, units, athletes, heats)
        for ev in events
    ]


def get_event_ranked_results(db: Session, meet: Meet, event_id: int) -> Dict[str, Any]:
    """Return full ranked result list for a single event (for bulletin, results book, certificates)."""
    res_list = get_all_events_ranked_results(db, meet, event_ids=[event_id], include_cancelled=True)
    return res_list[0] if res_list else {}


def get_awards_list(db: Session, meet: Meet, max_rank: int = 8) -> Dict[str, Any]:
    """Collect all award recipients (individual top N, relay top N, team top N) for certificates & Zongce export."""
    cfg = parse_meet_config(meet.config_json)
    limit = max_rank or int(cfg.get("admission_count", 8))

    all_res = get_all_events_ranked_results(db, meet, include_cancelled=False)
    individual_awards = []
    relay_awards = []

    for res in all_res:
        eff_limit = min(limit, res.get("effective_admission", limit))
        for it in res.get("items", []):
            if it["is_exhibition"] or not it["overall_rank"] or it["overall_rank"] > eff_limit:
                continue
            award = {
                "award_type": "relay" if res["is_relay"] else "individual",
                "event_no": res["event_no"],
                "event_name": res["full_name"],
                "round_type": res["round_type"],
                "rank": it["overall_rank"],
                "rank_label": f"第{it['overall_rank']}名",
                "name": it["name"],
                "student_id": it["student_id"],
                "unit_name": it["unit_name"],
                "relay_members": it["relay_members"],
                "result_time_str": it["result_time_str"],
                "points": it["points"],
            }
            if res["is_relay"]:
                relay_awards.append(award)
            else:
                individual_awards.append(award)

    standings = compute_team_standings(db, meet)
    team_awards = []
    for st in standings:
        if not st["disqualified_team"] and st["rank"] and st["rank"] <= limit and st["total_points"] > 0:
            team_awards.append({
                "award_type": "team",
                "rank": st["rank"],
                "rank_label": f"第{st['rank']}名",
                "unit_name": st["unit_name"],
                "men_points": st["men_points"],
                "women_points": st["women_points"],
                "total_points": st["total_points"],
            })

    return {
        "meet_name": meet.name,
        "individual_awards": individual_awards,
        "relay_awards": relay_awards,
        "team_awards": team_awards,
    }
