import json
from collections import defaultdict
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Athlete, Entry, Event, Heat, LaneAssignment, Meet, Unit
from backend.schemas import BatchResultUpdate, format_event_full_name, parse_meet_config
from backend.services.scoring import (
    compute_hand_watches_ms,
    compute_medal_table,
    compute_multi_watches_ms,
    compute_splits_from_raw,
    compute_team_standings,
    extract_short_session_label,
    format_ms_to_rt,
    format_ms_to_time,
    get_all_events_ranked_results,
    get_awards_list,
    get_event_ranked_results,
    get_event_split_distances,
    parse_rt_to_ms,
    parse_time_to_ms,
    recalculate_all_meet_results,
    recalculate_event_results,
    resolve_event_session_date,
)

router = APIRouter(prefix="/api", tags=["results"])


@router.get("/meets/{meet_id}/results/events")
def list_events_result_progress(meet_id: int, db: Session = Depends(get_db)):
    events = (
        db.query(Event)
        .filter(Event.meet_id == meet_id, Event.status != "cancelled")
        .order_by(Event.sort_order, Event.event_no)
        .all()
    )
    lanes = db.query(LaneAssignment).filter(LaneAssignment.meet_id == meet_id).all()
    tot_by_ev = defaultdict(int)
    done_by_ev = defaultdict(int)
    for la in lanes:
        tot_by_ev[la.event_id] += 1
        if la.status != "PENDING":
            done_by_ev[la.event_id] += 1

    return [
        {
            "id": ev.id,
            "event_no": ev.event_no,
            "name": ev.name,
            "gender": ev.gender,
            "full_name": format_event_full_name(ev.gender, ev.name),
            "round_type": ev.round_type,
            "distance": ev.distance,
            "is_relay": ev.is_relay,
            "status": ev.status,
            "combined_with_event_id": ev.combined_with_event_id,
            "total_lanes": tot_by_ev.get(ev.id, 0),
            "recorded_lanes": done_by_ev.get(ev.id, 0),
        }
        for ev in events
    ]


@router.get("/meets/{meet_id}/results/event/{event_id}")
def get_event_result_sheet(meet_id: int, event_id: int, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    ev = db.query(Event).filter(Event.id == event_id, Event.meet_id == meet_id).first()
    if not meet or not ev:
        raise HTTPException(404, "项目不存在")

    units = {u.id: u for u in db.query(Unit).filter(Unit.meet_id == meet_id).all()}
    athletes = {a.id: a for a in db.query(Athlete).filter(Athlete.meet_id == meet_id).all()}
    entries = {e.id: e for e in db.query(Entry).filter(Entry.meet_id == meet_id).all()}
    events_map = {e.id: e for e in db.query(Event).filter(Event.meet_id == meet_id).all()}

    # If this event was combined into a primary event, load heats from primary event
    primary_id = ev.combined_with_event_id or ev.id
    heats = db.query(Heat).filter(Heat.meet_id == meet_id, Heat.event_id == primary_id).order_by(Heat.heat_no).all()
    heat_ids = [h.id for h in heats]
    lanes = (
        db.query(LaneAssignment)
        .filter(LaneAssignment.meet_id == meet_id, LaneAssignment.heat_id.in_(heat_ids))
        .order_by(LaneAssignment.lane_no)
        .all()
        if heat_ids
        else []
    )
    lanes_by_heat = defaultdict(list)
    for la in lanes:
        lanes_by_heat[la.heat_id].append(la)

    heats_out = []
    for h in heats:
        h_lanes = []
        for la in lanes_by_heat.get(h.id, []):
            ent = entries.get(la.entry_id)
            if not ent:
                continue
            u = units.get(ent.unit_id)
            ath = athletes.get(ent.athlete_id) if ent.athlete_id else None
            lane_ev = events_map.get(la.event_id)
            raw_watches_ms = []
            try:
                raw_watches_ms = json.loads(la.watches_json or "[]")
            except Exception:
                raw_watches_ms = []
            if not raw_watches_ms and any(w is not None for w in (la.watch1_ms, la.watch2_ms, la.watch3_ms)):
                raw_watches_ms = [la.watch1_ms, la.watch2_ms, la.watch3_ms]
            watches_str_list = [
                format_ms_to_time(w) if w is not None else ""
                for w in raw_watches_ms
            ]

            h_lanes.append({
                "lane_id": la.id,
                "lane_no": la.lane_no,
                "event_id": la.event_id,
                "event_label": format_event_full_name(lane_ev.gender, lane_ev.name) if lane_ev else "",
                "event_distance": lane_ev.distance if lane_ev else ev.distance,
                "entry_id": ent.id,
                "unit_id": ent.unit_id,
                "name": ent.relay_team_label if ent.is_relay_team else (ath.name if ath else ""),
                "student_id": ath.student_id if ath else "",
                "unit_name": u.name if u else "",
                "unit_short_name": (u.short_name or u.name) if u else "",
                "is_relay_team": ent.is_relay_team,
                "relay_members": json.loads(ent.relay_members_json or "[]") if ent.is_relay_team else [],
                "is_exhibition": bool(ent.is_exhibition),
                "watch1_str": format_ms_to_time(la.watch1_ms) if la.watch1_ms is not None else "",
                "watch2_str": format_ms_to_time(la.watch2_ms) if la.watch2_ms is not None else "",
                "watch3_str": format_ms_to_time(la.watch3_ms) if la.watch3_ms is not None else "",
                "watches_str": watches_str_list,
                "reaction_time_ms": la.reaction_time_ms,
                "reaction_time_str": la.reaction_time_str or "",
                "splits": json.loads(la.splits_json or "[]"),
                "result_time_ms": la.result_time_ms,
                "result_time_str": la.result_time_str or "",
                "status": la.status,
                "dq_reason": la.dq_reason or "",
                "heat_rank": la.heat_rank,
                "overall_rank": la.overall_rank,
                "is_tied": bool(la.is_tied),
                "points": float(la.points or 0.0),
                "penalty_points": float(la.penalty_points or 0.0),
                "remark": la.remark or "",
            })
        heats_out.append({
            "id": h.id,
            "heat_no": h.heat_no,
            "is_combined": h.is_combined,
            "combined_label": h.combined_label,
            "status": h.status,
            "lanes": h_lanes,
        })

    cfg = parse_meet_config(meet.config_json)
    long_step = int(cfg.get("split_interval_400plus", 50))
    sess_raw = ev.session_label or meet.session_label or ""
    ranked = get_event_ranked_results(db, meet, event_id)
    return {
        "event": {
            "id": ev.id,
            "event_no": ev.event_no,
            "name": ev.name,
            "gender": ev.gender,
            "full_name": format_event_full_name(ev.gender, ev.name),
            "distance": ev.distance,
            "relay_size": ev.relay_size,
            "round_type": ev.round_type,
            "is_relay": ev.is_relay,
            "status": ev.status,
            "session_label": sess_raw,
            "session_short": extract_short_session_label(sess_raw),
            "session_date": resolve_event_session_date(ev, meet, cfg),
            "venue": meet.venue or "",
            "pool_length": meet.pool_length or 50,
            "split_distances": get_event_split_distances(meet.pool_length or 50, ev.distance or 50, long_step=long_step),
        },
        "heats": heats_out,
        "ranked": ranked.get("items", []),
        "ranked_meta": {
            "enable_rt": ranked.get("enable_rt", False),
            "enable_splits": ranked.get("enable_splits", False),
            "show_behind": ranked.get("show_behind", True),
            "split_distances": ranked.get("split_distances", []),
            "has_points": ranked.get("has_points", False),
            "has_remarks": ranked.get("has_remarks", False),
        },
    }


@router.put("/meets/{meet_id}/results/event/{event_id}")
def save_event_results(meet_id: int, event_id: int, payload: BatchResultUpdate, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")

    lanes_map = {
        la.id: la
        for la in db.query(LaneAssignment).filter(LaneAssignment.meet_id == meet_id).all()
    }
    events_map = {
        e.id: e
        for e in db.query(Event).filter(Event.meet_id == meet_id).all()
    }
    touched_events = {event_id}
    for item in payload.results:
        la = lanes_map.get(item.lane_id)
        if not la:
            continue
        touched_events.add(la.event_id)
        lane_ev = events_map.get(la.event_id)

        # Parse optional multi-stopwatch inputs (N watches via watches_str or legacy 3 watches), R.T., and splits
        try:
            if item.watches_str is not None:
                watches_ms = [parse_time_to_ms(ws) if (ws and str(ws).strip()) else None for ws in item.watches_str]
                w1 = watches_ms[0] if len(watches_ms) > 0 else None
                w2 = watches_ms[1] if len(watches_ms) > 1 else None
                w3 = watches_ms[2] if len(watches_ms) > 2 else None
            else:
                w1 = parse_time_to_ms(item.watch1_str) if item.watch1_str else None
                w2 = parse_time_to_ms(item.watch2_str) if item.watch2_str else None
                w3 = parse_time_to_ms(item.watch3_str) if item.watch3_str else None
                watches_ms = [w1, w2, w3] if any(w is not None for w in (w1, w2, w3)) else []
            direct_ms = parse_time_to_ms(item.result_time_str) if item.result_time_str else None
            rt_ms = parse_rt_to_ms(item.reaction_time_str) if item.reaction_time_str is not None else None
            computed_splits = compute_splits_from_raw(item.splits) if item.splits is not None else None
        except ValueError as exc:
            raise HTTPException(400, str(exc))

        la.watch1_ms = w1
        la.watch2_ms = w2
        la.watch3_ms = w3
        la.watches_json = json.dumps(watches_ms)
        # Store custom note in dq_reason so recalculate preserves it cleanly for OTHER / DSQ / OK
        la.dq_reason = (item.remark if item.remark is not None else item.dq_reason) or ""

        if item.reaction_time_str is not None:
            la.reaction_time_ms = rt_ms
            la.reaction_time_str = format_ms_to_rt(rt_ms) if rt_ms is not None else ""

        if computed_splits is not None:
            la.splits_json = json.dumps(computed_splits, ensure_ascii=False)

        final_ms = direct_ms
        if final_ms is None and any(w is not None for w in watches_ms):
            final_ms = compute_multi_watches_ms(watches_ms)
        if final_ms is None and computed_splits and lane_ev:
            # If the final distance split is recorded, use it automatically as the finish time
            final_sp = next((sp for sp in reversed(computed_splits) if sp["distance"] == lane_ev.distance), None)
            if final_sp is not None:
                final_ms = final_sp["cum_ms"]

        if item.status in ("DNS", "DSQ", "OTHER", "DNS_EXCUSED", "DNS_UNEXCUSED", "DNF", "DQ_IMPERSONATION"):
            la.status = item.status
            la.result_time_ms = None
            la.result_time_str = ""
            if item.status in ("DNS", "DNS_EXCUSED", "DNS_UNEXCUSED"):
                la.reaction_time_ms = None
                la.reaction_time_str = ""
                la.splits_json = "[]"
        elif final_ms is not None:
            la.status = "OK"
            la.result_time_ms = final_ms
            la.result_time_str = format_ms_to_time(final_ms)
        else:
            la.status = "PENDING"
            la.result_time_ms = None
            la.result_time_str = ""

    db.flush()
    for eid in touched_events:
        recalculate_event_results(db, meet, eid)
    db.commit()

    return get_event_result_sheet(meet_id, event_id, db)


@router.post("/meets/{meet_id}/results/recalculate")
def recalculate_meet(meet_id: int, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")
    recalculate_all_meet_results(db, meet)
    return {"recalculated": True}


@router.get("/meets/{meet_id}/standings")
def get_standings(meet_id: int, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")

    standings = compute_team_standings(db, meet)
    medals = compute_medal_table(db, meet)

    all_ranked = get_all_events_ranked_results(db, meet, include_cancelled=False)
    top8_matrix = []
    for res in all_ranked:
        eff_adm = res.get("effective_admission", 8)
        top8 = [
            it
            for it in res.get("items", [])
            if not it["is_exhibition"] and it["overall_rank"] and it["overall_rank"] <= min(8, eff_adm)
        ]
        top8_matrix.append({
            "event_id": res["event_id"],
            "event_no": res["event_no"],
            "gender": res["gender"],
            "name": res["name"],
            "full_name": res["full_name"],
            "top8": top8,
        })

    return {
        "team_standings": standings,
        "medal_table": medals,
        "top8_matrix": top8_matrix,
    }


@router.get("/meets/{meet_id}/awards")
def get_meet_awards(meet_id: int, max_rank: int = 8, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")
    return get_awards_list(db, meet, max_rank=max_rank)
