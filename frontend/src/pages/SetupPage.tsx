import React, { useEffect, useState } from 'react';
import { ArrowDown, ArrowUp, Ban, Check, ImagePlus, Plus, Save, Trash2 } from 'lucide-react';
import { api } from '../api';
import { HelpTip } from '../components/HelpTip';
import { CompetitionGroup, EventItem, Meet, MeetConfig, Official, SessionConfig } from '../types';
import { clearDraft, loadDraft, saveDraft } from '../utils/drafts';

interface Props {
  meet: Meet;
  onMeetUpdated: () => Promise<void>;
  onToast: (msg: string, type?: 'ok' | 'err') => void;
}

function inferEventMetaFromName(rawName: string): { stroke: string; distance: number; is_relay: boolean } {
  const s = rawName.trim();
  const is_relay = s.includes('接力') || /[×*xX]/.test(s);
  let stroke = '其他';
  for (const st of ['自由泳', '仰泳', '蛙泳', '蝶泳', '混合泳']) {
    if (s.includes(st)) {
      stroke = st;
      break;
    }
  }
  let distance = 50;
  if (is_relay) {
    const m = s.match(/(\d+)\s*[×*xX]\s*(\d+)/);
    distance = m ? Number(m[1]) * Number(m[2]) : 200;
  } else {
    const m = s.match(/(\d+)/);
    distance = m ? Number(m[1]) : 50;
  }
  return { stroke, distance, is_relay };
}

function buildSessionLabel(no: number, date: string, period: string, startTime: string): string {
  const parts: string[] = [];
  if (date.trim()) parts.push(date.trim().replace(/-/g, '.'));
  if (period.trim()) parts.push(period.trim());
  if (startTime.trim()) parts.push(startTime.trim());
  return parts.length > 0 ? `第${no}场（${parts.join(' ')}）` : `第${no}场`;
}

export const SetupPage: React.FC<Props> = ({ meet, onMeetUpdated, onToast }) => {
  const [subTab, setSubTab] = useState<'basic' | 'rules' | 'events' | 'officials'>('basic');

  const baseFromMeet = {
    name: meet.name,
    subtitle: meet.subtitle,
    organizer: meet.organizer,
    undertaker: meet.undertaker,
    co_organizer: meet.co_organizer,
    start_date: meet.start_date,
    date_display: meet.date_display,
    venue: meet.venue,
    pool_length: meet.pool_length,
    lane_count: meet.lane_count,
    timing_type: meet.timing_type,
    regulations_text: meet.regulations_text,
  };

  const draftBasicKey = `setup_basic_${meet.id}`;
  const draftRulesKey = `setup_rules_${meet.id}`;

  const [form, setForm] = useState(() => loadDraft<typeof baseFromMeet>(draftBasicKey) || baseFromMeet);
  const [basicDirty, setBasicDirty] = useState(() => loadDraft(draftBasicKey) !== null);

  const [cfg, setCfg] = useState<MeetConfig>(() => loadDraft<{ cfg: MeetConfig; pointsText: string }>(draftRulesKey)?.cfg || meet.config);
  const [pointsText, setPointsText] = useState(
    () => loadDraft<{ cfg: MeetConfig; pointsText: string }>(draftRulesKey)?.pointsText || meet.config.points_table.join(',')
  );
  const [rulesDirty, setRulesDirty] = useState(() => loadDraft(draftRulesKey) !== null);

  const [sessions, setSessions] = useState<SessionConfig[]>(
    meet.config.sessions?.length
      ? meet.config.sessions
      : [{ no: 1, date: meet.start_date || '', period: '上午', start_time: '08:30', label: buildSessionLabel(1, meet.start_date || '', '上午', '08:30') }]
  );

  const [groups, setGroups] = useState<CompetitionGroup[]>([]);
  const [events, setEvents] = useState<EventItem[]>([]);
  const [officials, setOfficials] = useState<Official[]>([]);

  const [newGroupName, setNewGroupName] = useState('');
  const [newGroupExh, setNewGroupExh] = useState(false);

  const [newEv, setNewEv] = useState({
    gender: '男',
    name: '50米自由泳',
    stroke: '自由泳',
    distance: 50,
    is_relay: false,
    round_type: '决赛',
    session_label: '',
  });

  const [newOff, setNewOff] = useState({
    category: '裁判员',
    role: '总裁判长',
    name: '',
    level: '',
    organization: '',
    remark: '',
  });

  useEffect(() => {
    const dBasic = loadDraft<typeof baseFromMeet>(`setup_basic_${meet.id}`);
    setForm(dBasic || baseFromMeet);
    setBasicDirty(dBasic !== null);

    const dRules = loadDraft<{ cfg: MeetConfig; pointsText: string }>(`setup_rules_${meet.id}`);
    setCfg(dRules?.cfg || meet.config);
    setPointsText(dRules?.pointsText || meet.config.points_table.join(','));
    setRulesDirty(dRules !== null);

    const initSessions = meet.config.sessions?.length
      ? meet.config.sessions
      : [{ no: 1, date: meet.start_date || '', period: '上午', start_time: '08:30', label: buildSessionLabel(1, meet.start_date || '', '上午', '08:30') }];
    setSessions(initSessions);
    setNewEv((prev) => ({ ...prev, session_label: initSessions[0]?.label || '' }));

    loadLists();
  }, [meet.id]);

  const updateBasicForm = (patch: Partial<typeof baseFromMeet>) => {
    setForm((prev) => {
      const next = { ...prev, ...patch };
      saveDraft(draftBasicKey, next);
      setBasicDirty(true);
      return next;
    });
  };

  const updateRulesCfg = (nextCfg: MeetConfig, nextPts?: string) => {
    const pt = nextPts !== undefined ? nextPts : pointsText;
    setCfg(nextCfg);
    if (nextPts !== undefined) setPointsText(nextPts);
    saveDraft(draftRulesKey, { cfg: nextCfg, pointsText: pt });
    setRulesDirty(true);
  };

  const loadLists = async () => {
    const [g, e, o] = await Promise.all([
      api.listGroups(meet.id),
      api.listEvents(meet.id),
      api.listOfficials(meet.id),
    ]);
    setGroups(g);
    setEvents(e);
    setOfficials(o);
  };

  const saveBasic = async () => {
    try {
      await api.updateMeet(meet.id, form);
      clearDraft(draftBasicKey);
      setBasicDirty(false);
      await onMeetUpdated();
      onToast('赛事基本信息与规程已保存');
    } catch (e: any) {
      onToast(e.message, 'err');
    }
  };

  const saveRules = async () => {
    try {
      const pts = pointsText
        .split(/[,，\s]+/)
        .map((x) => Number(x.trim()))
        .filter((x) => !Number.isNaN(x) && x >= 0);
      if (pts.length === 0) {
        onToast('名次分值表格式有误', 'err');
        return;
      }
      await api.updateMeet(meet.id, { config: { ...cfg, points_table: pts, sessions } });
      clearDraft(draftRulesKey);
      setRulesDirty(false);
      await onMeetUpdated();
      onToast('计分与竞赛规则已保存并实时生效');
    } catch (e: any) {
      onToast(e.message, 'err');
    }
  };

  const persistSessions = async (nextSessions: SessionConfig[], renameMap?: Record<string, string>) => {
    setSessions(nextSessions);
    try {
      await api.updateMeet(meet.id, {
        session_label: nextSessions[0]?.label || '',
        config: { sessions: nextSessions },
      });
      if (renameMap && Object.keys(renameMap).length > 0) {
        let updatedAny = false;
        for (const ev of events) {
          const mapped = renameMap[ev.session_label];
          if (mapped && mapped !== ev.session_label) {
            await api.updateEvent(meet.id, ev.id, { session_label: mapped });
            updatedAny = true;
          }
        }
        if (updatedAny) {
          await loadLists();
        }
      }
      await onMeetUpdated();
    } catch (e: any) {
      onToast(e.message, 'err');
    }
  };

  const addSession = async () => {
    const nextNo = sessions.length + 1;
    const prev = sessions[sessions.length - 1];
    const nextPeriod = prev?.period === '上午' ? '下午' : prev?.period === '下午' ? '晚上' : '上午';
    const nextTime = nextPeriod === '上午' ? '08:30' : nextPeriod === '下午' ? '14:30' : '19:00';
    const nextDate = prev?.date || meet.start_date || '';
    const nextSess: SessionConfig = {
      no: nextNo,
      date: nextDate,
      period: nextPeriod,
      start_time: nextTime,
      label: buildSessionLabel(nextNo, nextDate, nextPeriod, nextTime),
    };
    await persistSessions([...sessions, nextSess]);
    onToast(`已自动生成 ${nextSess.label}`);
  };

  const updateSessionItem = async (idx: number, patch: Partial<SessionConfig>) => {
    const oldLabel = sessions[idx].label;
    const updated = sessions.map((s, i) => {
      if (i !== idx) return s;
      const merged = { ...s, ...patch };
      merged.label = buildSessionLabel(merged.no, merged.date, merged.period, merged.start_time);
      return merged;
    });
    const newLabel = updated[idx].label;
    await persistSessions(updated, oldLabel !== newLabel ? { [oldLabel]: newLabel } : undefined);
  };

  const removeSession = async (idx: number) => {
    if (sessions.length <= 1) return;
    const removedLabel = sessions[idx].label;
    const keptOriginals = sessions.filter((_, i) => i !== idx);
    const remaining = keptOriginals.map((s, i) => ({
      ...s,
      no: i + 1,
      label: buildSessionLabel(i + 1, s.date, s.period, s.start_time),
    }));
    const renameMap: Record<string, string> = {
      [removedLabel]: remaining[0].label,
    };
    keptOriginals.forEach((orig, i) => {
      if (orig.label !== remaining[i].label) {
        renameMap[orig.label] = remaining[i].label;
      }
    });
    await persistSessions(remaining, renameMap);
    onToast('场次已删除');
  };

  const uploadCover = async (kind: 'logo' | 'artwork', file: File) => {
    try {
      await api.uploadCover(meet.id, kind, file);
      await onMeetUpdated();
      onToast(kind === 'logo' ? '顶部 Logo 已上传' : '封面主图已上传');
    } catch (e: any) {
      onToast(e.message, 'err');
    }
  };

  const addGroup = async () => {
    if (!newGroupName.trim()) return;
    await api.createGroup(meet.id, { name: newGroupName.trim(), is_exhibition: newGroupExh });
    setNewGroupName('');
    setNewGroupExh(false);
    await loadLists();
    onToast('组别已添加');
  };

  const addEvent = async () => {
    if (!newEv.name.trim()) return;
    await api.createEvent(meet.id, {
      ...newEv,
      event_no: events.length + 1,
      sort_order: events.length + 1,
      session_date: meet.start_date,
      session_label: newEv.session_label || sessions[0]?.label || '',
    });
    await loadLists();
    await onMeetUpdated();
    onToast('项目已添加到赛程');
  };

  const moveEvent = async (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= events.length) return;
    const arr = [...events];
    [arr[idx], arr[target]] = [arr[target], arr[idx]];
    await api.reorderEvents(
      meet.id,
      arr.map((e) => e.id)
    );
    await loadLists();
    onToast('赛程顺序已更新');
  };

  const toggleEventStatus = async (ev: EventItem) => {
    const next = ev.status === 'cancelled' ? 'active' : 'cancelled';
    await api.updateEvent(meet.id, ev.id, { status: next });
    await loadLists();
    await onMeetUpdated();
    onToast(next === 'cancelled' ? `已取消「${ev.full_name}」` : `已恢复「${ev.full_name}」`);
  };

  const addOfficial = async () => {
    if (!newOff.name.trim()) return;
    await api.createOfficial(meet.id, newOff);
    setNewOff({ ...newOff, name: '', remark: '' });
    await loadLists();
    onToast('人员已添加');
  };

  return (
    <div className="space-y-4">
      {/* Sub-tabs */}
      <div className="flex flex-wrap gap-2 bg-white p-1.5 rounded-xl border border-slate-200 w-fit">
        {[
          ['basic', '基本信息与封面/规程', basicDirty],
          ['rules', '计分与赛制规则', rulesDirty],
          ['events', `场次、组别与赛程 (${events.length})`, false],
          ['officials', `组委会与裁判名单 (${officials.length})`, false],
        ].map(([k, lbl, dirty]) => (
          <button
            key={String(k)}
            onClick={() => setSubTab(k as any)}
            className={`px-4 py-2 rounded-lg text-sm font-medium transition cursor-pointer inline-flex items-center gap-1.5 ${
              subTab === k ? 'bg-sky-600 text-white shadow-xs' : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            <span>{String(lbl)}</span>
            {dirty && <span className="w-2 h-2 rounded-full bg-amber-400" title="有未保存草稿" />}
          </button>
        ))}
      </div>

      {/* 1. Basic & Cover & Regulations */}
      {subTab === 'basic' && (
        <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
          <div className="xl:col-span-2 bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-800">赛事基本信息</h3>
              {basicDirty && (
                <span className="text-xs px-2.5 py-1 rounded-full bg-amber-50 text-amber-800 border border-amber-200 font-medium">
                  有未保存修改
                </span>
              )}
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="md:col-span-2">
                <label className="block text-xs font-semibold text-slate-600 mb-1">赛事名称</label>
                <input
                  value={form.name}
                  onChange={(e) => updateBasicForm({ name: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">主办单位</label>
                <input
                  value={form.organizer}
                  onChange={(e) => updateBasicForm({ organizer: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">承办单位</label>
                <input
                  value={form.undertaker}
                  onChange={(e) => updateBasicForm({ undertaker: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">协办单位</label>
                <input
                  value={form.co_organizer}
                  onChange={(e) => updateBasicForm({ co_organizer: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">比赛地点</label>
                <input
                  value={form.venue}
                  onChange={(e) => updateBasicForm({ venue: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  竞赛日期显示
                  <HelpTip text="用于《秩序册》和《成绩册》封面展示，例如：2026年12月13日（星期日）。具体每场比赛的场次与时间请在「场次、组别与赛程」中设置。" />
                </label>
                <input
                  value={form.date_display}
                  onChange={(e) => updateBasicForm({ date_display: e.target.value })}
                  placeholder="2026年12月13日（星期日）"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">
                    泳池规格
                    <HelpTip text="默认 50 米标准池在成绩公告单中不额外标注；选择 25 米短池时，打印和导出文件会自动标明「25米短池」。" />
                  </label>
                  <select
                    value={form.pool_length}
                    onChange={(e) => updateBasicForm({ pool_length: Number(e.target.value) })}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  >
                    <option value={50}>50 米标准池</option>
                    <option value={25}>25 米短池</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-600 mb-1">
                    比赛泳道数
                    <HelpTip text="支持 3 至 10 条泳道，自动按泳联中心向外规则排道（如 8 道为 4-5-3-6-2-7-1-8）。" />
                  </label>
                  <input
                    type="number"
                    min={3}
                    max={10}
                    value={form.lane_count}
                    onChange={(e) => updateBasicForm({ lane_count: Number(e.target.value) })}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">
                竞赛规程正文
              </label>
              <textarea
                rows={10}
                value={form.regulations_text}
                onChange={(e) => updateBasicForm({ regulations_text: e.target.value })}
                placeholder="粘贴本次比赛的竞赛规程全文..."
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
              />
            </div>

            <button
              onClick={saveBasic}
              className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 hover:bg-sky-700 text-white text-sm font-semibold px-5 py-2.5 cursor-pointer"
            >
              <Save className="w-4 h-4" />
              保存基本信息与规程
            </button>
          </div>

          <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4 h-fit">
            <h3 className="font-bold text-slate-800">
              《秩序册》专属封面素材
              <HelpTip text="可选上传学校横幅 Logo 与封面主视觉图（支持 PNG/JPG）。留空时系统会自动排版简洁大方的纯文字封面。" />
            </h3>
            <div className="space-y-2">
              <div className="text-xs font-semibold text-slate-600">1. 顶部 Logo / 横幅</div>
              {meet.cover_logo_url && (
                <img src={meet.cover_logo_url} alt="Logo" className="w-full max-h-24 object-contain border rounded-lg p-1 bg-slate-50" />
              )}
              <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 text-xs font-medium hover:bg-slate-50 cursor-pointer">
                <ImagePlus className="w-4 h-4 text-sky-600" />
                上传顶部 Logo
                <input
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => e.target.files?.[0] && uploadCover('logo', e.target.files[0])}
                />
              </label>
            </div>
            <div className="space-y-2 pt-2 border-t border-slate-100">
              <div className="text-xs font-semibold text-slate-600">2. 封面中间主图（如“秩序册”竖幅）</div>
              {meet.cover_image_url && (
                <img src={meet.cover_image_url} alt="Artwork" className="w-full max-h-56 object-contain border rounded-lg p-1 bg-slate-50" />
              )}
              <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 text-xs font-medium hover:bg-slate-50 cursor-pointer">
                <ImagePlus className="w-4 h-4 text-sky-600" />
                上传封面主图
                <input
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => e.target.files?.[0] && uploadCover('artwork', e.target.files[0])}
                />
              </label>
            </div>
          </div>
        </div>
      )}

      {/* 2. Rules & Scoring */}
      {subTab === 'rules' && (
        <div className="bg-white rounded-2xl border border-slate-200 p-6 max-w-3xl space-y-5">
          <div className="flex items-center justify-between">
            <h3 className="font-bold text-slate-800">录取名次、计分与审核规则</h3>
            {rulesDirty && (
              <span className="text-xs px-2.5 py-1 rounded-full bg-amber-50 text-amber-800 border border-amber-200 font-medium">
                有未保存修改
              </span>
            )}
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="md:col-span-2">
              <label className="block text-xs font-semibold text-slate-600 mb-1">
                名次分值表（逗号分隔，支持 1–20 名）
                <HelpTip text="按第1名、第2名…顺序填写分值。例如前8名 9,7,6,5,4,3,2,1；如出现成绩并列，系统自动将并列占用的几个名次分值相加平均计算。" />
              </label>
              <input
                value={pointsText}
                onChange={(e) => updateRulesCfg(cfg, e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">
                录取名次数
                <HelpTip text="每个项目最多计分及颁发奖状的名次数（如前 8 名或前 6 名）。" />
              </label>
              <input
                type="number"
                min={1}
                max={20}
                value={cfg.admission_count}
                onChange={(e) => updateRulesCfg({ ...cfg, admission_count: Number(e.target.value) })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">
                接力项目得分倍数
                <HelpTip text="接力项目通常按双倍计分（填 2），若按单倍计分则填 1。" />
              </label>
              <input
                type="number"
                step="0.5"
                value={cfg.relay_multiplier}
                onChange={(e) => updateRulesCfg({ ...cfg, relay_multiplier: Number(e.target.value) })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">
                每人限报个人项数
                <HelpTip text="导入或审核报名表时，超出此限制的运动员会触发红字超报预警（接力项目不计入此上限）。" />
              </label>
              <input
                type="number"
                min={1}
                max={10}
                value={cfg.max_individual_events_per_athlete}
                onChange={(e) => updateRulesCfg({ ...cfg, max_individual_events_per_athlete: Number(e.target.value) })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">
                单单位单项限报人数
                <HelpTip text="单个学院/代表队在同一个个人项目上的报名人数上限，超报会触发审核预警。" />
              </label>
              <input
                type="number"
                min={1}
                max={20}
                value={cfg.max_athletes_per_unit_event}
                onChange={(e) => updateRulesCfg({ ...cfg, max_athletes_per_unit_event: Number(e.target.value) })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">
                最少开赛人数/队数
                <HelpTip text="正式组报名人数（或接力队数）少于该数值时，审核页会提醒是否取消该项目或通知改项。" />
              </label>
              <input
                type="number"
                min={1}
                max={10}
                value={cfg.min_entries_to_hold}
                onChange={(e) => updateRulesCfg({ ...cfg, min_entries_to_hold: Number(e.target.value) })}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">
                导入时自动去除单位前缀
                <HelpTip text="例如填「XX大学」，导入时会自动将「XX大学医学院」规范为「医学院」，留空则保留原样。" />
              </label>
              <input
                value={cfg.strip_school_prefix}
                onChange={(e) => updateRulesCfg({ ...cfg, strip_school_prefix: e.target.value })}
                placeholder="如：XX大学（留空则不去除）"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div className="space-y-2.5 pt-2 border-t border-slate-100">
            <label className="inline-flex items-center gap-2 text-sm text-slate-700 bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 cursor-pointer mr-3">
              <input
                type="checkbox"
                checked={cfg.decrement_admission}
                onChange={(e) => updateRulesCfg({ ...cfg, decrement_admission: e.target.checked })}
                className="rounded"
              />
              <span>报名人数不足录取名次时执行「减一录取」</span>
              <HelpTip text="开启后，若某项仅 6 人参赛且录取前 8 名，则只录取前 5 名计分；关闭则按实际完赛人数依次发分。" />
            </label>
            <label className="inline-flex items-center gap-2 text-sm text-slate-700 bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 cursor-pointer">
              <input
                type="checkbox"
                checked={cfg.use_short_unit_name_in_heats}
                onChange={(e) => updateRulesCfg({ ...cfg, use_short_unit_name_in_heats: e.target.checked })}
                className="rounded"
              />
              <span>《项目分组表》泳道窄格中使用单位简称</span>
              <HelpTip text="开启后，8 泳道并排的分组表里展示单位短名（如「材料学院」），关闭则统一展示规范全称（如「材料科学与工程学院」）。" />
            </label>
          </div>

          <button
            onClick={saveRules}
            className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 hover:bg-sky-700 text-white text-sm font-semibold px-5 py-2.5 cursor-pointer"
          >
            <Save className="w-4 h-4" />
            保存规则并重算成绩
          </button>
        </div>
      )}

      {/* 3. Sessions, Groups & Events Schedule */}
      {subTab === 'events' && (
        <div className="space-y-5">
          {/* Sessions Manager */}
          <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-800">
                比赛场次设置
                <HelpTip text="小比赛保持 1 场即可；多场次比赛点击「+ 添加场次」，只需选日期、时段和开赛时间，系统会自动生成「第1场」「第2场」规范标题并自动用于日程表和导出的文件名。" />
              </h3>
              <button
                onClick={addSession}
                className="inline-flex items-center gap-1 rounded-lg bg-sky-600 text-white text-xs font-semibold px-3 py-1.5 hover:bg-sky-700 cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" /> 添加场次
              </button>
            </div>
            <div className="space-y-2">
              {sessions.map((s, idx) => (
                <div key={s.no} className="flex flex-wrap items-center gap-2 bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 text-xs">
                  <span className="font-bold text-sky-800 w-12">第{s.no}场</span>
                  <input
                    type="date"
                    value={s.date}
                    onChange={(e) => updateSessionItem(idx, { date: e.target.value })}
                    className="rounded border border-slate-300 bg-white px-2 py-1"
                  />
                  <select
                    value={s.period}
                    onChange={(e) => updateSessionItem(idx, { period: e.target.value })}
                    className="rounded border border-slate-300 bg-white px-2 py-1"
                  >
                    <option value="上午">上午</option>
                    <option value="下午">下午</option>
                    <option value="晚上">晚上</option>
                  </select>
                  <input
                    type="time"
                    value={s.start_time}
                    onChange={(e) => updateSessionItem(idx, { start_time: e.target.value })}
                    className="rounded border border-slate-300 bg-white px-2 py-1"
                  />
                  <span className="text-slate-500 ml-1">标题：<b className="text-slate-800">{s.label}</b></span>
                  {sessions.length > 1 && (
                    <button
                      onClick={() => removeSession(idx)}
                      className="ml-auto text-slate-400 hover:text-rose-600 cursor-pointer"
                      title="删除此场次"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* Groups */}
          <div className="bg-white rounded-2xl border border-slate-200 p-5">
            <h3 className="font-bold text-slate-800 mb-3">
              参赛组别管理
              <HelpTip text="可区分不同参赛组别。勾选「测试/不计分」的组别（如专业测试组）在排道时自动安排在最后一组紧邻高编号边道（如 7、8 道），成绩正常展示但标为测试，不占正式名次与团体总分。" />
            </h3>
            <div className="flex flex-wrap gap-2 mb-3">
              {groups.map((g) => (
                <div
                  key={g.id}
                  className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-sm ${
                    g.is_exhibition
                      ? 'bg-amber-50 border-amber-200 text-amber-900'
                      : 'bg-sky-50 border-sky-200 text-sky-900'
                  }`}
                >
                  <span className="font-semibold">{g.name}</span>
                  <button
                    type="button"
                    onClick={async () => {
                      await api.updateGroup(meet.id, g.id, { is_exhibition: !g.is_exhibition });
                      await loadLists();
                      await onMeetUpdated();
                      onToast(`已将「${g.name}」设为${!g.is_exhibition ? '测试/不计分组别' : '正式计分组别'}`);
                    }}
                    className="text-xs underline opacity-85 hover:opacity-100 cursor-pointer"
                    title="点击切换正式计分 / 测试不计分"
                  >
                    {g.is_exhibition ? '测试/不计分' : '正式计分'}
                  </button>
                  <button
                    onClick={async () => {
                      await api.deleteGroup(meet.id, g.id);
                      await loadLists();
                    }}
                    className="text-slate-400 hover:text-rose-600 cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <input
                value={newGroupName}
                onChange={(e) => setNewGroupName(e.target.value)}
                placeholder="新组别名称（如 教工组 / 测试组）"
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm w-60"
              />
              <label className="inline-flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={newGroupExh}
                  onChange={(e) => setNewGroupExh(e.target.checked)}
                />
                设为测试/不计分组别
              </label>
              <button
                onClick={addGroup}
                className="inline-flex items-center gap-1 rounded-lg bg-sky-600 text-white text-xs font-semibold px-3 py-1.5 hover:bg-sky-700 cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" /> 添加组别
              </button>
            </div>
          </div>

          {/* Events Schedule */}
          <div className="bg-white rounded-2xl border border-slate-200 p-5">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <h3 className="font-bold text-slate-800">竞赛项目与赛程顺序</h3>
              <div className="flex flex-wrap items-center gap-2">
                {sessions.length > 1 && (
                  <select
                    value={newEv.session_label}
                    onChange={(e) => setNewEv({ ...newEv, session_label: e.target.value })}
                    className="rounded-lg border border-slate-300 px-2 py-1.5 text-xs"
                  >
                    {sessions.map((s) => (
                      <option key={s.no} value={s.label}>第{s.no}场</option>
                    ))}
                  </select>
                )}
                <select
                  value={newEv.gender}
                  onChange={(e) => setNewEv({ ...newEv, gender: e.target.value })}
                  className="rounded-lg border border-slate-300 px-2 py-1.5 text-xs"
                >
                  <option value="男">男子</option>
                  <option value="女">女子</option>
                  <option value="混合">男女混合</option>
                </select>
                <input
                  value={newEv.name}
                  onChange={(e) => {
                    const meta = inferEventMetaFromName(e.target.value);
                    setNewEv({
                      ...newEv,
                      name: e.target.value,
                      stroke: meta.stroke,
                      distance: meta.distance,
                      is_relay: meta.is_relay,
                    });
                  }}
                  placeholder="项目名 如 200米混合泳"
                  className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs w-40"
                />
                <label className="inline-flex items-center gap-1 text-xs">
                  <input
                    type="checkbox"
                    checked={newEv.is_relay}
                    onChange={(e) => setNewEv({ ...newEv, is_relay: e.target.checked })}
                  />
                  接力
                </label>
                <button
                  onClick={addEvent}
                  className="inline-flex items-center gap-1 rounded-lg bg-sky-600 text-white text-xs font-semibold px-3 py-1.5 hover:bg-sky-700 cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" /> 新增项目
                </button>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-slate-600 text-xs">
                    <th className="py-2 px-2 text-center w-14">序号</th>
                    <th className="py-2 px-2 text-left">所属场次</th>
                    <th className="py-2 px-2 text-left">项目名称</th>
                    <th className="py-2 px-2 text-center">赛次</th>
                    <th className="py-2 px-2 text-center">正式组</th>
                    <th className="py-2 px-2 text-center">测试组</th>
                    <th className="py-2 px-2 text-center">组数</th>
                    <th className="py-2 px-2 text-center">状态</th>
                    <th className="py-2 px-2 text-right">操作</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {events.map((ev, idx) => (
                    <tr
                      key={ev.id}
                      className={ev.status === 'cancelled' ? 'bg-slate-50 text-slate-400 line-through' : 'hover:bg-slate-50/70'}
                    >
                      <td className="py-2 px-2 text-center font-mono text-xs">{ev.event_no}</td>
                      <td className="py-2 px-2 text-xs">
                        <select
                          value={ev.session_label || sessions[0]?.label || ''}
                          onChange={async (e) => {
                            await api.updateEvent(meet.id, ev.id, { session_label: e.target.value });
                            await loadLists();
                          }}
                          className="rounded border border-slate-200 bg-white px-2 py-1 text-xs max-w-[160px]"
                        >
                          {sessions.map((s) => (
                            <option key={s.no} value={s.label}>第{s.no}场（{s.period}）</option>
                          ))}
                        </select>
                      </td>
                      <td className="py-2 px-2 font-medium">
                        {ev.full_name}
                        {ev.is_relay && (
                          <span className="ml-1.5 text-[11px] px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700 no-underline inline-block">
                            接力
                          </span>
                        )}
                      </td>
                      <td className="py-2 px-2 text-center text-xs">{ev.round_type}</td>
                      <td className="py-2 px-2 text-center text-xs font-semibold">
                        <span
                          className={
                            ev.official_count < cfg.min_entries_to_hold && ev.status !== 'cancelled'
                              ? 'text-rose-600'
                              : ''
                          }
                        >
                          {ev.official_count} {ev.is_relay ? '队' : '人'}
                        </span>
                      </td>
                      <td className="py-2 px-2 text-center text-xs text-amber-700">
                        {ev.exhibition_count > 0 ? `${ev.exhibition_count} ${ev.is_relay ? '队' : '人'}` : '-'}
                      </td>
                      <td className="py-2 px-2 text-center text-xs">{ev.heat_count}</td>
                      <td className="py-2 px-2 text-center text-xs">
                        {ev.status === 'cancelled' ? (
                          <span className="px-2 py-0.5 rounded-full bg-slate-200 text-slate-600 no-underline inline-block">已取消</span>
                        ) : ev.status === 'completed' ? (
                          <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-700">已完赛</span>
                        ) : (
                          <span className="px-2 py-0.5 rounded-full bg-sky-100 text-sky-700">正常</span>
                        )}
                      </td>
                      <td className="py-2 px-2 text-right">
                        <div className="inline-flex items-center gap-1">
                          <button
                            onClick={() => moveEvent(idx, -1)}
                            disabled={idx === 0}
                            className="p-1 text-slate-500 hover:text-sky-700 disabled:opacity-30 cursor-pointer"
                            title="上移"
                          >
                            <ArrowUp className="w-3.5 h-3.5" />
                          </button>
                          <button
                            onClick={() => moveEvent(idx, 1)}
                            disabled={idx === events.length - 1}
                            className="p-1 text-slate-500 hover:text-sky-700 disabled:opacity-30 cursor-pointer"
                            title="下移"
                          >
                            <ArrowDown className="w-3.5 h-3.5" />
                          </button>
                          <button
                            onClick={() => toggleEventStatus(ev)}
                            className="p-1 text-slate-500 hover:text-amber-600 cursor-pointer"
                            title={ev.status === 'cancelled' ? '恢复该项目' : '取消该项目'}
                          >
                            {ev.status === 'cancelled' ? <Check className="w-3.5 h-3.5" /> : <Ban className="w-3.5 h-3.5" />}
                          </button>
                          <button
                            onClick={async () => {
                              if (!confirm(`确定删除项目「${ev.full_name}」？`)) return;
                              await api.deleteEvent(meet.id, ev.id);
                              await loadLists();
                              await onMeetUpdated();
                            }}
                            className="p-1 text-slate-400 hover:text-rose-600 cursor-pointer"
                            title="删除"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* 4. Officials */}
      {subTab === 'officials' && (
        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
          <h3 className="font-bold text-slate-800">大会组织机构与裁判员名录</h3>
          <div className="flex flex-wrap gap-2">
            <select
              value={newOff.category}
              onChange={(e) => setNewOff({ ...newOff, category: e.target.value })}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
            >
              {['组委会', '主席团', '仲裁委员会', '技术代表', '裁判员', '工作人员'].map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
            <input
              value={newOff.role}
              onChange={(e) => setNewOff({ ...newOff, role: e.target.value })}
              placeholder="职务（如 总裁判长/发令员）"
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm w-40"
            />
            <input
              value={newOff.name}
              onChange={(e) => setNewOff({ ...newOff, name: e.target.value })}
              placeholder="姓名 *"
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm w-32"
            />
            <input
              value={newOff.level}
              onChange={(e) => setNewOff({ ...newOff, level: e.target.value })}
              placeholder="等级（如 国家级）"
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm w-32"
            />
            <input
              value={newOff.organization}
              onChange={(e) => setNewOff({ ...newOff, organization: e.target.value })}
              placeholder="单位"
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm w-40"
            />
            <button
              onClick={addOfficial}
              className="inline-flex items-center gap-1 rounded-lg bg-sky-600 text-white text-sm font-semibold px-4 py-1.5 hover:bg-sky-700 cursor-pointer"
            >
              <Plus className="w-4 h-4" /> 添加
            </button>
          </div>
          {officials.length === 0 ? (
            <div className="text-sm text-slate-400 py-6 text-center">暂无裁判与工作人员记录</div>
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b bg-slate-50 text-xs text-slate-600">
                  <th className="py-2 px-3 text-left">类别</th>
                  <th className="py-2 px-3 text-left">职务</th>
                  <th className="py-2 px-3 text-left">姓名</th>
                  <th className="py-2 px-3 text-left">等级</th>
                  <th className="py-2 px-3 text-left">单位</th>
                  <th className="py-2 px-3 text-right">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {officials.map((o) => (
                  <tr key={o.id}>
                    <td className="py-2 px-3 text-xs">{o.category}</td>
                    <td className="py-2 px-3">{o.role}</td>
                    <td className="py-2 px-3 font-semibold">{o.name}</td>
                    <td className="py-2 px-3 text-xs">{o.level}</td>
                    <td className="py-2 px-3 text-xs">{o.organization}</td>
                    <td className="py-2 px-3 text-right">
                      <button
                        onClick={async () => {
                          await api.deleteOfficial(meet.id, o.id);
                          await loadLists();
                        }}
                        className="text-slate-400 hover:text-rose-600 cursor-pointer"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </div>
  );
};
