import json
from collections import defaultdict
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Athlete, CompetitionGroup, Entry, Event, Meet, Unit
from backend.schemas import (
    AthleteCreate,
    AthleteUpdate,
    EntryCreate,
    EntryUpdate,
    FolderScanRequest,
    ImportCommitRequest,
    ImportReauditRequest,
    UnitCreate,
    UnitUpdate,
    format_event_full_name,
)
from backend.services.conflicts import compute_multi_event_conflicts
from backend.services.importer import (
    audit_meet_entries,
    commit_import_preview,
    preview_and_audit_workbooks,
    reaudit_preview_excluding_files,
    scan_local_folder_files,
)
from backend.services.scoring import parse_time_to_ms, recalculate_all_meet_results, recalculate_event_results

router = APIRouter(prefix="/api", tags=["entries"])


# ---- Units ----

@router.get("/meets/{meet_id}/units")
def list_units(meet_id: int, db: Session = Depends(get_db)):
    units = db.query(Unit).filter(Unit.meet_id == meet_id).order_by(Unit.sort_order, Unit.id).all()
    athletes = db.query(Athlete).filter(Athlete.meet_id == meet_id).all()
    by_u = defaultdict(list)
    for a in athletes:
        by_u[a.unit_id].append(a)
    out = []
    for u in units:
        al = by_u.get(u.id, [])
        out.append({
            "id": u.id,
            "name": u.name,
            "short_name": u.short_name,
            "leader": u.leader,
            "coach": u.coach,
            "staff": u.staff,
            "doctor": u.doctor,
            "contact": u.contact,
            "base_score": u.base_score,
            "disqualified_team": u.disqualified_team,
            "disqualified_reason": u.disqualified_reason,
            "sort_order": u.sort_order,
            "men_count": sum(1 for a in al if a.gender == "男"),
            "women_count": sum(1 for a in al if a.gender == "女"),
            "exhibition_count": sum(1 for a in al if a.is_exhibition),
            "total_count": len(al),
        })
    return out


@router.post("/meets/{meet_id}/units")
def create_unit(meet_id: int, payload: UnitCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    if not data.get("short_name"):
        data["short_name"] = data["name"]
    if data.get("sort_order", 0) == 0:
        data["sort_order"] = db.query(Unit).filter(Unit.meet_id == meet_id).count() + 1
    u = Unit(meet_id=meet_id, **data)
    db.add(u)
    db.commit()
    db.refresh(u)
    return {"id": u.id, "name": u.name}


@router.put("/meets/{meet_id}/units/{unit_id}")
def update_unit(meet_id: int, unit_id: int, payload: UnitUpdate, db: Session = Depends(get_db)):
    u = db.query(Unit).filter(Unit.id == unit_id, Unit.meet_id == meet_id).first()
    if not u:
        raise HTTPException(404, "单位不存在")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(u, k, v)
    db.commit()
    return {"id": u.id, "updated": True}


@router.delete("/meets/{meet_id}/units/{unit_id}")
def delete_unit(meet_id: int, unit_id: int, db: Session = Depends(get_db)):
    u = db.query(Unit).filter(Unit.id == unit_id, Unit.meet_id == meet_id).first()
    if not u:
        raise HTTPException(404, "单位不存在")
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    db.delete(u)
    db.flush()
    if meet:
        recalculate_all_meet_results(db, meet)
    else:
        db.commit()
    return {"deleted": True}


@router.post("/meets/{meet_id}/units/auto-bibs")
def auto_assign_bibs(meet_id: int, db: Session = Depends(get_db)):
    """Auto-assign unique sequential athlete bib numbers grouped by unit (collision-free even for >50 athletes/unit)."""
    units = db.query(Unit).filter(Unit.meet_id == meet_id).order_by(Unit.sort_order, Unit.id).all()
    aths_by_u = {}
    max_men = 0
    max_women = 0
    for u in units:
        aths = db.query(Athlete).filter(Athlete.meet_id == meet_id, Athlete.unit_id == u.id).order_by(Athlete.gender, Athlete.id).all()
        men = [a for a in aths if a.gender == "男"]
        women = [a for a in aths if a.gender != "男"]
        aths_by_u[u.id] = (men, women)
        max_men = max(max_men, len(men))
        max_women = max(max_women, len(women))

    # Preserve classic 4-digit Suomei numbering (0101 / 0151) when teams fit <=50 men & <=49 women; auto-expand stride otherwise
    if max_men <= 50 and max_women <= 49 and len(units) < 100:
        half_stride = 50
        unit_stride = 100
        width = 4
    else:
        half_stride = max(50, ((max(max_men, max_women) + 10) // 10) * 10)
        unit_stride = half_stride * 2
        width = max(4, len(str((len(units) + 1) * unit_stride)))

    assigned = 0
    for ui, u in enumerate(units, 1):
        prefix = ui * unit_stride
        men, women = aths_by_u[u.id]
        for i, a in enumerate(men, 1):
            a.bib_number = f"{prefix + i:0{width}d}"
            assigned += 1
        for i, a in enumerate(women, 1):
            a.bib_number = f"{prefix + half_stride + i:0{width}d}"
            assigned += 1
        if men:
            u.bib_start_m = men[0].bib_number
            u.bib_end_m = men[-1].bib_number
        if women:
            u.bib_start_f = women[0].bib_number
            u.bib_end_f = women[-1].bib_number
    db.commit()
    return {"assigned": assigned}


# ---- Athletes ----

@router.get("/meets/{meet_id}/athletes")
def list_athletes(meet_id: int, db: Session = Depends(get_db)):
    units = {u.id: u for u in db.query(Unit).filter(Unit.meet_id == meet_id).all()}
    groups = {g.id: g for g in db.query(CompetitionGroup).filter(CompetitionGroup.meet_id == meet_id).all()}
    events = {e.id: e for e in db.query(Event).filter(Event.meet_id == meet_id).all()}
    entries = db.query(Entry).filter(Entry.meet_id == meet_id).all()

    ath_entries: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for ent in entries:
        ev = events.get(ent.event_id)
        if not ev:
            continue
        if ent.is_relay_team:
            for m in json.loads(ent.relay_members_json or "[]"):
                aid = m.get("athlete_id")
                if aid:
                    ath_entries[aid].append({
                        "entry_id": ent.id,
                        "event_id": ev.id,
                        "event_no": ev.event_no,
                        "event_name": ev.name,
                        "is_relay": True,
                    })
        elif ent.athlete_id:
            ath_entries[ent.athlete_id].append({
                "entry_id": ent.id,
                "event_id": ev.id,
                "event_no": ev.event_no,
                "event_name": ev.name,
                "is_relay": False,
                "seed_time_str": ent.seed_time_str,
            })

    athletes = db.query(Athlete).filter(Athlete.meet_id == meet_id).order_by(Athlete.unit_id, Athlete.is_exhibition, Athlete.gender, Athlete.id).all()
    return [
        {
            "id": a.id,
            "unit_id": a.unit_id,
            "unit_name": units[a.unit_id].name if a.unit_id in units else "",
            "group_id": a.group_id,
            "group_name": groups[a.group_id].name if a.group_id in groups else "",
            "student_id": a.student_id,
            "bib_number": a.bib_number,
            "name": a.name,
            "english_name": a.english_name,
            "gender": a.gender,
            "birth_date": a.birth_date,
            "height": a.height,
            "weight": a.weight,
            "bone_age": a.bone_age,
            "is_exhibition": a.is_exhibition,
            "remark": a.remark,
            "entries": ath_entries.get(a.id, []),
            "event_ids": [x["event_id"] for x in ath_entries.get(a.id, []) if not x["is_relay"]],
        }
        for a in athletes
    ]


def _sync_athlete_in_relay_entries(db: Session, meet_id: int, ath: Athlete, remove: bool = False) -> None:
    relays = db.query(Entry).filter(Entry.meet_id == meet_id, Entry.is_relay_team == True).all()  # noqa: E712
    for rent in relays:
        try:
            members = json.loads(rent.relay_members_json or "[]")
        except Exception:
            continue
        changed = False
        new_members = []
        for m in members:
            if m.get("athlete_id") == ath.id:
                changed = True
                if not remove:
                    new_members.append({**m, "name": ath.name, "student_id": ath.student_id})
            else:
                new_members.append(m)
        if changed:
            for idx, m in enumerate(new_members, 1):
                m["leg"] = idx
            rent.relay_members_json = json.dumps(new_members, ensure_ascii=False)


@router.post("/meets/{meet_id}/athletes")
def create_athlete(meet_id: int, payload: AthleteCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    event_ids = data.pop("event_ids", [])
    if data.get("group_id"):
        grp = db.query(CompetitionGroup).filter(CompetitionGroup.id == data["group_id"]).first()
        if grp and grp.is_exhibition:
            data["is_exhibition"] = True
    ath = Athlete(meet_id=meet_id, **data)
    db.add(ath)
    db.flush()

    for eid in event_ids:
        ev = db.query(Event).filter(Event.id == eid, Event.meet_id == meet_id).first()
        if ev and not ev.is_relay and ev.gender in (ath.gender, "混合"):
            db.add(Entry(
                meet_id=meet_id,
                event_id=ev.id,
                unit_id=ath.unit_id,
                group_id=ath.group_id,
                athlete_id=ath.id,
                is_relay_team=False,
                is_exhibition=ath.is_exhibition,
                remark="测试" if ath.is_exhibition else "",
            ))
    db.commit()
    db.refresh(ath)
    return {"id": ath.id, "name": ath.name}


@router.put("/meets/{meet_id}/athletes/{athlete_id}")
def update_athlete(meet_id: int, athlete_id: int, payload: AthleteUpdate, db: Session = Depends(get_db)):
    ath = db.query(Athlete).filter(Athlete.id == athlete_id, Athlete.meet_id == meet_id).first()
    if not ath:
        raise HTTPException(404, "运动员不存在")
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    data = payload.model_dump(exclude_unset=True)
    event_ids = data.pop("event_ids", None)
    old_exh = bool(ath.is_exhibition)
    for k, v in data.items():
        setattr(ath, k, v)
    db.flush()

    _sync_athlete_in_relay_entries(db, meet_id, ath, remove=False)

    # Sync exhibition/unit flags to existing individual entries & filter incompatible gender events
    cur_entries = db.query(Entry).filter(
        Entry.meet_id == meet_id,
        Entry.athlete_id == ath.id,
        Entry.is_relay_team == False,  # noqa: E712
    ).all()
    ev_map = {e.id: e for e in db.query(Event).filter(Event.meet_id == meet_id).all()}
    affected_event_ids = set()

    for e in list(cur_entries):
        ev_obj = ev_map.get(e.event_id)
        if ev_obj and ev_obj.gender not in (ath.gender, "混合"):
            affected_event_ids.add(e.event_id)
            db.delete(e)
            cur_entries.remove(e)
            continue
        e.unit_id = ath.unit_id
        e.group_id = ath.group_id
        if bool(e.is_exhibition) != bool(ath.is_exhibition) or old_exh != bool(ath.is_exhibition):
            affected_event_ids.add(e.event_id)
        e.is_exhibition = ath.is_exhibition

    if event_ids is not None:
        cur_ev_map = {e.event_id: e for e in cur_entries}
        target_set = set(event_ids)
        for eid, ent in cur_ev_map.items():
            if eid not in target_set:
                affected_event_ids.add(eid)
                db.delete(ent)
        for eid in target_set:
            if eid not in cur_ev_map:
                ev = ev_map.get(eid)
                if ev and not ev.is_relay and ev.gender in (ath.gender, "混合"):
                    db.add(Entry(
                        meet_id=meet_id,
                        event_id=ev.id,
                        unit_id=ath.unit_id,
                        group_id=ath.group_id,
                        athlete_id=ath.id,
                        is_relay_team=False,
                        is_exhibition=ath.is_exhibition,
                        remark="测试" if ath.is_exhibition else "",
                    ))

    db.flush()
    if meet and affected_event_ids:
        for eid in affected_event_ids:
            recalculate_event_results(db, meet, eid)
    db.commit()
    return {"id": ath.id, "updated": True}


@router.delete("/meets/{meet_id}/athletes/{athlete_id}")
def delete_athlete(meet_id: int, athlete_id: int, db: Session = Depends(get_db)):
    ath = db.query(Athlete).filter(Athlete.id == athlete_id, Athlete.meet_id == meet_id).first()
    if not ath:
        raise HTTPException(404, "运动员不存在")
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    affected_eids = {
        e.event_id
        for e in db.query(Entry).filter(Entry.meet_id == meet_id, Entry.athlete_id == ath.id).all()
    }
    _sync_athlete_in_relay_entries(db, meet_id, ath, remove=True)
    db.delete(ath)
    db.flush()
    if meet and affected_eids:
        for eid in affected_eids:
            recalculate_event_results(db, meet, eid)
    db.commit()
    return {"deleted": True}


# ---- Entries (Individual + Relay Teams) ----

def _validate_and_normalize_relay_members(
    db: Session,
    meet_id: int,
    unit_id: int,
    event: Optional[Event],
    raw_members: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Validate optional relay lineup:
      - Empty list [] is always valid (unit-based relay registration without pre-assigned swimmers).
      - Every selected swimmer must be a registered athlete of the same unit in this meet.
      - No duplicate athlete_id within the same relay team.
      - If event is men-only or women-only, swimmer gender must match.
    """
    if not raw_members:
        return []
    ath_ids = [m.get("athlete_id") for m in raw_members if m.get("athlete_id")]
    if len(ath_ids) != len(set(ath_ids)):
        raise HTTPException(400, "同一接力队伍中不能重复选择同一名运动员")
    athletes_map = {
        a.id: a
        for a in db.query(Athlete)
        .filter(Athlete.meet_id == meet_id, Athlete.id.in_(ath_ids))
        .all()
    }
    normalized: List[Dict[str, Any]] = []
    for idx, m in enumerate(raw_members, 1):
        aid = m.get("athlete_id")
        if not aid:
            continue
        ath = athletes_map.get(int(aid))
        if not ath:
            raise HTTPException(400, "所选接力队员不在本次赛事报名名单中")
        if ath.unit_id != unit_id:
            raise HTTPException(400, f"运动员「{ath.name}」不属于该接力队所属参赛单位")
        if event and event.gender in ("男", "女") and ath.gender != event.gender:
            raise HTTPException(400, f"运动员「{ath.name}」（{ath.gender}）与项目「{format_event_full_name(event.gender, event.name)}」性别不符")
        normalized.append({
            "athlete_id": ath.id,
            "name": ath.name,
            "student_id": ath.student_id or "",
            "gender": ath.gender,
            "leg": int(m.get("leg") or idx),
        })
    normalized.sort(key=lambda x: x["leg"])
    for idx, item in enumerate(normalized, 1):
        item["leg"] = idx
    return normalized


@router.get("/meets/{meet_id}/entries")
def list_entries(meet_id: int, event_id: int = 0, db: Session = Depends(get_db)):
    q = db.query(Entry).filter(Entry.meet_id == meet_id)
    if event_id:
        q = q.filter(Entry.event_id == event_id)
    entries = q.order_by(Entry.event_id, Entry.is_exhibition, Entry.id).all()
    units = {u.id: u for u in db.query(Unit).filter(Unit.meet_id == meet_id).all()}
    athletes = {a.id: a for a in db.query(Athlete).filter(Athlete.meet_id == meet_id).all()}
    events = {e.id: e for e in db.query(Event).filter(Event.meet_id == meet_id).all()}
    return [
        {
            "id": e.id,
            "event_id": e.event_id,
            "event_no": events[e.event_id].event_no if e.event_id in events else 0,
            "event_gender": events[e.event_id].gender if e.event_id in events else "",
            "event_relay_size": events[e.event_id].relay_size if e.event_id in events else 4,
            "event_name": format_event_full_name(events[e.event_id].gender, events[e.event_id].name) if e.event_id in events else "",
            "unit_id": e.unit_id,
            "unit_name": units[e.unit_id].name if e.unit_id in units else "",
            "unit_short_name": (units[e.unit_id].short_name or units[e.unit_id].name) if e.unit_id in units else "",
            "athlete_id": e.athlete_id,
            "athlete_name": athletes[e.athlete_id].name if e.athlete_id in athletes else e.relay_team_label,
            "is_relay_team": e.is_relay_team,
            "relay_team_label": e.relay_team_label,
            "relay_members": json.loads(e.relay_members_json or "[]") if e.is_relay_team else [],
            "seed_time_str": e.seed_time_str,
            "seed_time_ms": e.seed_time_ms,
            "is_exhibition": e.is_exhibition,
            "remark": e.remark,
        }
        for e in entries
    ]


@router.post("/meets/{meet_id}/entries")
def create_entry(meet_id: int, payload: EntryCreate, db: Session = Depends(get_db)):
    ev = db.query(Event).filter(Event.id == payload.event_id, Event.meet_id == meet_id).first()
    if not ev:
        raise HTTPException(404, "比赛项目不存在")
    unit = db.query(Unit).filter(Unit.id == payload.unit_id, Unit.meet_id == meet_id).first()
    if not unit:
        raise HTTPException(404, "参赛单位不存在")

    seed_ms = None
    if payload.seed_time_str:
        try:
            seed_ms = parse_time_to_ms(payload.seed_time_str)
        except ValueError as exc:
            raise HTTPException(400, str(exc))

    is_relay = bool(payload.is_relay_team or ev.is_relay)
    relay_members: List[Dict[str, Any]] = []
    relay_label = (payload.relay_team_label or "").strip()
    if is_relay:
        relay_members = _validate_and_normalize_relay_members(db, meet_id, unit.id, ev, payload.relay_members or [])
        if not relay_label:
            existing_cnt = (
                db.query(Entry)
                .filter(
                    Entry.meet_id == meet_id,
                    Entry.event_id == ev.id,
                    Entry.unit_id == unit.id,
                    Entry.is_relay_team == True,  # noqa: E712
                )
                .count()
            )
            if existing_cnt == 0:
                relay_label = unit.name
            else:
                suffixes = ["A队", "B队", "C队", "D队", "E队", "F队"]
                suf = suffixes[existing_cnt] if existing_cnt < len(suffixes) else f"{existing_cnt + 1}队"
                relay_label = f"{unit.name}{suf}"

    ent = Entry(
        meet_id=meet_id,
        event_id=payload.event_id,
        unit_id=payload.unit_id,
        group_id=payload.group_id,
        athlete_id=None if is_relay else payload.athlete_id,
        is_relay_team=is_relay,
        relay_team_label=relay_label,
        relay_members_json=json.dumps(relay_members, ensure_ascii=False),
        seed_time_ms=seed_ms,
        seed_time_str=payload.seed_time_str,
        is_exhibition=payload.is_exhibition,
        remark=payload.remark or ("测试" if payload.is_exhibition else ""),
    )
    db.add(ent)
    db.commit()
    db.refresh(ent)
    return {"id": ent.id, "relay_team_label": ent.relay_team_label}


@router.put("/meets/{meet_id}/entries/{entry_id}")
def update_entry(meet_id: int, entry_id: int, payload: EntryUpdate, db: Session = Depends(get_db)):
    ent = db.query(Entry).filter(Entry.id == entry_id, Entry.meet_id == meet_id).first()
    if not ent:
        raise HTTPException(404, "报名项不存在")
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    data = payload.model_dump(exclude_unset=True)
    old_exh = bool(ent.is_exhibition)
    target_unit_id = data.get("unit_id", ent.unit_id)
    target_event_id = data.get("event_id", ent.event_id)
    ev = db.query(Event).filter(Event.id == target_event_id, Event.meet_id == meet_id).first()
    if "relay_members" in data:
        raw_mems = data.pop("relay_members") or []
        norm_mems = _validate_and_normalize_relay_members(db, meet_id, target_unit_id, ev, raw_mems)
        ent.relay_members_json = json.dumps(norm_mems, ensure_ascii=False)
    if "seed_time_str" in data:
        s = data["seed_time_str"] or ""
        try:
            ent.seed_time_ms = parse_time_to_ms(s) if s else None
        except ValueError as exc:
            raise HTTPException(400, str(exc))
    for k, v in data.items():
        setattr(ent, k, v)
    db.flush()
    if meet and bool(ent.is_exhibition) != old_exh:
        recalculate_event_results(db, meet, ent.event_id)
    db.commit()
    return {"id": ent.id, "updated": True}


@router.delete("/meets/{meet_id}/entries/{entry_id}")
def delete_entry(meet_id: int, entry_id: int, db: Session = Depends(get_db)):
    ent = db.query(Entry).filter(Entry.id == entry_id, Entry.meet_id == meet_id).first()
    if not ent:
        raise HTTPException(404, "报名项不存在")
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    eid = ent.event_id
    db.delete(ent)
    db.flush()
    if meet:
        recalculate_event_results(db, meet, eid)
    db.commit()
    return {"deleted": True}


@router.post("/meets/{meet_id}/entries/{entry_id}/split-relay")
def split_relay_team(meet_id: int, entry_id: int, team_size: int = 4, db: Session = Depends(get_db)):
    """Split a large relay entry (e.g., 8 exhibition swimmers) into multiple 4-person relay teams (A队, B队)."""
    ent = db.query(Entry).filter(Entry.id == entry_id, Entry.meet_id == meet_id, Entry.is_relay_team == True).first()  # noqa: E712
    if not ent:
        raise HTTPException(404, "接力报名项不存在")
    members = json.loads(ent.relay_members_json or "[]")
    if len(members) <= team_size:
        raise HTTPException(400, f"当前队员人数({len(members)})不足以拆分")
    unit = db.query(Unit).filter(Unit.id == ent.unit_id).first()
    base_name = unit.name if unit else ent.relay_team_label
    chunks = [members[i : i + team_size] for i in range(0, len(members), team_size)]
    labels = ["A队", "B队", "C队", "D队"]
    ent.relay_team_label = f"{base_name}{labels[0]}"
    ent.relay_members_json = json.dumps(chunks[0], ensure_ascii=False)
    created_ids = [ent.id]
    for ci, chunk in enumerate(chunks[1:], 1):
        lbl = f"{base_name}{labels[ci] if ci < len(labels) else f'{ci+1}队'}"
        new_ent = Entry(
            meet_id=meet_id,
            event_id=ent.event_id,
            unit_id=ent.unit_id,
            group_id=ent.group_id,
            athlete_id=None,
            is_relay_team=True,
            relay_team_label=lbl,
            relay_members_json=json.dumps(chunk, ensure_ascii=False),
            is_exhibition=ent.is_exhibition,
            remark=ent.remark,
        )
        db.add(new_ent)
        db.flush()
        created_ids.append(new_ent.id)
    db.commit()
    return {"split_count": len(chunks), "entry_ids": created_ids}


# ---- Excel Bulk Import & Rule Audit ----

@router.post("/meets/{meet_id}/import/preview-upload")
async def preview_upload_excel(
    meet_id: int,
    files: List[UploadFile] = File(...),
    existing_preview_json: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")
    existing_preview = None
    if existing_preview_json:
        try:
            existing_preview = json.loads(existing_preview_json)
        except Exception:
            existing_preview = None
    loaded = []
    for f in files:
        content = await f.read()
        loaded.append((f.filename or "upload.xlsx", content))
    return preview_and_audit_workbooks(db, meet, loaded, existing_preview=existing_preview)


@router.post("/meets/{meet_id}/import/reaudit")
def reaudit_import_preview(meet_id: int, payload: ImportReauditRequest, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")
    result = reaudit_preview_excluding_files(db, meet, payload.preview_data, payload.remove_files)
    return {"preview": result}


@router.post("/meets/{meet_id}/import/preview-folder")
def preview_folder_excel(meet_id: int, payload: FolderScanRequest, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")
    try:
        loaded = scan_local_folder_files(payload.folder_path)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not loaded:
        raise HTTPException(400, "该目录下未找到任何 .xls 或 .xlsx 报名表")
    return preview_and_audit_workbooks(db, meet, loaded)


@router.post("/meets/{meet_id}/import/commit")
def commit_import(meet_id: int, payload: ImportCommitRequest, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")
    return commit_import_preview(
        db,
        meet,
        payload.preview_data,
        replace_existing=payload.replace_existing,
        auto_split_relay_teams=bool(payload.auto_split_relay_teams or payload.auto_split_exhibition_relay),
    )


@router.get("/meets/{meet_id}/audit")
def get_live_audit(meet_id: int, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")
    return audit_meet_entries(db, meet)


@router.get("/meets/{meet_id}/conflicts")
def get_multi_event_conflicts(meet_id: int, min_gap: int = 2, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")
    return compute_multi_event_conflicts(db, meet, min_gap=min_gap)
