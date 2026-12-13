import json
import re
from collections import defaultdict
from datetime import datetime
from typing import Optional
from urllib.parse import quote
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import Athlete, Entry, Event, Meet, Official, Unit
from backend.routers.heats import get_all_heats
from backend.routers.meets import _serialize_meet
from backend.schemas import format_event_full_name
from backend.services.backup import create_backup_zip_bytes, restore_backup_zip_bytes
from backend.services.exports_docx import (
    export_bulletin_docx,
    export_call_sheet_docx,
    export_certificates_docx,
    export_program_docx,
    export_results_book_docx,
    export_timing_sheet_docx,
)
from backend.services.exports_xlsx import (
    export_awards_xlsx,
    export_program_xlsx,
    export_registration_template_xlsx,
    export_results_book_xlsx,
)
from backend.services.scoring import (
    compute_medal_table,
    compute_team_standings,
    get_all_events_ranked_results,
    get_awards_list,
    get_event_ranked_results,
)

router = APIRouter(prefix="/api", tags=["exports"])

MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _safe_filename(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|\r\n]+', "", name).strip()


def _short_session_tag(session_label: str) -> str:
    if not session_label:
        return ""
    m = re.match(r"^(第\d+场|第[一二三四五六七八九十]+场)", session_label.strip())
    return m.group(1) if m else session_label.split("（")[0].strip()


def _download_response(content: bytes, filename: str, media_type: str) -> Response:
    clean = _safe_filename(filename)
    encoded = quote(clean)
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f"attachment; filename=\"export\"; filename*=UTF-8''{encoded}",
        },
    )


def _get_meet_or_404(db: Session, meet_id: int) -> Meet:
    m = db.query(Meet).filter(Meet.id == meet_id).first()
    if not m:
        raise HTTPException(404, "赛事不存在")
    return m


@router.get("/meets/{meet_id}/export/program.docx")
def download_program_docx(meet_id: int, db: Session = Depends(get_db)):
    m = _get_meet_or_404(db, meet_id)
    return _download_response(export_program_docx(db, m), f"{m.name}-秩序册.docx", MIME_DOCX)


@router.get("/meets/{meet_id}/export/program.xlsx")
def download_program_xlsx(meet_id: int, db: Session = Depends(get_db)):
    m = _get_meet_or_404(db, meet_id)
    return _download_response(export_program_xlsx(db, m), f"{m.name}-秩序册.xlsx", MIME_XLSX)


@router.get("/meets/{meet_id}/export/call-sheet.docx")
def download_call_sheet_docx(meet_id: int, db: Session = Depends(get_db)):
    m = _get_meet_or_404(db, meet_id)
    return _download_response(export_call_sheet_docx(db, m), f"{m.name}-检录单.docx", MIME_DOCX)


@router.get("/meets/{meet_id}/export/timing-sheet.docx")
def download_timing_sheet_docx(meet_id: int, event_id: Optional[int] = None, db: Session = Depends(get_db)):
    m = _get_meet_or_404(db, meet_id)
    if event_id is not None:
        ev = db.query(Event).filter(Event.id == event_id, Event.meet_id == meet_id).first()
        if ev:
            s_tag = _short_session_tag(ev.session_label or m.session_label or "")
            full_ev = f"{ev.gender}子{ev.name}" if ev.gender in ("男", "女") else ev.name
            prefix = f"{s_tag}-" if s_tag else ""
            fname = f"{m.name}-{prefix}第{ev.event_no}项-{full_ev}-游泳成绩记录表.docx"
        else:
            fname = f"{m.name}-单项游泳成绩记录表.docx"
    else:
        fname = f"{m.name}-游泳成绩记录表.docx"
    return _download_response(export_timing_sheet_docx(db, m, event_id=event_id), fname, MIME_DOCX)


@router.get("/meets/{meet_id}/export/bulletin.docx")
def download_bulletin_docx(meet_id: int, event_id: Optional[int] = None, db: Session = Depends(get_db)):
    m = _get_meet_or_404(db, meet_id)
    if event_id is not None:
        ev = db.query(Event).filter(Event.id == event_id, Event.meet_id == meet_id).first()
        if ev:
            s_tag = _short_session_tag(ev.session_label or m.session_label or "")
            full_ev = f"{ev.gender}子{ev.name}" if ev.gender in ("男", "女") else ev.name
            prefix = f"{s_tag}-" if s_tag else ""
            fname = f"{m.name}-{prefix}第{ev.event_no}项-{full_ev}-成绩公告单.docx"
        else:
            fname = f"{m.name}-单项成绩公告单.docx"
    else:
        fname = f"{m.name}-全部项目成绩公告单.docx"
    return _download_response(export_bulletin_docx(db, m, event_id=event_id), fname, MIME_DOCX)


@router.get("/meets/{meet_id}/export/results-book.docx")
def download_results_book_docx(meet_id: int, db: Session = Depends(get_db)):
    m = _get_meet_or_404(db, meet_id)
    return _download_response(export_results_book_docx(db, m), f"{m.name}-比赛成绩册.docx", MIME_DOCX)


@router.get("/meets/{meet_id}/export/results-book.xlsx")
def download_results_book_xlsx(meet_id: int, db: Session = Depends(get_db)):
    m = _get_meet_or_404(db, meet_id)
    return _download_response(export_results_book_xlsx(db, m), f"{m.name}-比赛成绩册.xlsx", MIME_XLSX)


@router.get("/meets/{meet_id}/export/certificates.docx")
def download_certificates_docx(
    meet_id: int,
    scope: str = "all",
    mode: str = "full",
    max_rank: int = 8,
    db: Session = Depends(get_db),
):
    m = _get_meet_or_404(db, meet_id)
    scope_cn = {"all": "全部", "team": "团体", "individual": "个人", "relay": "接力"}.get(scope, "全部")
    mode_cn = "套打版" if mode == "overlay" else "完整版"
    fname = f"{m.name}-奖状-{scope_cn}前{max_rank}名-{mode_cn}.docx"
    return _download_response(
        export_certificates_docx(db, m, scope=scope, mode=mode, max_rank=max_rank),
        fname,
        MIME_DOCX,
    )


@router.get("/meets/{meet_id}/export/awards.xlsx")
def download_awards_xlsx(meet_id: int, max_rank: int = 8, db: Session = Depends(get_db)):
    m = _get_meet_or_404(db, meet_id)
    return _download_response(export_awards_xlsx(db, m, max_rank=max_rank), f"{m.name}-获奖与综测名单汇总.xlsx", MIME_XLSX)


@router.get("/meets/{meet_id}/export/registration-template.xlsx")
def download_reg_template(meet_id: int, db: Session = Depends(get_db)):
    m = _get_meet_or_404(db, meet_id)
    return _download_response(export_registration_template_xlsx(db, m), f"{m.name}-标准电子报名表模板.xlsx", MIME_XLSX)


@router.get("/meets/{meet_id}/print-data")
def get_print_bundle(meet_id: int, event_id: Optional[int] = None, max_rank: int = 8, db: Session = Depends(get_db)):
    """Unified JSON payload powering instant pixel-perfect A4 browser print views (incl. full 秩序册 & 成绩册)."""
    m = _get_meet_or_404(db, meet_id)
    meet_info = _serialize_meet(db, m)
    heats_data = get_all_heats(meet_id, db)

    events = (
        db.query(Event)
        .filter(Event.meet_id == meet_id, Event.status != "cancelled")
        .order_by(Event.sort_order, Event.event_no)
        .all()
    )
    event_map = {e.id: e for e in events}
    if event_id is not None:
        event_results = [get_event_ranked_results(db, m, event_id)]
    else:
        event_results = get_all_events_ranked_results(db, m, include_cancelled=False)

    # Full roster & officials for 《秩序册》 PDF print view
    units = db.query(Unit).filter(Unit.meet_id == meet_id).order_by(Unit.sort_order, Unit.id).all()
    athletes = (
        db.query(Athlete)
        .filter(Athlete.meet_id == meet_id)
        .order_by(Athlete.unit_id, Athlete.is_exhibition, Athlete.gender, Athlete.id)
        .all()
    )
    entries = db.query(Entry).filter(Entry.meet_id == meet_id).all()
    officials = db.query(Official).filter(Official.meet_id == meet_id).order_by(Official.sort_order, Official.id).all()

    ath_events = defaultdict(list)
    unit_relay_counts = defaultdict(lambda: defaultdict(int))
    for ent in entries:
        ev = event_map.get(ent.event_id)
        if not ev:
            continue
        if ent.is_relay_team:
            r_label = format_event_full_name(ev.gender, ev.name) + ("(测试)" if ent.is_exhibition else "")
            unit_relay_counts[ent.unit_id][r_label] += 1
        elif ent.athlete_id and ev.name not in ath_events[ent.athlete_id]:
            ath_events[ent.athlete_id].append(ev.name)

    aths_by_unit = defaultdict(list)
    for a in athletes:
        aths_by_unit[a.unit_id].append({
            "id": a.id,
            "name": a.name,
            "gender": a.gender,
            "student_id": a.student_id,
            "is_exhibition": bool(a.is_exhibition),
            "remark": a.remark or "",
            "events": ath_events.get(a.id, []),
        })

    units_full = []
    for u in units:
        ul = aths_by_unit.get(u.id, [])
        r_list = [
            f"{lbl}×{cnt}队" if cnt > 1 else lbl
            for lbl, cnt in unit_relay_counts.get(u.id, {}).items()
        ]
        units_full.append({
            "id": u.id,
            "name": u.name,
            "short_name": u.short_name or u.name,
            "leader": u.leader or "",
            "coach": u.coach or "",
            "staff": u.staff or "",
            "men_count": sum(1 for a in ul if a["gender"] == "男"),
            "women_count": sum(1 for a in ul if a["gender"] == "女"),
            "exhibition_count": sum(1 for a in ul if a["is_exhibition"]),
            "total_count": len(ul),
            "relay_events": r_list,
            "athletes": ul,
        })

    # Attach session_label onto heats.events entries for clean session grouping in PDF
    for hev in heats_data.get("events", []):
        ev_obj = event_map.get(hev["id"])
        hev["session_label"] = (ev_obj.session_label if ev_obj else "") or m.session_label or ""

    return {
        "meet": meet_info,
        "heats": heats_data,
        "units_full": units_full,
        "officials": [
            {
                "id": o.id,
                "category": o.category,
                "role": o.role,
                "name": o.name,
                "level": o.level,
                "organization": o.organization,
                "remark": o.remark,
            }
            for o in officials
        ],
        "event_results": event_results,
        "team_standings": compute_team_standings(db, m),
        "medal_table": compute_medal_table(db, m),
        "awards": get_awards_list(db, m, max_rank=max_rank),
    }


@router.get("/backup/download")
def download_backup():
    data = create_backup_zip_bytes()
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    return _download_response(data, f"比赛数据备份-{ts}.zip", "application/zip")


@router.post("/backup/restore")
async def restore_backup(file: UploadFile = File(...)):
    content = await file.read()
    try:
        return restore_backup_zip_bytes(content)
    except Exception as exc:
        raise HTTPException(400, f"恢复失败：{exc}")
