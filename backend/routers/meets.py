import io
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from PIL import Image
from sqlalchemy.orm import Session

from backend.database import UPLOADS_DIR, get_db
from backend.models import (
    Athlete,
    CompetitionGroup,
    DEFAULT_MEET_CONFIG,
    Entry,
    Event,
    Heat,
    LaneAssignment,
    Meet,
    Official,
    Unit,
)
from backend.schemas import (
    EventCreate,
    EventUpdate,
    GroupCreate,
    GroupUpdate,
    MeetCreate,
    MeetUpdate,
    OfficialCreate,
    OfficialUpdate,
    ReorderEventsRequest,
    format_event_full_name,
    merge_meet_config_dict,
    parse_meet_config,
)
from backend.services.importer import UNIVERSITY_STANDARD_EVENTS
from backend.services.scoring import recalculate_all_meet_results
from backend.services.seeding import estimate_schedule_times

router = APIRouter(prefix="/api", tags=["meets"])


def _serialize_meet(db: Session, m: Meet) -> Dict[str, Any]:
    return {
        "id": m.id,
        "name": m.name,
        "subtitle": m.subtitle,
        "organizer": m.organizer,
        "undertaker": m.undertaker,
        "co_organizer": m.co_organizer,
        "start_date": m.start_date,
        "end_date": m.end_date,
        "date_display": m.date_display,
        "session_label": m.session_label,
        "venue": m.venue,
        "pool_length": m.pool_length,
        "lane_count": m.lane_count,
        "timing_type": m.timing_type,
        "regulations_text": m.regulations_text,
        "cover_image_url": f"/api/uploads/{Path(m.cover_image_path).name}" if m.cover_image_path and Path(m.cover_image_path).exists() else "",
        "cover_logo_url": f"/api/uploads/{Path(m.cover_logo_path).name}" if m.cover_logo_path and Path(m.cover_logo_path).exists() else "",
        "config": parse_meet_config(m.config_json),
        "stats": {
            "units": db.query(Unit).filter(Unit.meet_id == m.id).count(),
            "athletes": db.query(Athlete).filter(Athlete.meet_id == m.id).count(),
            "events": db.query(Event).filter(Event.meet_id == m.id, Event.status != "cancelled").count(),
            "entries": db.query(Entry).filter(Entry.meet_id == m.id).count(),
            "heats": db.query(Heat).filter(Heat.meet_id == m.id).count(),
            "completed_events": db.query(Event).filter(Event.meet_id == m.id, Event.status == "completed").count(),
        },
        "created_at": m.created_at.isoformat() if m.created_at else "",
    }


@router.get("/meets")
def list_meets(db: Session = Depends(get_db)):
    meets = db.query(Meet).order_by(Meet.id.desc()).all()
    return [_serialize_meet(db, m) for m in meets]


SCUT_JINYANGGUANG_REGULATIONS_TEMPLATE = """为深入贯彻实施“师生健康 中国健康”计划，活跃校园体育文化生活，全面提升学生体质健康水平，培养我校学生对游泳的兴趣，提高我校学生游泳技术水平，特举办{year}年华南理工大学金阳光系列赛事“金阳光杯”游泳挑战赛。现将竞赛规程和比赛赛程公布如下：

一、主办单位：华南理工大学体育运动委员会
二、承办单位：体育学院
三、协办单位：华南理工大学游泳协会
四、竞赛日期：{date_display}
五、竞赛地点：华南理工大学五山校区道明游泳馆

六、竞赛项目
1、男子项目：50米蝶泳、50米仰泳、50米蛙泳、50米自由泳、100米蝶泳、100米仰泳、100米蛙泳、100米自由泳、4×50米自由泳接力、4×50米混合泳接力；
2、女子项目：50米蝶泳、50米仰泳、50米蛙泳、50米自由泳、100米仰泳、100米蛙泳、100米自由泳、4×50米自由泳接力、4×50米混合泳接力；

七、参赛条件
1、凡本校在籍本科生、研究生，身体健康、热爱游泳运动且具备一定游泳技能者，均可报名参加。高水平游泳专项、体育学院游泳专项学生可参赛，成绩不计入单项排名及团体总分。
2、参赛者以学院为单位报名参赛，每人限报两项个人项目，接力项目不限；各单项每单位限报2人，各接力项目每单位限报1队；报名人数少于3人（队）的项目，取消该项目比赛，允许其改项；
3、各单位报领队1名，教练员1名。

八、竞赛办法
1、按照国家最新颁布的《游泳竞赛规则》执行；
2、所有项目都不进行预赛，均采用一次性分组决赛；按成绩排列名次，如同一项目出现成绩相同者则名次并列，无下一名次；
3、视比赛情况可并组比赛；
4、所有项目的比赛允许水下出发；
5、4×50米混合泳接力：泳姿按50米仰泳、50米蛙泳、50米蝶泳、50米自由泳的顺序进行；

九、录取名次及计分办法
1、团体总分奖励前八名。（如团体总分相等，以第一名多者名次列前，以此类推）；
2、所有参赛运动员，在{year}-{next_year}年度综合测评中，按照《华南理工大学本科生综合测评及奖励办法》的相关规定，给予奖励加分；工作人员给予相应的志愿时加分；
3、所有项目均录取前八名，按9、7、6、5、4、3、2、1计分，接力项目加倍计分；
4、单项比赛名次相同者，得分与下一（或多个）名次分值之和平均计算，无下一名次；
5、发现冒名顶替者，取消该项目的比赛成绩及所在学院的团体总分；

十、报名方式
请各参赛单位在规定报名截止时间前提交电子版报名表及《自愿参赛责任及风险告知书》（请在本届赛事设置中补充本届截止时间、接收邮箱与联系人信息）。
邮件统一命名：“金阳光杯游泳报名+学院名称”

十一、其它事项
1、请各参赛单位自行做好选拔、组织工作，不能连续游完100米者禁止参赛；
2、参赛者必须符合当年参加游泳运动的体检要求，了解自己的身体状况，参赛时须携带身份证、学生证、校园卡，否则不得参赛；
3、所有参赛运动员必须戴泳帽，女运动员须穿连体泳衣，服装不符合要求者取消参赛资格；
4、参赛运动员需按照比赛规程按时参加比赛，无故弃权1项，团体总分扣2分；如运动员临时出现紧急情况不能参加比赛，需学院领队统一填写请假说明书，找裁判长签字后交到大会编排记录处；
5、凡参赛的运动员需签署《自愿参赛责任及风险告知书》，以学院为单位签署，于比赛当日送交大会编排记录处；
6、未尽事宜，由华南理工大学体育运动委员会解释。"""


@router.post("/meets")
def create_meet(payload: MeetCreate, db: Session = Depends(get_db)):
    cfg = parse_meet_config(json.dumps(payload.config) if payload.config else "{}")
    explicit_cfg = payload.config or {}

    if payload.preset in ("scut_jinyangguang", "scut_2026", "university_standard", "university_19"):
        now_dt = datetime.now()
        year = now_dt.year
        today_str = now_dt.strftime("%Y-%m-%d")
        is_scut = payload.preset in ("scut_jinyangguang", "scut_2026")
        s_date = payload.start_date or today_str
        date_dot = s_date.replace("-", ".")
        default_session = f"第1场（{date_dot} 上午 08:30）"
        if "sessions" not in explicit_cfg:
            cfg["sessions"] = [
                {"no": 1, "date": s_date, "period": "上午", "start_time": "08:30", "label": default_session}
            ]
        if is_scut:
            if "strip_school_prefix" not in explicit_cfg:
                cfg["strip_school_prefix"] = "华南理工大学"
            if "certificate_layout" not in explicit_cfg:
                cfg["certificate_layout"]["org_title"] = "华南理工大学体育运动委员会"
            default_name = f"{year}年华南理工大学“金阳光杯”游泳挑战赛"
            default_organizer = "华南理工大学体育运动委员会"
            default_undertaker = "体育学院"
            default_co_organizer = "华南理工大学游泳协会"
            default_venue = "华南理工大学五山校区道明游泳馆"
            default_date_display = payload.date_display or f"{year}年（待定具体比赛日期）"
            default_reg = SCUT_JINYANGGUANG_REGULATIONS_TEMPLATE.format(
                year=year,
                next_year=year + 1,
                date_display=default_date_display,
            )
            default_group_name = "阳光组"
            cover_logo = UPLOADS_DIR / "scut_2026_cover_logo.jpeg"
            cover_art = UPLOADS_DIR / "scut_2026_cover_artwork.jpeg"
            logo_path = str(cover_logo) if cover_logo.exists() else ""
            art_path = str(cover_art) if cover_art.exists() else ""
        else:
            default_name = "高校游泳比赛（标准19项模板）"
            default_organizer = "体育运动委员会"
            default_undertaker = ""
            default_co_organizer = ""
            default_venue = "标准游泳馆"
            default_date_display = payload.date_display or s_date
            default_reg = ""
            default_group_name = "普通组"
            logo_path = ""
            art_path = ""

        m = Meet(
            name=payload.name or default_name,
            subtitle=payload.subtitle or "",
            organizer=payload.organizer or default_organizer,
            undertaker=payload.undertaker or default_undertaker,
            co_organizer=payload.co_organizer or default_co_organizer,
            start_date=s_date,
            end_date=payload.end_date or s_date,
            date_display=default_date_display,
            session_label=payload.session_label or default_session,
            venue=payload.venue or default_venue,
            pool_length=payload.pool_length or 50,
            lane_count=payload.lane_count or 8,
            timing_type="hand",
            regulations_text=payload.regulations_text or default_reg,
            cover_logo_path=logo_path,
            cover_image_path=art_path,
            config_json=json.dumps(cfg, ensure_ascii=False),
        )
        db.add(m)
        db.flush()
        db.add(CompetitionGroup(meet_id=m.id, name=default_group_name, is_exhibition=False, sort_order=1))
        db.add(CompetitionGroup(meet_id=m.id, name="测试组（不计分）", is_exhibition=True, sort_order=2))
        for ev_no, gender, name, stroke, dist, is_relay in UNIVERSITY_STANDARD_EVENTS:
            db.add(Event(
                meet_id=m.id,
                event_no=ev_no,
                name=name,
                gender=gender,
                stroke=stroke,
                distance=dist,
                is_relay=is_relay,
                relay_size=4,
                round_type="决赛",
                session_date=m.start_date,
                session_label=m.session_label,
                estimated_minutes_per_heat=4 if dist >= 100 else 3,
                sort_order=ev_no,
            ))
        db.commit()
        db.refresh(m)
        return _serialize_meet(db, m)

    s_date = payload.start_date or ""
    date_dot = s_date.replace("-", ".")
    first_label = f"第1场（{date_dot + ' ' if date_dot else ''}上午 08:30）"
    if not payload.config or "sessions" not in payload.config:
        cfg["sessions"] = [
            {"no": 1, "date": s_date, "period": "上午", "start_time": "08:30", "label": first_label}
        ]
    m = Meet(
        name=payload.name,
        subtitle=payload.subtitle,
        organizer=payload.organizer,
        undertaker=payload.undertaker,
        co_organizer=payload.co_organizer,
        start_date=payload.start_date,
        end_date=payload.end_date,
        date_display=payload.date_display or payload.start_date,
        session_label=payload.session_label or first_label,
        venue=payload.venue,
        pool_length=payload.pool_length,
        lane_count=payload.lane_count,
        timing_type=payload.timing_type,
        regulations_text=payload.regulations_text,
        config_json=json.dumps(cfg, ensure_ascii=False),
    )
    db.add(m)
    db.flush()
    db.add(CompetitionGroup(meet_id=m.id, name="普通组", is_exhibition=False, sort_order=1))
    db.commit()
    db.refresh(m)
    return _serialize_meet(db, m)


@router.get("/meets/{meet_id}")
def get_meet(meet_id: int, db: Session = Depends(get_db)):
    m = db.query(Meet).filter(Meet.id == meet_id).first()
    if not m:
        raise HTTPException(404, "赛事不存在")
    return _serialize_meet(db, m)


@router.put("/meets/{meet_id}")
def update_meet(meet_id: int, payload: MeetUpdate, db: Session = Depends(get_db)):
    m = db.query(Meet).filter(Meet.id == meet_id).first()
    if not m:
        raise HTTPException(404, "赛事不存在")
    data = payload.model_dump(exclude_unset=True)
    config_changed = False
    if "config" in data and data["config"] is not None:
        cur_cfg = parse_meet_config(m.config_json)
        merge_meet_config_dict(cur_cfg, data["config"])
        m.config_json = json.dumps(cur_cfg, ensure_ascii=False)
        config_changed = True
        del data["config"]
    for k, v in data.items():
        setattr(m, k, v)
    db.commit()
    if config_changed:
        recalculate_all_meet_results(db, m)
    db.refresh(m)
    return _serialize_meet(db, m)


@router.delete("/meets/{meet_id}")
def delete_meet(meet_id: int, db: Session = Depends(get_db)):
    m = db.query(Meet).filter(Meet.id == meet_id).first()
    if not m:
        raise HTTPException(404, "赛事不存在")
    db.delete(m)
    db.commit()
    return {"deleted": True}


@router.post("/meets/{meet_id}/cover")
async def upload_cover_asset(
    meet_id: int,
    kind: str = Form("artwork"),  # logo | artwork
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    m = db.query(Meet).filter(Meet.id == meet_id).first()
    if not m:
        raise HTTPException(404, "赛事不存在")
    ext = Path(file.filename or "cover.png").suffix.lower() or ".png"
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(400, "仅支持 PNG / JPG / WEBP 图片")
    content = await file.read()
    try:
        img = Image.open(io.BytesIO(content))
        img.load()
    except Exception:
        raise HTTPException(400, "无效的图片文件")

    # Convert WEBP (or non-standard modes) to PNG so python-docx add_picture() never fails
    if ext == ".webp":
        out_buf = io.BytesIO()
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA")
        img.save(out_buf, format="PNG")
        content = out_buf.getvalue()
        ext = ".png"

    fname = f"meet_{meet_id}_{kind}_{datetime.now().strftime('%Y%m%d%H%M%S_%f')}{ext}"
    dest = UPLOADS_DIR / fname
    dest.write_bytes(content)
    if kind == "logo":
        m.cover_logo_path = str(dest)
    else:
        m.cover_image_path = str(dest)
    db.commit()
    return {"url": f"/api/uploads/{fname}", "kind": kind}


# ---- Groups ----

@router.get("/meets/{meet_id}/groups")
def list_groups(meet_id: int, db: Session = Depends(get_db)):
    rows = db.query(CompetitionGroup).filter(CompetitionGroup.meet_id == meet_id).order_by(CompetitionGroup.sort_order, CompetitionGroup.id).all()
    return [
        {
            "id": g.id,
            "name": g.name,
            "is_exhibition": g.is_exhibition,
            "sort_order": g.sort_order,
            "age_min": g.age_min,
            "age_max": g.age_max,
        }
        for g in rows
    ]


@router.post("/meets/{meet_id}/groups")
def create_group(meet_id: int, payload: GroupCreate, db: Session = Depends(get_db)):
    g = CompetitionGroup(meet_id=meet_id, **payload.model_dump())
    db.add(g)
    db.commit()
    db.refresh(g)
    return {"id": g.id, "name": g.name, "is_exhibition": g.is_exhibition, "sort_order": g.sort_order}


@router.put("/meets/{meet_id}/groups/{group_id}")
def update_group(meet_id: int, group_id: int, payload: GroupUpdate, db: Session = Depends(get_db)):
    g = db.query(CompetitionGroup).filter(CompetitionGroup.id == group_id, CompetitionGroup.meet_id == meet_id).first()
    if not g:
        raise HTTPException(404, "组别不存在")
    updates = payload.model_dump(exclude_unset=True)
    exh_changed = "is_exhibition" in updates and updates["is_exhibition"] is not None and bool(updates["is_exhibition"]) != bool(g.is_exhibition)
    for k, v in updates.items():
        setattr(g, k, v)
    db.flush()
    if exh_changed:
        is_exh = bool(g.is_exhibition)
        for ath in db.query(Athlete).filter(Athlete.meet_id == meet_id, Athlete.group_id == group_id).all():
            ath.is_exhibition = is_exh
        for ent in db.query(Entry).filter(Entry.meet_id == meet_id, Entry.group_id == group_id).all():
            ent.is_exhibition = is_exh
        db.flush()
        meet = db.query(Meet).filter(Meet.id == meet_id).first()
        if meet:
            recalculate_all_meet_results(db, meet)
    db.commit()
    return {"id": g.id, "name": g.name, "is_exhibition": g.is_exhibition, "sort_order": g.sort_order}


@router.delete("/meets/{meet_id}/groups/{group_id}")
def delete_group(meet_id: int, group_id: int, db: Session = Depends(get_db)):
    g = db.query(CompetitionGroup).filter(CompetitionGroup.id == group_id, CompetitionGroup.meet_id == meet_id).first()
    if not g:
        raise HTTPException(404, "组别不存在")
    db.delete(g)
    db.commit()
    return {"deleted": True}


# ---- Officials ----

@router.get("/meets/{meet_id}/officials")
def list_officials(meet_id: int, db: Session = Depends(get_db)):
    rows = db.query(Official).filter(Official.meet_id == meet_id).order_by(Official.sort_order, Official.id).all()
    return [
        {
            "id": o.id, "category": o.category, "role": o.role, "name": o.name,
            "gender": o.gender, "level": o.level, "organization": o.organization,
            "phone": o.phone, "remark": o.remark, "sort_order": o.sort_order,
        }
        for o in rows
    ]


@router.post("/meets/{meet_id}/officials")
def create_official(meet_id: int, payload: OfficialCreate, db: Session = Depends(get_db)):
    o = Official(meet_id=meet_id, **payload.model_dump())
    db.add(o)
    db.commit()
    db.refresh(o)
    return {"id": o.id, "name": o.name, "category": o.category, "role": o.role}


@router.put("/meets/{meet_id}/officials/{official_id}")
def update_official(meet_id: int, official_id: int, payload: OfficialUpdate, db: Session = Depends(get_db)):
    o = db.query(Official).filter(Official.id == official_id, Official.meet_id == meet_id).first()
    if not o:
        raise HTTPException(404, "人员不存在")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(o, k, v)
    db.commit()
    return {"id": o.id, "updated": True}


@router.delete("/meets/{meet_id}/officials/{official_id}")
def delete_official(meet_id: int, official_id: int, db: Session = Depends(get_db)):
    o = db.query(Official).filter(Official.id == official_id, Official.meet_id == meet_id).first()
    if not o:
        raise HTTPException(404, "人员不存在")
    db.delete(o)
    db.commit()
    return {"deleted": True}


# ---- Events / Schedule ----

@router.get("/meets/{meet_id}/events")
def list_events(meet_id: int, db: Session = Depends(get_db)):
    events = db.query(Event).filter(Event.meet_id == meet_id).order_by(Event.sort_order, Event.event_no).all()
    entries = db.query(Entry).filter(Entry.meet_id == meet_id).all()
    heats = db.query(Heat).filter(Heat.meet_id == meet_id).all()

    off_cnt = {}
    exh_cnt = {}
    for e in entries:
        if e.is_exhibition:
            exh_cnt[e.event_id] = exh_cnt.get(e.event_id, 0) + 1
        else:
            off_cnt[e.event_id] = off_cnt.get(e.event_id, 0) + 1
    heat_cnt = {}
    for h in heats:
        heat_cnt[h.event_id] = heat_cnt.get(h.event_id, 0) + 1

    return [
        {
            "id": ev.id,
            "event_no": ev.event_no,
            "name": ev.name,
            "gender": ev.gender,
            "full_name": format_event_full_name(ev.gender, ev.name),
            "stroke": ev.stroke,
            "distance": ev.distance,
            "is_relay": ev.is_relay,
            "relay_size": ev.relay_size,
            "group_id": ev.group_id,
            "round_type": ev.round_type,
            "advancement_count": ev.advancement_count,
            "session_date": ev.session_date,
            "session_label": ev.session_label,
            "scheduled_time": ev.scheduled_time,
            "estimated_minutes_per_heat": ev.estimated_minutes_per_heat,
            "combined_with_event_id": ev.combined_with_event_id,
            "status": ev.status,
            "heats_locked": ev.heats_locked,
            "points_multiplier": ev.points_multiplier,
            "sort_order": ev.sort_order,
            "official_count": off_cnt.get(ev.id, 0),
            "exhibition_count": exh_cnt.get(ev.id, 0),
            "total_count": off_cnt.get(ev.id, 0) + exh_cnt.get(ev.id, 0),
            "heat_count": heat_cnt.get(ev.id, 0),
        }
        for ev in events
    ]


@router.post("/meets/{meet_id}/events")
def create_event(meet_id: int, payload: EventCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    if data.get("sort_order", 0) == 0:
        max_o = db.query(Event).filter(Event.meet_id == meet_id).count()
        data["sort_order"] = max_o + 1
        if data.get("event_no", 1) == 1 and max_o > 0:
            data["event_no"] = max_o + 1
    ev = Event(meet_id=meet_id, **data)
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return {"id": ev.id, "event_no": ev.event_no, "name": ev.name}


@router.put("/meets/{meet_id}/events/{event_id}")
def update_event(meet_id: int, event_id: int, payload: EventUpdate, db: Session = Depends(get_db)):
    ev = db.query(Event).filter(Event.id == event_id, Event.meet_id == meet_id).first()
    if not ev:
        raise HTTPException(404, "项目不存在")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(ev, k, v)
    # Keep lock state synchronized across combined primary & secondary events
    if "heats_locked" in updates and updates["heats_locked"] is not None:
        lock_val = bool(updates["heats_locked"])
        primary_id = ev.combined_with_event_id or ev.id
        for rel_ev in db.query(Event).filter(
            Event.meet_id == meet_id,
            (Event.id == primary_id) | (Event.combined_with_event_id == primary_id),
        ).all():
            rel_ev.heats_locked = lock_val
    db.commit()
    return {"id": ev.id, "updated": True}


@router.delete("/meets/{meet_id}/events/{event_id}")
def delete_event(meet_id: int, event_id: int, db: Session = Depends(get_db)):
    ev = db.query(Event).filter(Event.id == event_id, Event.meet_id == meet_id).first()
    if not ev:
        raise HTTPException(404, "项目不存在")
    db.delete(ev)
    db.commit()
    return {"deleted": True}


@router.post("/meets/{meet_id}/events/reorder")
def reorder_events(meet_id: int, payload: ReorderEventsRequest, db: Session = Depends(get_db)):
    meet = db.query(Meet).filter(Meet.id == meet_id).first()
    if not meet:
        raise HTTPException(404, "赛事不存在")
    events = {e.id: e for e in db.query(Event).filter(Event.meet_id == meet_id).all()}
    for idx, eid in enumerate(payload.event_ids, 1):
        if eid in events:
            events[eid].sort_order = idx
            events[eid].event_no = idx
    estimate_schedule_times(db, meet)
    db.commit()
    return {"reordered": True}
