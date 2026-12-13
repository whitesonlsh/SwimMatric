export interface CertFieldLayout {
  x: number;
  y: number;
  size: number;
  bold: boolean;
}

export interface CertificateLayout {
  page_width_mm: number;
  page_height_mm: number;
  orientation: 'landscape' | 'portrait';
  org_title: string;
  cert_date: string;
  fields: Record<string, CertFieldLayout>;
}

export interface SessionConfig {
  no: number;
  date: string;
  period: string;      // 上午 / 下午 / 晚上
  start_time: string;  // e.g. 08:30
  label: string;       // auto-formatted e.g. 第1场（2026.12.13 上午 08:30）
}

export interface MeetConfig {
  points_table: number[];
  admission_count: number;
  decrement_admission: boolean;
  decrement_delta: number;
  relay_multiplier: number;
  all_around_multiplier: number;
  record_break_bonus: number;
  record_tie_bonus: number;
  grade_bonus_enabled: boolean;
  unexcused_dns_penalty: number;
  max_individual_events_per_athlete: number;
  max_athletes_per_unit_event: number;
  max_relays_per_unit_event: number;
  min_entries_to_hold: number;
  exhibition_lane_mode: string;
  heat_duration_minutes: number;
  use_short_unit_name_in_heats: boolean;
  strip_school_prefix: string;
  timing_entry_mode?: 'single' | 'multi_watch' | 'three_watch';
  watch_count?: number;
  enable_rt?: boolean;
  enable_splits?: boolean;
  split_interval_400plus?: number;
  show_behind?: boolean;
  sessions: SessionConfig[];
  certificate_layout: CertificateLayout;
}

export interface Meet {
  id: number;
  name: string;
  subtitle: string;
  organizer: string;
  undertaker: string;
  co_organizer: string;
  start_date: string;
  end_date: string;
  date_display: string;
  session_label: string;
  venue: string;
  pool_length: number;
  lane_count: number;
  timing_type: string;
  regulations_text: string;
  cover_image_url: string;
  cover_logo_url: string;
  config: MeetConfig;
  stats: {
    units: number;
    athletes: number;
    events: number;
    entries: number;
    heats: number;
    completed_events: number;
  };
  created_at: string;
}

export interface CompetitionGroup {
  id: number;
  name: string;
  is_exhibition: boolean;
  sort_order: number;
  age_min?: number | null;
  age_max?: number | null;
}

export interface Official {
  id: number;
  category: string;
  role: string;
  name: string;
  gender: string;
  level: string;
  organization: string;
  phone: string;
  remark: string;
  sort_order: number;
}

export interface EventItem {
  id: number;
  event_no: number;
  name: string;
  gender: string;
  full_name: string;
  stroke: string;
  distance: number;
  is_relay: boolean;
  relay_size: number;
  group_id: number | null;
  round_type: string;
  advancement_count: number;
  session_date: string;
  session_label: string;
  scheduled_time: string;
  estimated_minutes_per_heat: number;
  combined_with_event_id: number | null;
  status: string;
  heats_locked: boolean;
  points_multiplier: number | null;
  sort_order: number;
  official_count: number;
  exhibition_count: number;
  total_count: number;
  heat_count: number;
}

export interface UnitItem {
  id: number;
  name: string;
  short_name: string;
  leader: string;
  coach: string;
  staff: string;
  doctor: string;
  contact: string;
  base_score: number;
  disqualified_team: boolean;
  disqualified_reason: string;
  sort_order: number;
  men_count: number;
  women_count: number;
  exhibition_count: number;
  total_count: number;
}

export interface AthleteItem {
  id: number;
  unit_id: number;
  unit_name: string;
  group_id: number | null;
  group_name: string;
  student_id: string;
  bib_number: string;
  name: string;
  english_name: string;
  gender: string;
  birth_date: string;
  height: string;
  weight: string;
  bone_age: string;
  is_exhibition: boolean;
  remark: string;
  entries: Array<{
    entry_id: number;
    event_id: number;
    event_no: number;
    event_name: string;
    is_relay: boolean;
    seed_time_str?: string;
  }>;
  event_ids: number[];
}

export interface EntryItem {
  id: number;
  event_id: number;
  event_no?: number;
  event_gender?: string;
  event_relay_size?: number;
  event_name: string;
  unit_id: number;
  unit_name: string;
  unit_short_name?: string;
  athlete_id: number | null;
  athlete_name: string;
  is_relay_team: boolean;
  relay_team_label: string;
  relay_members: Array<{ athlete_id: number; name: string; student_id?: string; gender?: string; leg?: number }>;
  seed_time_str: string;
  seed_time_ms: number | null;
  is_exhibition: boolean;
  remark: string;
}

export interface SplitRecord {
  distance: number;
  cum_ms: number;
  cum_str: string;
  lap_ms: number | null;
  lap_str: string;
}

export interface LaneItem {
  lane_id: number;
  lane_no: number;
  entry_id: number;
  event_id: number;
  event_short?: string;
  event_label?: string;
  athlete_id: number | null;
  student_id: string;
  bib_number?: string;
  name: string;
  is_relay_team: boolean;
  relay_members: Array<{ athlete_id?: number; name: string; student_id?: string }>;
  unit_id?: number;
  unit_name: string;
  unit_short_name: string;
  is_exhibition: boolean;
  seed_time_str?: string;
  watch1_str?: string;
  watch2_str?: string;
  watch3_str?: string;
  watches_str?: string[];
  reaction_time_ms?: number | null;
  reaction_time_str?: string;
  splits?: SplitRecord[];
  behind_ms?: number | null;
  behind_str?: string;
  result_time_ms?: number | null;
  result_time_str: string;
  status: string;
  dq_reason?: string;
  heat_rank?: number | null;
  overall_rank: number | null;
  is_tied?: boolean;
  points: number;
  penalty_points?: number;
  remark: string;
}

export interface HeatItem {
  id: number;
  heat_no: number;
  round_type?: string;
  is_combined: boolean;
  combined_label: string;
  scheduled_time?: string;
  status: string;
  lanes: LaneItem[];
}

export interface HeatsEventGroup {
  id: number;
  event_no: number;
  name: string;
  gender: string;
  full_name: string;
  round_type: string;
  is_relay: boolean;
  status: string;
  heats_locked: boolean;
  combined_with_event_id: number | null;
  scheduled_time: string;
  official_count: number;
  exhibition_count: number;
  heats: HeatItem[];
}

export interface TeamStanding {
  unit_id: number;
  unit_name: string;
  short_name: string;
  men_points: number;
  women_points: number;
  mixed_points: number;
  base_score: number;
  penalty_points: number;
  penalties_detail: Array<{ event_name: string; athlete_name: string; points: number; reason: string }>;
  raw_total: number;
  total_points: number;
  disqualified_team: boolean;
  disqualified_reason: string;
  place_counts: number[];
  rank: number | null;
}

export interface MedalRow {
  unit_id: number;
  unit_name: string;
  short_name: string;
  gold: number;
  silver: number;
  bronze: number;
  men_gold: number;
  men_silver: number;
  men_bronze: number;
  women_gold: number;
  women_silver: number;
  women_bronze: number;
  total: number;
  rank: number;
}
