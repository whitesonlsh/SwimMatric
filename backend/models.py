from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship
from backend.database import Base


DEFAULT_MEET_CONFIG = {
    "points_table": [9, 7, 6, 5, 4, 3, 2, 1],
    "admission_count": 8,
    "decrement_admission": False,
    "decrement_delta": 1,
    "relay_multiplier": 2.0,
    "all_around_multiplier": 1.0,
    "record_break_bonus": 0.0,
    "record_tie_bonus": 0.0,
    "grade_bonus_enabled": False,
    "unexcused_dns_penalty": 2.0,
    "max_individual_events_per_athlete": 2,
    "max_athletes_per_unit_event": 2,
    "max_relays_per_unit_event": 1,
    "min_entries_to_hold": 3,
    "exhibition_lane_mode": "last_heat_high_edge",  # last heat contiguous high lanes (e.g. 7, 8)
    "heat_duration_minutes": 3,
    "use_short_unit_name_in_heats": False,
    "strip_school_prefix": "",
    "timing_entry_mode": "single",     # "single" | "multi_watch"
    "watch_count": 3,                  # 多表取中位模式下的手表数量 (2..8)
    "enable_rt": False,                # 是否开启 R.T. 出发反应时
    "enable_splits": False,            # 是否开启分段成绩记录
    "split_interval_400plus": 50,      # 400m及以上分段步长 (50 或 100)
    "show_behind": True,               # 成绩表是否显示「落后」列
    "sessions": [
        {"no": 1, "date": "", "period": "上午", "start_time": "08:30", "label": "第1场（上午 08:30）"}
    ],
    "certificate_layout": {
        "page_width_mm": 297,
        "page_height_mm": 210,
        "orientation": "landscape",
        "org_title": "",
        "cert_date": "",
        "fields": {
            "recipient": {"x": 55, "y": 78, "size": 22, "bold": True},
            "body": {"x": 55, "y": 98, "size": 16, "bold": False},
            "event_rank": {"x": 55, "y": 115, "size": 20, "bold": True},
            "score": {"x": 55, "y": 132, "size": 14, "bold": False},
            "issuer": {"x": 190, "y": 162, "size": 14, "bold": False},
            "date": {"x": 205, "y": 174, "size": 14, "bold": False},
        },
    },
}


class Meet(Base):
    __tablename__ = "meets"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    subtitle = Column(String(200), default="")
    organizer = Column(String(200), default="")       # 主办单位
    undertaker = Column(String(200), default="")      # 承办单位
    co_organizer = Column(String(200), default="")    # 协办单位
    start_date = Column(String(40), default="")       # e.g. 2026-12-13
    end_date = Column(String(40), default="")
    date_display = Column(String(100), default="")    # e.g. 2026年12月13日（星期日）
    session_label = Column(String(150), default="")   # e.g. 第一场（2026.12.13 上午8:30开始）
    venue = Column(String(200), default="")           # 比赛地点
    pool_length = Column(Integer, default=50)         # 50 or 25
    lane_count = Column(Integer, default=8)           # 3..10
    timing_type = Column(String(20), default="hand")  # hand / electronic
    regulations_text = Column(Text, default="")
    cover_image_path = Column(String(500), default="")
    cover_logo_path = Column(String(500), default="")
    config_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    groups = relationship("CompetitionGroup", back_populates="meet", cascade="all, delete-orphan")
    units = relationship("Unit", back_populates="meet", cascade="all, delete-orphan")
    officials = relationship("Official", back_populates="meet", cascade="all, delete-orphan")
    athletes = relationship("Athlete", back_populates="meet", cascade="all, delete-orphan")
    events = relationship("Event", back_populates="meet", cascade="all, delete-orphan")
    entries = relationship("Entry", back_populates="meet", cascade="all, delete-orphan")
    heats = relationship("Heat", back_populates="meet", cascade="all, delete-orphan")
    lanes = relationship("LaneAssignment", back_populates="meet", cascade="all, delete-orphan")


class CompetitionGroup(Base):
    __tablename__ = "competition_groups"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    is_exhibition = Column(Boolean, default=False)  # True = 测试组/不计名次和分数
    sort_order = Column(Integer, default=0)
    age_min = Column(Integer, nullable=True)
    age_max = Column(Integer, nullable=True)

    meet = relationship("Meet", back_populates="groups")


class Unit(Base):
    __tablename__ = "units"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(150), nullable=False)        # 规范全称
    short_name = Column(String(80), default="")       # 可选简称
    leader = Column(String(100), default="")
    coach = Column(String(100), default="")
    staff = Column(String(100), default="")
    doctor = Column(String(100), default="")
    contact = Column(String(100), default="")
    base_score = Column(Float, default=0.0)           # 基础分
    disqualified_team = Column(Boolean, default=False)  # 冒名顶替取消团体总分
    disqualified_reason = Column(String(200), default="")
    bib_start_m = Column(String(20), default="")
    bib_end_m = Column(String(20), default="")
    bib_start_f = Column(String(20), default="")
    bib_end_f = Column(String(20), default="")
    sort_order = Column(Integer, default=0)

    meet = relationship("Meet", back_populates="units")
    athletes = relationship("Athlete", back_populates="unit", cascade="all, delete-orphan")


class Official(Base):
    """Organizing committee / referees / staff directory (Suomei gzrylist)."""
    __tablename__ = "officials"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="CASCADE"), nullable=False, index=True)
    category = Column(String(80), default="裁判员")  # 组委会/主席团/仲裁/技术代表/裁判员/工作人员
    role = Column(String(80), default="")
    name = Column(String(80), nullable=False)
    gender = Column(String(10), default="")
    level = Column(String(40), default="")           # 裁判等级
    organization = Column(String(120), default="")
    phone = Column(String(50), default="")
    remark = Column(String(200), default="")
    sort_order = Column(Integer, default=0)

    meet = relationship("Meet", back_populates="officials")


class Athlete(Base):
    __tablename__ = "athletes"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="CASCADE"), nullable=False, index=True)
    unit_id = Column(Integer, ForeignKey("units.id", ondelete="CASCADE"), nullable=False, index=True)
    group_id = Column(Integer, ForeignKey("competition_groups.id", ondelete="SET NULL"), nullable=True, index=True)
    student_id = Column(String(60), default="")
    bib_number = Column(String(30), default="")      # 运动员号码
    name = Column(String(80), nullable=False)
    english_name = Column(String(100), default="")
    gender = Column(String(10), nullable=False)      # 男 / 女
    birth_date = Column(String(30), default="")
    height = Column(String(20), default="")
    weight = Column(String(20), default="")
    bone_age = Column(String(20), default="")
    is_exhibition = Column(Boolean, default=False)   # 测试组/不计分
    photo_path = Column(String(500), default="")     # Phase 2: 参赛证照片
    remark = Column(String(200), default="")

    meet = relationship("Meet", back_populates="athletes")
    unit = relationship("Unit", back_populates="athletes")
    group = relationship("CompetitionGroup")


class Event(Base):
    __tablename__ = "events"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="CASCADE"), nullable=False, index=True)
    event_no = Column(Integer, default=1)
    name = Column(String(100), nullable=False)       # e.g. 50米自由泳 / 4×50米自由泳接力
    gender = Column(String(10), nullable=False)      # 男 / 女 / 混合
    stroke = Column(String(30), default="自由泳")
    distance = Column(Integer, default=50)
    is_relay = Column(Boolean, default=False)
    relay_size = Column(Integer, default=4)
    group_id = Column(Integer, ForeignKey("competition_groups.id", ondelete="SET NULL"), nullable=True)
    round_type = Column(String(20), default="决赛")  # 决赛 / 预赛 / 半决赛
    advancement_count = Column(Integer, default=8)
    session_date = Column(String(40), default="")
    session_label = Column(String(150), default="")
    scheduled_time = Column(String(30), default="")
    estimated_minutes_per_heat = Column(Integer, default=3)
    combined_with_event_id = Column(Integer, ForeignKey("events.id", ondelete="SET NULL"), nullable=True)
    status = Column(String(20), default="active")    # active / cancelled / completed
    heats_locked = Column(Boolean, default=False)
    points_multiplier = Column(Float, nullable=True)
    sort_order = Column(Integer, default=0)

    meet = relationship("Meet", back_populates="events")
    group = relationship("CompetitionGroup")


class Entry(Base):
    __tablename__ = "entries"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="CASCADE"), nullable=False, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    unit_id = Column(Integer, ForeignKey("units.id", ondelete="CASCADE"), nullable=False, index=True)
    group_id = Column(Integer, ForeignKey("competition_groups.id", ondelete="SET NULL"), nullable=True)
    athlete_id = Column(Integer, ForeignKey("athletes.id", ondelete="CASCADE"), nullable=True, index=True)
    is_relay_team = Column(Boolean, default=False)
    relay_team_label = Column(String(120), default="")
    relay_members_json = Column(Text, default="[]")  # [{athlete_id, name, student_id, leg}]
    seed_time_ms = Column(Integer, nullable=True)
    seed_time_str = Column(String(30), default="")
    is_exhibition = Column(Boolean, default=False)
    remark = Column(String(200), default="")

    meet = relationship("Meet", back_populates="entries")
    event = relationship("Event")
    unit = relationship("Unit")
    athlete = relationship("Athlete")
    group = relationship("CompetitionGroup")


class Heat(Base):
    __tablename__ = "heats"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="CASCADE"), nullable=False, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    round_type = Column(String(20), default="决赛")
    heat_no = Column(Integer, default=1)
    is_combined = Column(Boolean, default=False)
    combined_label = Column(String(200), default="")
    scheduled_time = Column(String(30), default="")
    status = Column(String(20), default="scheduled")  # scheduled / in_progress / finished

    meet = relationship("Meet", back_populates="heats")
    event = relationship("Event")
    lanes = relationship("LaneAssignment", back_populates="heat", cascade="all, delete-orphan")


class LaneAssignment(Base):
    __tablename__ = "lane_assignments"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="CASCADE"), nullable=False, index=True)
    heat_id = Column(Integer, ForeignKey("heats.id", ondelete="CASCADE"), nullable=False, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    entry_id = Column(Integer, ForeignKey("entries.id", ondelete="CASCADE"), nullable=False, index=True)
    lane_no = Column(Integer, nullable=False)

    # Hand/electronic timing
    watch1_ms = Column(Integer, nullable=True)
    watch2_ms = Column(Integer, nullable=True)
    watch3_ms = Column(Integer, nullable=True)
    watches_json = Column(Text, default="[]")  # [w1_ms, w2_ms, ..., wN_ms]
    result_time_ms = Column(Integer, nullable=True)
    result_time_str = Column(String(30), default="")
    reaction_time_ms = Column(Integer, nullable=True)
    reaction_time_str = Column(String(20), default="")
    splits_json = Column(Text, default="[]")  # [{distance, cum_ms, cum_str, lap_ms, lap_str}]

    # Status: PENDING / OK / DNS_EXCUSED / DNS_UNEXCUSED / DNF / DSQ / DQ_IMPERSONATION
    status = Column(String(30), default="PENDING")
    dq_reason = Column(String(200), default="")

    # Computed results
    heat_rank = Column(Integer, nullable=True)
    overall_rank = Column(Integer, nullable=True)
    is_tied = Column(Boolean, default=False)
    points = Column(Float, default=0.0)
    penalty_points = Column(Float, default=0.0)  # e.g. -2.0 for DNS_UNEXCUSED
    record_flag = Column(String(40), default="")
    record_bonus = Column(Float, default=0.0)
    athlete_grade = Column(String(40), default="")
    grade_bonus = Column(Float, default=0.0)
    remark = Column(String(200), default="")

    meet = relationship("Meet", back_populates="lanes")
    heat = relationship("Heat", back_populates="lanes")
    event = relationship("Event")
    entry = relationship("Entry")


# ============================================================================
# Phase 2 Suomei Full-Parity Tables (schema created from Day 1, zero migration)
# ============================================================================

class MeetRecord(Base):
    """Historical meet records (Suomei highrecord.DBF)."""
    __tablename__ = "meet_records"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="CASCADE"), nullable=True, index=True)
    level_name = Column(String(60), default="校纪录")  # 校纪录/省纪录/国家纪录
    group_name = Column(String(80), default="")
    gender = Column(String(10), nullable=False)
    event_name = Column(String(100), nullable=False)
    pool_length = Column(Integer, default=50)
    holder_name = Column(String(100), default="")
    holder_unit = Column(String(120), default="")
    record_time_ms = Column(Integer, nullable=False)
    record_time_str = Column(String(30), nullable=False)
    set_date = Column(String(40), default="")
    venue = Column(String(120), default="")


class AthleteGradeStandard(Base):
    """National athlete technical grade standards (Suomei ydysportslevel.dbf)."""
    __tablename__ = "athlete_grade_standards"

    id = Column(Integer, primary_key=True, index=True)
    pool_length = Column(Integer, default=50)
    timing_type = Column(String(20), default="hand")
    gender = Column(String(10), nullable=False)
    event_name = Column(String(100), nullable=False)
    master_ms = Column(Integer, nullable=True)     # 运动健将
    level1_ms = Column(Integer, nullable=True)     # 一级运动员
    level2_ms = Column(Integer, nullable=True)     # 二级运动员
    level3_ms = Column(Integer, nullable=True)     # 三级运动员
    youth_ms = Column(Integer, nullable=True)      # 少年级


class AllAroundEvent(Base):
    """Multi-event all-around definitions (Suomei quannengid.dbf)."""
    __tablename__ = "all_around_events"

    id = Column(Integer, primary_key=True, index=True)
    meet_id = Column(Integer, ForeignKey("meets.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    gender = Column(String(10), nullable=False)
    group_id = Column(Integer, ForeignKey("competition_groups.id", ondelete="SET NULL"), nullable=True)
    component_event_ids_json = Column(Text, default="[]")
    scoring_mode = Column(String(30), default="lookup_table")


class AllAroundScoreTable(Base):
    """All-around lookup points table (Suomei qncjl*.dbf)."""
    __tablename__ = "all_around_score_tables"

    id = Column(Integer, primary_key=True, index=True)
    gender = Column(String(10), nullable=False)
    event_name = Column(String(100), nullable=False)
    time_ms = Column(Integer, nullable=False)
    points = Column(Float, nullable=False)
