import json
from collections import defaultdict
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Athlete, Entry, Event, Heat, LaneAssignment, Meet, Unit
from backend.schemas import BatchResultUpdate, format_event_full_name
from backend.services.scoring import (
    compute_hand_watches_ms,
    compute_medal_table,
    compute_team_standings,
    format_ms_to_time,
    get_all_events_ranked_results,
    get_awards_list,
    get_event_ranked_results,
    parse_time_to_ms,
    recalculate_all_meet_results,
    recalculate_event_results,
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
            h_lanes.append({
                "lane_id": la.id,
                "lane_no": la.lane_no,
                "event_id": la.event_id,
                "event_label": format_event_full_name(lane_ev.gender, lane_ev.name) if lane_ev else "",
                "entry_id": ent.id,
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

    ranked = get_event_ranked_results(db, meet, event_id)
    return {
        "event": {
            "id": ev.id,
            "event_no": ev.event_no,
            "name": ev.name,
            "gender": ev.gender,
            "full_name": format_event_full_name(ev.gender, ev.name),
            "round_type": ev.round_type,
            "is_relay": ev.is_relay,
            "status": ev.status,
        },
        "heats": heats_out,
        "ranked": ranked.get("items", []),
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
    touched_events = {event_id}
    for item in payload.results:
        la = lanes_map.get(item.lane_id)
        if not la:
            continue
        touched_events.add(la.event_id)

        # Parse optional 3-stopwatch inputs
        try:
            w1 = parse_time_to_ms(item.watch1_str) if item.watch1_str else None
            w2 = parse_time_to_ms(item.watch2_str) if item.watch2_str else None
            w3 = parse_time_to_ms(item.watch3_str) if item.watch3_str else None
            direct_ms = parse_time_to_ms(item.result_time_str) if item.result_time_str else None
        except ValueError as exc:
            raise HTTPException(400, str(exc))

        la.watch1_ms = w1
        la.watch2_ms = w2
        la.watch3_ms = w3
        # Store custom note in dq_reason so recalculate preserves it cleanly for OTHER / DSQ / OK
        la.dq_reason = (item.remark if item.remark is not None else item.dq_reason) or ""

        final_ms = direct_ms
        if final_ms is None and any(w is not None for w in (w1, w2, w3)):
            final_ms = compute_hand_watches_ms(w1, w2, w3)

        if item.status in ("DNS", "DSQ", "OTHER", "DNS_EXCUSED", "DNS_UNEXCUSED", "DNF", "DQ_IMPERSONATION"):
            la.status = item.status
            la.result_time_ms = None
            la.result_time_str = ""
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
