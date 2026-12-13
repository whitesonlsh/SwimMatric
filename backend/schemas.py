import copy
import json
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
from backend.models import DEFAULT_MEET_CONFIG


def format_event_full_name(gender: str, name: str) -> str:
    return f"{gender}子{name}" if gender in ("男", "女") else name


def merge_meet_config_dict(base_cfg: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    for k, v in patch.items():
        if k == "certificate_layout" and isinstance(v, dict):
            for ck, cv in v.items():
                if ck == "fields" and isinstance(cv, dict):
                    base_cfg["certificate_layout"].setdefault("fields", {})
                    for fk, fv in cv.items():
                        if isinstance(fv, dict) and fk in base_cfg["certificate_layout"]["fields"]:
                            base_cfg["certificate_layout"]["fields"][fk].update(fv)
                        else:
                            base_cfg["certificate_layout"]["fields"][fk] = fv
                else:
                    base_cfg["certificate_layout"][ck] = cv
        else:
            base_cfg[k] = v
    return base_cfg


def parse_meet_config(config_json: Optional[str]) -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_MEET_CONFIG)
    if config_json:
        try:
            loaded = json.loads(config_json)
            if isinstance(loaded, dict):
                merge_meet_config_dict(cfg, loaded)
        except Exception:
            pass
    return cfg


class MeetCreate(BaseModel):
    name: str
    subtitle: str = ""
    organizer: str = ""
    undertaker: str = ""
    co_organizer: str = ""
    start_date: str = ""
    end_date: str = ""
    date_display: str = ""
    session_label: str = ""
    venue: str = ""
    pool_length: int = 50
    lane_count: int = Field(default=8, ge=3, le=10)
    timing_type: str = "hand"
    regulations_text: str = ""
    config: Optional[Dict[str, Any]] = None
    preset: Optional[str] = None  # e.g. "scut_2026"


class MeetUpdate(BaseModel):
    name: Optional[str] = None
    subtitle: Optional[str] = None
    organizer: Optional[str] = None
    undertaker: Optional[str] = None
    co_organizer: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    date_display: Optional[str] = None
    session_label: Optional[str] = None
    venue: Optional[str] = None
    pool_length: Optional[int] = None
    lane_count: Optional[int] = Field(default=None, ge=3, le=10)
    timing_type: Optional[str] = None
    regulations_text: Optional[str] = None
    config: Optional[Dict[str, Any]] = None


class GroupCreate(BaseModel):
    name: str
    is_exhibition: bool = False
    sort_order: int = 0
    age_min: Optional[int] = None
    age_max: Optional[int] = None


class GroupUpdate(BaseModel):
    name: Optional[str] = None
    is_exhibition: Optional[bool] = None
    sort_order: Optional[int] = None
    age_min: Optional[int] = None
    age_max: Optional[int] = None


class UnitCreate(BaseModel):
    name: str
    short_name: str = ""
    leader: str = ""
    coach: str = ""
    staff: str = ""
    doctor: str = ""
    contact: str = ""
    base_score: float = 0.0
    disqualified_team: bool = False
    disqualified_reason: str = ""
    sort_order: int = 0


class UnitUpdate(BaseModel):
    name: Optional[str] = None
    short_name: Optional[str] = None
    leader: Optional[str] = None
    coach: Optional[str] = None
    staff: Optional[str] = None
    doctor: Optional[str] = None
    contact: Optional[str] = None
    base_score: Optional[float] = None
    disqualified_team: Optional[bool] = None
    disqualified_reason: Optional[str] = None
    sort_order: Optional[int] = None


class OfficialCreate(BaseModel):
    category: str = "裁判员"
    role: str = ""
    name: str
    gender: str = ""
    level: str = ""
    organization: str = ""
    phone: str = ""
    remark: str = ""
    sort_order: int = 0


class OfficialUpdate(BaseModel):
    category: Optional[str] = None
    role: Optional[str] = None
    name: Optional[str] = None
    gender: Optional[str] = None
    level: Optional[str] = None
    organization: Optional[str] = None
    phone: Optional[str] = None
    remark: Optional[str] = None
    sort_order: Optional[int] = None


class EventCreate(BaseModel):
    event_no: int = 1
    name: str
    gender: str
    stroke: str = "自由泳"
    distance: int = 50
    is_relay: bool = False
    relay_size: int = 4
    group_id: Optional[int] = None
    round_type: str = "决赛"
    advancement_count: int = 8
    session_date: str = ""
    session_label: str = ""
    scheduled_time: str = ""
    estimated_minutes_per_heat: int = 3
    status: str = "active"
    points_multiplier: Optional[float] = None
    sort_order: int = 0


class EventUpdate(BaseModel):
    event_no: Optional[int] = None
    name: Optional[str] = None
    gender: Optional[str] = None
    stroke: Optional[str] = None
    distance: Optional[int] = None
    is_relay: Optional[bool] = None
    relay_size: Optional[int] = None
    group_id: Optional[int] = None
    round_type: Optional[str] = None
    advancement_count: Optional[int] = None
    session_date: Optional[str] = None
    session_label: Optional[str] = None
    scheduled_time: Optional[str] = None
    estimated_minutes_per_heat: Optional[int] = None
    status: Optional[str] = None
    heats_locked: Optional[bool] = None
    points_multiplier: Optional[float] = None
    sort_order: Optional[int] = None


class AthleteCreate(BaseModel):
    unit_id: int
    group_id: Optional[int] = None
    student_id: str = ""
    bib_number: str = ""
    name: str
    english_name: str = ""
    gender: str
    birth_date: str = ""
    height: str = ""
    weight: str = ""
    bone_age: str = ""
    is_exhibition: bool = False
    remark: str = ""
    event_ids: List[int] = Field(default_factory=list)


class AthleteUpdate(BaseModel):
    unit_id: Optional[int] = None
    group_id: Optional[int] = None
    student_id: Optional[str] = None
    bib_number: Optional[str] = None
    name: Optional[str] = None
    english_name: Optional[str] = None
    gender: Optional[str] = None
    birth_date: Optional[str] = None
    height: Optional[str] = None
    weight: Optional[str] = None
    bone_age: Optional[str] = None
    is_exhibition: Optional[bool] = None
    remark: Optional[str] = None
    event_ids: Optional[List[int]] = None


class EntryCreate(BaseModel):
    event_id: int
    unit_id: int
    group_id: Optional[int] = None
    athlete_id: Optional[int] = None
    is_relay_team: bool = False
    relay_team_label: str = ""
    relay_members: List[Dict[str, Any]] = Field(default_factory=list)
    seed_time_str: str = ""
    is_exhibition: bool = False
    remark: str = ""


class EntryUpdate(BaseModel):
    event_id: Optional[int] = None
    unit_id: Optional[int] = None
    group_id: Optional[int] = None
    relay_team_label: Optional[str] = None
    relay_members: Optional[List[Dict[str, Any]]] = None
    seed_time_str: Optional[str] = None
    is_exhibition: Optional[bool] = None
    remark: Optional[str] = None


class FolderScanRequest(BaseModel):
    folder_path: str
    split_exhibition_relay_teams: int = 1  # how to handle >4 swimmers in exhibition relay (e.g. 1 team or auto split every 4)
    auto_split_relay_by_four: bool = False


class ImportCommitRequest(BaseModel):
    preview_data: Dict[str, Any]
    replace_existing: bool = False
    strip_school_prefix: str = ""
    auto_split_relay_teams: bool = False  # if True, any unit with >4 relay members splits into A/B teams
    auto_split_exhibition_relay: bool = False  # backward-compatible alias


class ImportReauditRequest(BaseModel):
    preview_data: Dict[str, Any]
    remove_files: List[str] = Field(default_factory=list)


class SeedRequest(BaseModel):
    event_ids: Optional[List[int]] = None  # None = all active unlocked events
    random_seed: Optional[int] = None
    avoid_same_unit: bool = True
    force_unlocked: bool = False


class LaneSwapRequest(BaseModel):
    source_lane_id: int
    target_heat_id: int
    target_lane_no: int


class CombineEventsRequest(BaseModel):
    primary_event_id: int
    secondary_event_ids: List[int]


class LaneResultInput(BaseModel):
    lane_id: int
    result_time_str: Optional[str] = None
    watch1_str: Optional[str] = None
    watch2_str: Optional[str] = None
    watch3_str: Optional[str] = None
    watches_str: Optional[List[Optional[str]]] = None
    reaction_time_str: Optional[str] = None
    splits: Optional[List[Dict[str, Any]]] = None  # [{distance: int, cum_str: str}]
    status: str = "OK"  # PENDING / OK / DNS_EXCUSED / DNS_UNEXCUSED / DNF / DSQ / DQ_IMPERSONATION
    dq_reason: str = ""
    remark: Optional[str] = None


class BatchResultUpdate(BaseModel):
    results: List[LaneResultInput]


class ReorderEventsRequest(BaseModel):
    event_ids: List[int]
