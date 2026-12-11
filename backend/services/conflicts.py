import json
from collections import defaultdict
from typing import Any, Dict, List
from sqlalchemy.orm import Session

from backend.models import Athlete, Entry, Event, Meet, Unit
from backend.schemas import format_event_full_name


def compute_multi_event_conflicts(db: Session, meet: Meet, min_gap: int = 2) -> Dict[str, Any]:
    """
    Suomei `jianxiangjiaocha` parity + smart schedule gap detector:
      1. Cross-matrix showing how many athletes enter both Event A and Event B.
      2. Back-to-back schedule warnings: flags athletes whose two scheduled events are separated
         by fewer than `min_gap` events in the current schedule order!
    """
    events = (
        db.query(Event)
        .filter(Event.meet_id == meet.id, Event.status != "cancelled")
        .order_by(Event.sort_order, Event.event_no)
        .all()
    )
    event_pos = {e.id: idx for idx, e in enumerate(events)}
    event_map = {e.id: e for e in events}
    athletes = {a.id: a for a in db.query(Athlete).filter(Athlete.meet_id == meet.id).all()}
    units = {u.id: u for u in db.query(Unit).filter(Unit.meet_id == meet.id).all()}
    entries = db.query(Entry).filter(Entry.meet_id == meet.id).all()

    # Map athlete_id -> set of event_ids (including relay members!)
    ath_events: Dict[int, set] = defaultdict(set)
    for ent in entries:
        if ent.event_id not in event_map:
            continue
        if ent.is_relay_team:
            try:
                members = json.loads(ent.relay_members_json or "[]")
            except Exception:
                members = []
            for m in members:
                aid = m.get("athlete_id")
                if aid:
                    ath_events[aid].add(ent.event_id)
        elif ent.athlete_id:
            ath_events[ent.athlete_id].add(ent.event_id)

    # Cross matrix
    pair_athletes: Dict[tuple, List[str]] = defaultdict(list)
    close_warnings: List[Dict[str, Any]] = []

    for aid, ev_ids in ath_events.items():
        if len(ev_ids) < 2:
            continue
        ath = athletes.get(aid)
        if not ath:
            continue
        u = units.get(ath.unit_id)
        ath_label = f"{ath.name}({u.short_name or u.name if u else ''})"
        ordered = sorted(ev_ids, key=lambda eid: event_pos[eid])
        for i in range(len(ordered)):
            for j in range(i + 1, len(ordered)):
                e1, e2 = ordered[i], ordered[j]
                pair_athletes[(e1, e2)].append(ath_label)
                gap = event_pos[e2] - event_pos[e1]
                if gap <= min_gap:
                    ev1, ev2 = event_map[e1], event_map[e2]
                    close_warnings.append({
                        "athlete_id": aid,
                        "athlete_name": ath.name,
                        "unit_name": u.name if u else "",
                        "event1_no": ev1.event_no,
                        "event1_name": format_event_full_name(ev1.gender, ev1.name),
                        "event2_no": ev2.event_no,
                        "event2_name": format_event_full_name(ev2.gender, ev2.name),
                        "event_gap": gap,
                    })

    matrix_pairs = []
    for (e1, e2), names in sorted(pair_athletes.items(), key=lambda kv: (event_pos[kv[0][0]], event_pos[kv[0][1]])):
        ev1, ev2 = event_map[e1], event_map[e2]
        matrix_pairs.append({
            "event1_id": e1,
            "event1_no": ev1.event_no,
            "event1_name": format_event_full_name(ev1.gender, ev1.name),
            "event2_id": e2,
            "event2_no": ev2.event_no,
            "event2_name": format_event_full_name(ev2.gender, ev2.name),
            "count": len(names),
            "athletes": names,
            "event_gap": event_pos[e2] - event_pos[e1],
        })

    close_warnings.sort(key=lambda w: (w["event_gap"], w["event1_no"]))

    return {
        "events": [
            {"id": e.id, "event_no": e.event_no, "label": f"{e.event_no}. {format_event_full_name(e.gender, e.name)}"}
            for e in events
        ],
        "pairs": matrix_pairs,
        "close_warnings": close_warnings,
        "multi_event_athlete_count": sum(1 for s in ath_events.values() if len(s) >= 2),
    }
