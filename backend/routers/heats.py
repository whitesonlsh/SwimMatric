import json
from collections import defaultdict
from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Athlete, Entry, Event, Heat, LaneAssignment, Meet, Unit
from backend.schemas import CombineEventsRequest, LaneSwapRequest, SeedRequest
from backend.services.seeding import combine_events_into_heats, estimate_schedule_times, seed_events

router = APIRouter(prefix="/api", tags=["heats"])


@router.get("/meets/{meet_id}/heats")
def get_all_heats(meet_id: int, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")

    units = {u.id: u for u in db.query(Unit).filter(Unit.meet_id == meet_id).all()}
    athletes = {a.id: a for a in db.query(Athlete).filter(Athlete.meet_id == meet_id).all()}
    events = db.query(Event).filter(Event.meet_id == meet_id).order_by(Event.sort_order, Event.event_no).all()
    event_map = {e.id: e for e in events}
    entries = {e.id: e for e in db.query(Entry).filter(Entry.meet_id == meet_id).all()}
    heats = db.query(Heat).filter(Heat.meet_id == meet_id).order_by(Heat.event_id, Heat.heat_no).all()
    lanes = db.query(LaneAssignment).filter(LaneAssignment.meet_id == meet_id).order_by(LaneAssignment.lane_no).all()

    heats_by_ev: Dict[int, List[Heat]] = defaultdict(list)
    for h in heats:
        heats_by_ev[h.event_id].append(h)

    lanes_by_heat: Dict[int, List[LaneAssignment]] = defaultdict(list)
    for la in lanes:
        lanes_by_heat[la.heat_id].append(la)

    entries_by_ev = defaultdict(list)
    for e in entries.values():
        entries_by_ev[e.event_id].append(e)

    out_events = []
    for ev in events:
        ev_heats = []
        for h in heats_by_ev.get(ev.id, []):
            h_lanes = []
            for la in lanes_by_heat.get(h.id, []):
                ent = entries.get(la.entry_id)
                if not ent:
                    continue
                u = units.get(ent.unit_id)
                ath = athletes.get(ent.athlete_id) if ent.athlete_id else None
                lane_ev = event_map.get(la.event_id)
                h_lanes.append({
                    "lane_id": la.id,
                    "lane_no": la.lane_no,
                    "entry_id": ent.id,
                    "event_id": la.event_id,
                    "event_short": f"{lane_ev.gender}{lane_ev.name}" if lane_ev else "",
                    "athlete_id": ath.id if ath else None,
                    "student_id": ath.student_id if ath else "",
                    "bib_number": ath.bib_number if ath else "",
                    "name": ent.relay_team_label if ent.is_relay_team else (ath.name if ath else ""),
                    "is_relay_team": ent.is_relay_team,
                    "relay_members": json.loads(ent.relay_members_json or "[]") if ent.is_relay_team else [],
                    "unit_id": ent.unit_id,
                    "unit_name": u.name if u else "",
                    "unit_short_name": (u.short_name or u.name) if u else "",
                    "is_exhibition": bool(ent.is_exhibition),
                    "seed_time_str": ent.seed_time_str,
                    "status": la.status,
                    "result_time_str": la.result_time_str or "",
                    "overall_rank": la.overall_rank,
                    "points": la.points,
                    "remark": la.remark or "",
                })
            ev_heats.append({
                "id": h.id,
                "heat_no": h.heat_no,
                "round_type": h.round_type,
                "is_combined": h.is_combined,
                "combined_label": h.combined_label,
                "scheduled_time": h.scheduled_time,
                "status": h.status,
                "lanes": h_lanes,
            })
        ev_ent = entries_by_ev.get(ev.id, [])
        out_events.append({
            "id": ev.id,
            "event_no": ev.event_no,
            "name": ev.name,
            "gender": ev.gender,
            "full_name": f"{ev.gender}子{ev.name}" if ev.gender in ("男", "女") else ev.name,
            "round_type": ev.round_type,
            "is_relay": ev.is_relay,
            "status": ev.status,
            "heats_locked": ev.heats_locked,
            "combined_with_event_id": ev.combined_with_event_id,
            "scheduled_time": ev.scheduled_time,
            "official_count": sum(1 for x in ev_ent if not x.is_exhibition),
            "exhibition_count": sum(1 for x in ev_ent if x.is_exhibition),
            "heats": ev_heats,
        })

    return {
        "lane_count": meet.lane_count,
        "events": out_events,
    }


@router.post("/meets/{meet_id}/heats/auto-seed")
def auto_seed_heats(meet_id: int, payload: SeedRequest, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")
    return seed_events(
        db,
        meet,
        event_ids=payload.event_ids,
        random_seed=payload.random_seed,
        avoid_same_unit=payload.avoid_same_unit,
        force_unlocked=payload.force_unlocked,
    )


@router.post("/meets/{meet_id}/heats/swap-lane")
def swap_or_move_lane(meet_id: int, payload: LaneSwapRequest, db: Session = Depends(get_db)):
    """Move a lane assignment to (target_heat_id, target_lane_no), swapping if occupied."""
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")
    if payload.target_lane_no < 1 or payload.target_lane_no > meet.lane_count:
        raise HTTPException(400, f"泳道号必须在 1 至 {meet.lane_count} 之间")

    src = db.query(LaneAssignment).filter(LaneAssignment.id == payload.source_lane_id, LaneAssignment.meet_id == meet_id).first()
    if not src:
        raise HTTPException(404, "源泳道记录不存在")
    target_heat = db.query(Heat).filter(Heat.id == payload.target_heat_id, Heat.meet_id == meet_id).first()
    if not target_heat:
        raise HTTPException(404, "目标分组不存在")

    existing = (
        db.query(LaneAssignment)
        .filter(
            LaneAssignment.meet_id == meet_id,
            LaneAssignment.heat_id == payload.target_heat_id,
            LaneAssignment.lane_no == payload.target_lane_no,
        )
        .first()
    )

    if existing and existing.id != src.id:
        old_heat_id, old_lane_no = src.heat_id, src.lane_no
        src.heat_id = payload.target_heat_id
        src.lane_no = payload.target_lane_no
        existing.heat_id = old_heat_id
        existing.lane_no = old_lane_no
    else:
        src.heat_id = payload.target_heat_id
        src.lane_no = payload.target_lane_no

    db.commit()
    return {"swapped": True}


@router.post("/meets/{meet_id}/heats/{event_id}/add-heat")
def add_empty_heat(meet_id: int, event_id: int, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    ev = db.query(Event).filter(Event.id == event_id, Event.meet_id == meet_id).first()
    if not meet or not ev:
        raise HTTPException(404, "项目不存在")
    max_no = db.query(Heat).filter(Heat.meet_id == meet_id, Heat.event_id == event_id).count()
    h = Heat(meet_id=meet_id, event_id=event_id, round_type=ev.round_type, heat_no=max_no + 1, status="scheduled")
    db.add(h)
    db.flush()
    estimate_schedule_times(db, meet)
    db.commit()
    return {"id": h.id, "heat_no": h.heat_no}


@router.delete("/meets/{meet_id}/heats/{heat_id}")
def delete_empty_heat(meet_id: int, heat_id: int, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    h = db.query(Heat).filter(Heat.id == heat_id, Heat.meet_id == meet_id).first()
    if not meet or not h:
        raise HTTPException(404, "分组不存在")
    cnt = db.query(LaneAssignment).filter(LaneAssignment.heat_id == heat_id).count()
    if cnt > 0:
        raise HTTPException(400, "该组内仍有运动员，请先将运动员移至其他组后再删除空组")
    ev_id = h.event_id
    db.delete(h)
    db.flush()
    # Renumber remaining heats
    rem = db.query(Heat).filter(Heat.meet_id == meet_id, Heat.event_id == ev_id).order_by(Heat.heat_no).all()
    for idx, rh in enumerate(rem, 1):
        rh.heat_no = idx
    estimate_schedule_times(db, meet)
    db.commit()
    return {"deleted": True}


@router.post("/meets/{meet_id}/heats/combine")
def combine_events(meet_id: int, payload: CombineEventsRequest, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")
    try:
        return combine_events_into_heats(db, meet, payload.primary_event_id, payload.secondary_event_ids)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/meets/{meet_id}/heats/uncombine/{event_id}")
def uncombine_event(meet_id: int, event_id: int, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")
    # Find all events combined with event_id (or if event_id is secondary, find its primary)
    ev = db.query(Event).filter(Event.id == event_id, Event.meet_id == meet_id).first()
    if not ev:
        raise HTTPException(404, "项目不存在")
    primary_id = ev.combined_with_event_id or ev.id
    affected = [primary_id] + [
        e.id for e in db.query(Event).filter(Event.meet_id == meet_id, Event.combined_with_event_id == primary_id).all()
    ]
    for eid in affected:
        e_obj = db.query(Event).filter(Event.id == eid).first()
        if e_obj:
            e_obj.combined_with_event_id = None
    db.flush()
    return seed_events(db, meet, event_ids=affected, force_unlocked=True)
