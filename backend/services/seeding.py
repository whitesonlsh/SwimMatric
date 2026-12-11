import math
import random
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from backend.models import Entry, Event, Heat, LaneAssignment, Meet
from backend.schemas import format_event_full_name, parse_meet_config


def center_out_lane_order(lane_count: int) -> List[int]:
    """
    Standard FINA / Chinese Swimming Rules lane priority from center outward:
      - 8 lanes -> [4, 5, 3, 6, 2, 7, 1, 8]
      - 6 lanes -> [3, 4, 2, 5, 1, 6]
      - 10 lanes -> [5, 6, 4, 7, 3, 8, 2, 9, 1, 10]
      - 5 lanes -> [3, 4, 2, 5, 1]
    """
    if lane_count <= 0:
        return []
    if lane_count % 2 == 0:
        left = lane_count // 2
        right = left + 1
        order = []
        while left >= 1 or right <= lane_count:
            if left >= 1:
                order.append(left)
                left -= 1
            if right <= lane_count:
                order.append(right)
                right += 1
        return order
    else:
        mid = (lane_count + 1) // 2
        order = [mid]
        offset = 1
        while mid - offset >= 1 or mid + offset <= lane_count:
            if mid + offset <= lane_count:
                order.append(mid + offset)
            if mid - offset >= 1:
                order.append(mid - offset)
            offset += 1
        return order


def balanced_capacities(total_items: int, capacities: List[int]) -> List[int]:
    """
    Distribute `total_items` across heats with given maximum `capacities`
    as evenly as possible, preferring fuller later heats (FINA style: never a lonely 1-person heat if avoidable).
    """
    n = len(capacities)
    if n == 0 or total_items <= 0:
        return [0] * n

    counts = [0] * n
    rem = total_items
    # Fill evenly from last heat backward to first heat, respecting capacity
    # Round-robin in reverse order guarantees later heats >= earlier heats and max diff <= 1
    while rem > 0:
        progressed = False
        for i in range(n - 1, -1, -1):
            if rem > 0 and counts[i] < capacities[i]:
                counts[i] += 1
                rem -= 1
                progressed = True
        if not progressed:
            break
    return counts


def spread_by_unit(entries: List[Entry], heat_sizes: List[int], rng: random.Random) -> List[List[Entry]]:
    """
    Assign unseeded entries across heats of target `heat_sizes`, minimizing same-unit collisions in the same heat.
    """
    num_heats = len(heat_sizes)
    buckets: List[List[Entry]] = [[] for _ in range(num_heats)]
    unit_in_heat: List[Dict[int, int]] = [defaultdict(int) for _ in range(num_heats)]

    # Group by unit, largest units placed first so teammates get spread cleanly
    by_unit: Dict[int, List[Entry]] = defaultdict(list)
    for e in entries:
        by_unit[e.unit_id].append(e)

    unit_groups = list(by_unit.values())
    rng.shuffle(unit_groups)
    unit_groups.sort(key=len, reverse=True)

    for group in unit_groups:
        rng.shuffle(group)
        for ent in group:
            # Pick heat with remaining capacity, fewest teammates from same unit, and most remaining room
            candidates = [i for i in range(num_heats) if len(buckets[i]) < heat_sizes[i]]
            if not candidates:
                break
            rng.shuffle(candidates)
            candidates.sort(key=lambda i: (unit_in_heat[i][ent.unit_id], len(buckets[i]) / max(1, heat_sizes[i])))
            chosen = candidates[0]
            buckets[chosen].append(ent)
            unit_in_heat[chosen][ent.unit_id] += 1

    return buckets


def seed_single_event(
    db: Session,
    meet: Meet,
    event: Event,
    rng: random.Random,
    avoid_same_unit: bool = True,
) -> Dict[str, Any]:
    """
    Seed one event into Heats and LaneAssignments following FINA + SCUT exhibition rules:
      - Standard pool lane order (center-out: 4,5,3,6,2,7,1,8 for 8 lanes).
      - Exhibition (测试组) swimmers are placed in the LAST heat(s) on CONTIGUOUS high-numbered edge lanes
        (e.g., 2 exhibition swimmers -> lanes 7 and 8; 3 -> lanes 6, 7, 8; never split 1 and 8!).
      - Official swimmers in the last heat occupy the remaining lanes [1..L-k] in center-out priority.
      - Supports both seeded (with entry times -> fastest in last heat, fastest in center) and unseeded (random with unit dispersion).
    """
    lane_count = max(3, min(10, int(meet.lane_count or 8)))
    full_lane_order = center_out_lane_order(lane_count)

    # Clear existing heats & lanes belonging to this event
    old_heats = db.query(Heat).filter(Heat.meet_id == meet.id, Heat.event_id == event.id).all()
    for h in old_heats:
        db.delete(h)
    # Also remove any lane assignments for this event that might have been combined into another event's heat
    db.query(LaneAssignment).filter(LaneAssignment.meet_id == meet.id, LaneAssignment.event_id == event.id).delete()
    event.combined_with_event_id = None
    if event.status == "completed":
        event.status = "active"
    db.flush()

    entries = (
        db.query(Entry)
        .filter(Entry.meet_id == meet.id, Entry.event_id == event.id)
        .all()
    )
    if not entries or event.status == "cancelled":
        return {"event_id": event.id, "heats_created": 0, "lanes_created": 0}

    official = [e for e in entries if not e.is_exhibition]
    exhibition = [e for e in entries if e.is_exhibition]

    total = len(official) + len(exhibition)
    num_heats = max(1, math.ceil(total / lane_count))

    # Reserve exhibition slots in the LAST heat(s), contiguously from lane_count downward
    exh_per_heat = [0] * num_heats
    rem_exh = len(exhibition)
    for hi in range(num_heats - 1, -1, -1):
        take = min(lane_count, rem_exh)
        exh_per_heat[hi] = take
        rem_exh -= take
        if rem_exh == 0:
            break

    # Remaining capacities for official swimmers in each heat
    off_caps = [lane_count - exh_per_heat[hi] for hi in range(num_heats)]

    # Compute balanced total heat sizes: distribute official swimmers so total sizes (off + exh) are balanced!
    # Start with exh_per_heat, then greedily add official swimmers into heats with smallest total size (preferring later heats on tie)
    off_per_heat = [0] * num_heats
    rem_off = len(official)
    while rem_off > 0:
        candidates = [hi for hi in range(num_heats) if off_per_heat[hi] < off_caps[hi]]
        if not candidates:
            break
        # Pick heat with minimum current total (off + exh); on tie, pick the later heat (so later heats are fuller)
        candidates.sort(key=lambda hi: (off_per_heat[hi] + exh_per_heat[hi], -hi))
        chosen = candidates[0]
        off_per_heat[chosen] += 1
        rem_off -= 1

    # Check if official entries have seed times
    has_seed_times = any(e.seed_time_ms is not None for e in official)
    if has_seed_times:
        # Sort slowest -> fastest (None = slowest, placed in earliest heats)
        def seed_key(e: Entry) -> Tuple[int, int]:
            if e.seed_time_ms is None:
                return (0, 0)
            return (1, -e.seed_time_ms)  # slower (larger ms) comes earlier

        official_sorted = sorted(official, key=seed_key)
        off_buckets: List[List[Entry]] = []
        pos = 0
        for sz in off_per_heat:
            # Inside each heat, order fastest -> slowest for center-out lane assignment
            chunk = official_sorted[pos : pos + sz]
            chunk.sort(key=lambda e: (0, e.seed_time_ms) if e.seed_time_ms is not None else (1, 0))
            off_buckets.append(chunk)
            pos += sz
    else:
        if avoid_same_unit:
            off_buckets = spread_by_unit(official, off_per_heat, rng)
        else:
            shuffled = list(official)
            rng.shuffle(shuffled)
            off_buckets = []
            pos = 0
            for sz in off_per_heat:
                off_buckets.append(shuffled[pos : pos + sz])
                pos += sz

    # Sort exhibition entries (seeded fastest first if seed times, else keep stable/shuffled)
    exh_ordered = sorted(
        exhibition,
        key=lambda e: (0, e.seed_time_ms) if e.seed_time_ms is not None else (1, e.id),
    )
    exh_buckets: List[List[Entry]] = [[] for _ in range(num_heats)]
    pos = 0
    for hi in range(num_heats):
        cnt = exh_per_heat[hi]
        if cnt > 0:
            exh_buckets[hi] = exh_ordered[pos : pos + cnt]
            pos += cnt

    heats_created = 0
    lanes_created = 0

    for hi in range(num_heats):
        heat = Heat(
            meet_id=meet.id,
            event_id=event.id,
            round_type=event.round_type,
            heat_no=hi + 1,
            status="scheduled",
        )
        db.add(heat)
        db.flush()
        heats_created += 1

        exh_cnt = len(exh_buckets[hi])
        # Contiguous high-numbered edge lanes for exhibition: [lane_count - exh_cnt + 1 .. lane_count]
        exh_lanes = list(range(lane_count - exh_cnt + 1, lane_count + 1)) if exh_cnt > 0 else []
        # Available lanes for official swimmers: [1 .. lane_count - exh_cnt], ordered by pool center-out priority
        avail_set = set(range(1, lane_count - exh_cnt + 1))
        off_lane_order = [ln for ln in full_lane_order if ln in avail_set]

        for idx, ent in enumerate(off_buckets[hi]):
            la = LaneAssignment(
                meet_id=meet.id,
                heat_id=heat.id,
                event_id=event.id,
                entry_id=ent.id,
                lane_no=off_lane_order[idx],
                status="PENDING",
            )
            db.add(la)
            lanes_created += 1

        for idx, ent in enumerate(exh_buckets[hi]):
            la = LaneAssignment(
                meet_id=meet.id,
                heat_id=heat.id,
                event_id=event.id,
                entry_id=ent.id,
                lane_no=exh_lanes[idx],
                status="PENDING",
                remark="测试",
            )
            db.add(la)
            lanes_created += 1

    db.flush()
    return {"event_id": event.id, "heats_created": heats_created, "lanes_created": lanes_created}


def estimate_schedule_times(db: Session, meet: Meet, start_hhmm: str = "08:30") -> None:
    """No-op: predicted event clock times removed per user preference."""
    return None


def seed_events(
    db: Session,
    meet: Meet,
    event_ids: Optional[List[int]] = None,
    random_seed: Optional[int] = None,
    avoid_same_unit: bool = True,
    force_unlocked: bool = False,
) -> Dict[str, Any]:
    """Seed specified events (or all active unlocked events) and update estimated schedule times."""
    rng = random.Random(random_seed)
    all_meet_events = {
        e.id: e
        for e in db.query(Event).filter(Event.meet_id == meet.id, Event.status != "cancelled").all()
    }

    q = db.query(Event).filter(Event.meet_id == meet.id, Event.status != "cancelled")
    if event_ids is not None:
        # If re-seeding a primary combined event, include any secondary events combined with it so they never get orphaned!
        expanded_ids = set(event_ids)
        for e in all_meet_events.values():
            if e.combined_with_event_id in expanded_ids:
                expanded_ids.add(e.id)
        # If re-seeding a secondary event out of a primary combined event, also refresh the primary combined label/heats
        for eid in list(event_ids):
            ev_obj = all_meet_events.get(eid)
            if ev_obj and ev_obj.combined_with_event_id and ev_obj.combined_with_event_id in all_meet_events:
                expanded_ids.add(ev_obj.combined_with_event_id)
                for sib in all_meet_events.values():
                    if sib.combined_with_event_id == ev_obj.combined_with_event_id:
                        expanded_ids.add(sib.id)
        q = q.filter(Event.id.in_(list(expanded_ids)))
    events = q.order_by(Event.sort_order, Event.event_no).all()

    results = []
    skipped_locked = []
    for ev in events:
        primary_ev = all_meet_events.get(ev.combined_with_event_id) if ev.combined_with_event_id else None
        eff_locked = bool(ev.heats_locked or (primary_ev and primary_ev.heats_locked))
        if eff_locked and not force_unlocked:
            skipped_locked.append(ev.id)
            continue
        res = seed_single_event(db, meet, ev, rng=rng, avoid_same_unit=avoid_same_unit)
        results.append(res)

    estimate_schedule_times(db, meet)
    db.commit()
    return {
        "seeded_events": len(results),
        "skipped_locked": skipped_locked,
        "details": results,
    }


def combine_events_into_heats(
    db: Session,
    meet: Meet,
    primary_event_id: int,
    secondary_event_ids: List[int],
) -> Dict[str, Any]:
    """
    Combine 2+ small events into shared pool heats (并组比赛):
    All entries swim together in the primary event's heats (keeping each LaneAssignment.event_id
    intact so official rankings and points remain 100% independent per event!).
    Exhibition entries still go to the last heat's contiguous high edge lanes.
    """
    lane_count = max(3, min(10, int(meet.lane_count or 8)))
    all_ids = [primary_event_id] + [eid for eid in secondary_event_ids if eid != primary_event_id]
    events = {
        e.id: e
        for e in db.query(Event).filter(Event.meet_id == meet.id, Event.id.in_(all_ids)).all()
    }
    if primary_event_id not in events:
        raise ValueError("主项目不存在")
    for e_chk in events.values():
        if e_chk.heats_locked:
            raise ValueError(f"项目「{format_event_full_name(e_chk.gender, e_chk.name)}」已锁定，请先解锁后再并组")

    # Detach and re-seed any third-party events that were previously combined with any of `all_ids`
    ex_partners = (
        db.query(Event)
        .filter(
            Event.meet_id == meet.id,
            Event.combined_with_event_id.in_(all_ids),
            ~Event.id.in_(all_ids),
        )
        .all()
    )
    rng_ex = random.Random(42)
    for ex_ev in ex_partners:
        ex_ev.combined_with_event_id = None
        db.flush()
        seed_single_event(db, meet, ex_ev, rng=rng_ex)

    # Gather entries from all combined events
    all_entries: List[Entry] = (
        db.query(Entry)
        .filter(Entry.meet_id == meet.id, Entry.event_id.in_(all_ids))
        .all()
    )
    if not all_entries:
        raise ValueError("所选项目没有报名记录")

    # Clear existing heats & lanes for all combined events
    for eid in all_ids:
        for h in db.query(Heat).filter(Heat.meet_id == meet.id, Heat.event_id == eid).all():
            db.delete(h)
        db.query(LaneAssignment).filter(LaneAssignment.meet_id == meet.id, LaneAssignment.event_id == eid).delete()
        if events[eid].status == "completed":
            events[eid].status = "active"
    db.flush()

    primary_ev = events[primary_event_id]
    primary_ev.combined_with_event_id = None
    combined_names = [format_event_full_name(primary_ev.gender, primary_ev.name)]
    for sid in secondary_event_ids:
        if sid in events and sid != primary_event_id:
            events[sid].combined_with_event_id = primary_event_id
            combined_names.append(format_event_full_name(events[sid].gender, events[sid].name))

    official = [e for e in all_entries if not e.is_exhibition]
    exhibition = [e for e in all_entries if e.is_exhibition]
    # Keep entries grouped nicely by event order
    order_rank = {eid: i for i, eid in enumerate(all_ids)}
    official.sort(key=lambda e: (order_rank.get(e.event_id, 99), e.id))
    exhibition.sort(key=lambda e: (order_rank.get(e.event_id, 99), e.id))

    total = len(official) + len(exhibition)
    num_heats = max(1, math.ceil(total / lane_count))

    exh_per_heat = [0] * num_heats
    rem_exh = len(exhibition)
    for hi in range(num_heats - 1, -1, -1):
        take = min(lane_count, rem_exh)
        exh_per_heat[hi] = take
        rem_exh -= take

    off_caps = [lane_count - exh_per_heat[hi] for hi in range(num_heats)]
    off_per_heat = balanced_capacities(len(official), off_caps)

    full_order = center_out_lane_order(lane_count)
    off_pos = 0
    exh_pos = 0
    combined_label = " + ".join(combined_names) + "（并组）"

    for hi in range(num_heats):
        heat = Heat(
            meet_id=meet.id,
            event_id=primary_event_id,
            round_type=primary_ev.round_type,
            heat_no=hi + 1,
            is_combined=True,
            combined_label=combined_label,
            status="scheduled",
        )
        db.add(heat)
        db.flush()

        e_cnt = exh_per_heat[hi]
        exh_lanes = list(range(lane_count - e_cnt + 1, lane_count + 1)) if e_cnt > 0 else []
        avail = set(range(1, lane_count - e_cnt + 1))
        off_lanes = [ln for ln in full_order if ln in avail]

        for idx, ent in enumerate(official[off_pos : off_pos + off_per_heat[hi]]):
            db.add(LaneAssignment(
                meet_id=meet.id,
                heat_id=heat.id,
                event_id=ent.event_id,
                entry_id=ent.id,
                lane_no=off_lanes[idx],
                status="PENDING",
            ))
        off_pos += off_per_heat[hi]

        for idx, ent in enumerate(exhibition[exh_pos : exh_pos + e_cnt]):
            db.add(LaneAssignment(
                meet_id=meet.id,
                heat_id=heat.id,
                event_id=ent.event_id,
                entry_id=ent.id,
                lane_no=exh_lanes[idx],
                status="PENDING",
                remark="测试",
            ))
        exh_pos += e_cnt

    estimate_schedule_times(db, meet)
    db.commit()
    return {"primary_event_id": primary_event_id, "combined_label": combined_label, "heats": num_heats}
