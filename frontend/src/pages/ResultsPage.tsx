import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  CheckCircle2,
  Clock,
  Download,
  Keyboard,
  Printer,
  Save,
  SlidersHorizontal,
  Timer,
  Users,
} from 'lucide-react';
import { api } from '../api';
import { HelpTip } from '../components/HelpTip';
import { RelayLineupModal } from '../components/RelayLineupModal';
import { AthleteItem, Meet } from '../types';
import { clearDraft, loadDraft, saveDraft } from '../utils/drafts';
import {
  getEventSplitDistances,
  parseRtPreview,
  previewFormatTime,
  previewMultiWatches,
  previewSplits,
} from '../utils/time';

interface Props {
  meet: Meet;
  onMeetUpdated: () => Promise<void>;
  onOpenPrint: (mode: 'bulletin', eventId?: number) => void;
  onToast: (msg: string, type?: 'ok' | 'err') => void;
}

const STATUS_BUTTONS = [
  { val: 'DNS', label: 'DNS', cls: 'bg-slate-200 text-slate-800 border-slate-400' },
  { val: 'DSQ', label: 'DSQ', cls: 'bg-rose-100 text-rose-800 border-rose-400' },
  { val: 'OTHER', label: '其他', cls: 'bg-amber-100 text-amber-900 border-amber-400' },
];

export const ResultsPage: React.FC<Props> = ({ meet, onMeetUpdated, onOpenPrint, onToast }) => {
  const [evList, setEvList] = useState<any[]>([]);
  const [activeEvId, setActiveEvId] = useState<number>(0);
  const [sheet, setSheet] = useState<any>(null);
  const [athletes, setAthletes] = useState<AthleteItem[]>([]);

  // Non-parallel mode & feature toggles synced with meet.config
  const isMultiCfg = (m?: string) => m === 'multi_watch' || m === 'three_watch';
  const [timingMode, setTimingMode] = useState<'single' | 'multi_watch'>(
    isMultiCfg(meet.config.timing_entry_mode) ? 'multi_watch' : 'single'
  );
  const [watchCount, setWatchCount] = useState<number>(
    Math.max(2, Math.min(8, Number(meet.config.watch_count || 3)))
  );
  const [enableRt, setEnableRt] = useState<boolean>(Boolean(meet.config.enable_rt));
  const [enableSplits, setEnableSplits] = useState<boolean>(Boolean(meet.config.enable_splits));
  const [splitStep400, setSplitStep400] = useState<number>(meet.config.split_interval_400plus || 50);
  const [showBehind, setShowBehind] = useState<boolean>(meet.config.show_behind ?? true);

  const [drafts, setDrafts] = useState<Record<number, any>>({});
  const [hasUnsaved, setHasUnsaved] = useState(false);
  const [saving, setSaving] = useState(false);
  const [lineupLane, setLineupLane] = useState<any>(null);

  // 2D cell refs: `r${rowIdx}_c${colIdx}`
  const cellRefs = useRef<Record<string, HTMLInputElement | null>>({});

  useEffect(() => {
    setTimingMode(isMultiCfg(meet.config.timing_entry_mode) ? 'multi_watch' : 'single');
    setWatchCount(Math.max(2, Math.min(8, Number(meet.config.watch_count || 3))));
    setEnableRt(Boolean(meet.config.enable_rt));
    setEnableSplits(Boolean(meet.config.enable_splits));
    setSplitStep400(meet.config.split_interval_400plus || 50);
    setShowBehind(meet.config.show_behind ?? true);
  }, [meet.id, meet.config]);

  const multiWatchMode = timingMode === 'multi_watch';

  const draftKeyFor = (evId: number) => `results_${meet.id}_${evId}`;

  const buildDraftsFromSheet = (data: any) => {
    const d: Record<number, any> = {};
    for (const h of data.heats || []) {
      for (const ln of h.lanes || []) {
        const rawStatus = ln.status || 'PENDING';
        let uiStatus = rawStatus;
        if (uiStatus === 'DNS_EXCUSED' || uiStatus === 'DNS_UNEXCUSED') uiStatus = 'DNS';
        if (uiStatus === 'DNF' || uiStatus === 'DQ_IMPERSONATION') uiStatus = 'OTHER';
        const splitMap: Record<number, string> = {};
        for (const sp of ln.splits || []) {
          if (sp.distance && sp.cum_str) {
            splitMap[Number(sp.distance)] = sp.cum_str;
          }
        }
        const initWatches: string[] =
          Array.isArray(ln.watches_str) && ln.watches_str.length > 0
            ? ln.watches_str.map((x: any) => (x ? String(x) : ''))
            : [ln.watch1_str || '', ln.watch2_str || '', ln.watch3_str || ''];
        d[ln.lane_id] = {
          lane_id: ln.lane_id,
          result_time_str: ln.result_time_str || '',
          orig_result_time_str: ln.result_time_str || '',
          watches_str: initWatches,
          reaction_time_str: ln.reaction_time_str || '',
          split_map: splitMap,
          status: uiStatus,
          raw_status: rawStatus,
          remark: ln.dq_reason || (uiStatus === 'OTHER' ? ln.remark : '') || '',
        };
      }
    }
    return d;
  };

  const loadList = async (selectId?: number) => {
    const [list, aths] = await Promise.all([api.listResultEvents(meet.id), api.listAthletes(meet.id)]);
    setEvList(list);
    setAthletes(aths);
    const target = selectId || activeEvId || list[0]?.id || 0;
    setActiveEvId(target);
    if (target) {
      await loadSheet(target);
    }
  };

  const loadSheet = async (evId: number) => {
    const data = await api.getEventResults(meet.id, evId);
    setSheet(data);
    const freshBase = buildDraftsFromSheet(data);
    const savedDraft = loadDraft<Record<number, any>>(draftKeyFor(evId));
    if (savedDraft) {
      const merged: Record<number, any> = { ...freshBase };
      let matchedCount = 0;
      for (const [k, v] of Object.entries(savedDraft)) {
        const lid = Number(k);
        if (merged[lid]) {
          const sv = v as any;
          const migratedWatches = Array.isArray(sv?.watches_str)
            ? sv.watches_str
            : sv?.watch1_str || sv?.watch2_str || sv?.watch3_str
            ? [sv.watch1_str || '', sv.watch2_str || '', sv.watch3_str || '']
            : merged[lid].watches_str;
          merged[lid] = {
            ...merged[lid],
            ...sv,
            watches_str: migratedWatches,
            split_map: { ...(merged[lid].split_map || {}), ...(sv?.split_map || {}) },
            lane_id: lid,
          };
          matchedCount += 1;
        }
      }
      if (matchedCount > 0) {
        setDrafts(merged);
        setHasUnsaved(true);
      } else {
        clearDraft(draftKeyFor(evId));
        setDrafts(freshBase);
        setHasUnsaved(false);
      }
    } else {
      setDrafts(freshBase);
      setHasUnsaved(false);
    }
  };

  useEffect(() => {
    loadList();
  }, [meet.id]);

  // Persist result mode/feature toggles to meet.config so exports (成绩册/公告单) stay 100% aligned
  const persistConfigPatch = async (patch: Record<string, any>) => {
    try {
      await api.updateMeet(meet.id, { config: patch });
      await onMeetUpdated();
      if (activeEvId) {
        const fresh = await api.getEventResults(meet.id, activeEvId);
        setSheet(fresh);
      }
    } catch (e: any) {
      onToast(e.message, 'err');
    }
  };

  const handleTimingModeChange = async (nextMode: 'single' | 'multi_watch') => {
    if (nextMode === timingMode) return;
    if (nextMode === 'single') {
      // Carry over unsaved multi-watch computed medians into result_time_str
      setDrafts((prev) => {
        const next: Record<number, any> = { ...prev };
        let changed = false;
        for (const k of Object.keys(next)) {
          const d = next[Number(k)];
          if (d && !d.result_time_str?.trim()) {
            const activeWatches = (d.watches_str || []).slice(0, watchCount);
            const wp = previewMultiWatches(activeWatches);
            if (wp.formatted && !wp.hasError) {
              next[Number(k)] = { ...d, result_time_str: wp.formatted, status: 'OK' };
              changed = true;
            }
          }
        }
        if (changed && activeEvId) saveDraft(draftKeyFor(activeEvId), next);
        return next;
      });
    }
    setTimingMode(nextMode);
    await persistConfigPatch({ timing_entry_mode: nextMode });
  };

  const handleWatchCountChange = async (nextCount: number) => {
    const clamped = Math.max(2, Math.min(8, nextCount));
    setWatchCount(clamped);
    await persistConfigPatch({ watch_count: clamped });
  };

  const handleToggleRt = async () => {
    const next = !enableRt;
    setEnableRt(next);
    await persistConfigPatch({ enable_rt: next });
  };

  const handleToggleSplits = async () => {
    const next = !enableSplits;
    setEnableSplits(next);
    await persistConfigPatch({ enable_splits: next });
  };

  const handleSplitStepChange = async (step: number) => {
    setSplitStep400(step);
    await persistConfigPatch({ split_interval_400plus: step });
  };

  const handleToggleBehind = async () => {
    const next = !showBehind;
    setShowBehind(next);
    await persistConfigPatch({ show_behind: next });
  };

  // Active split checkpoints for the currently selected event
  const splitDistances = useMemo(() => {
    if (!enableSplits || !sheet?.event) return [];
    return getEventSplitDistances(
      meet.pool_length || 50,
      sheet.event.distance || 50,
      splitStep400
    );
  }, [enableSplits, sheet?.event, meet.pool_length, splitStep400]);

  const showSplitCols = enableSplits && splitDistances.length > 0;
  const finalSplitDist = showSplitCols ? splitDistances[splitDistances.length - 1] : 0;

  // Total navigable input columns per row: [RT?] + [splits...] + [N watches | 1 time] + [note]
  const totalInputCols =
    (enableRt ? 1 : 0) +
    (showSplitCols ? splitDistances.length : 0) +
    (multiWatchMode ? watchCount : 1) +
    1;

  // Ctrl+S shortcut
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
        e.preventDefault();
        handleSave();
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  });

  // Flatten all lanes across heats for seamless 2D arrow navigation
  const flatLanes: any[] = [];
  if (sheet?.heats) {
    for (const h of sheet.heats) {
      for (const ln of h.lanes) {
        flatLanes.push(ln);
      }
    }
  }
  const laneRowIndex = new Map<number, number>();
  flatLanes.forEach((ln, idx) => laneRowIndex.set(ln.lane_id, idx));

  const updateDraft = (laneId: number, patch: Record<string, any>) => {
    setDrafts((prev) => {
      const next = {
        ...prev,
        [laneId]: { ...(prev[laneId] || { lane_id: laneId }), ...patch },
      };
      if (activeEvId) saveDraft(draftKeyFor(activeEvId), next);
      setHasUnsaved(true);
      return next;
    });
  };

  const handleSave = async () => {
    if (!activeEvId || !sheet) return;
    setSaving(true);
    try {
      const payload = Object.values(drafts).map((d: any) => {
        const rawArr: string[] = Array.isArray(d.watches_str) ? d.watches_str : [];
        const activeWatches = Array.from({ length: watchCount }, (_, i) => rawArr[i]?.trim() || null);
        const hasWatches = activeWatches.some(Boolean);
        const directStr = d.result_time_str?.trim() || null;

        let outDirect: string | null = null;
        let outWatches: Array<string | null> | undefined = undefined;

        if (multiWatchMode) {
          if (hasWatches) {
            outDirect = null;
            outWatches = activeWatches;
          } else {
            outDirect = directStr;
            outWatches = [];
          }
        } else {
          outDirect = directStr;
          if (!outDirect && hasWatches) {
            outWatches = activeWatches;
          } else if (outDirect && outDirect === d.orig_result_time_str && hasWatches) {
            outWatches = activeWatches;
          } else {
            outWatches = [];
          }
        }

        let submitStatus = d.status;
        if (
          d.status === 'DNS' &&
          (d.raw_status === 'DNS_EXCUSED' || d.raw_status === 'DNS_UNEXCUSED')
        ) {
          submitStatus = d.raw_status;
        } else if (
          d.status === 'OTHER' &&
          (d.raw_status === 'DNF' || d.raw_status === 'DQ_IMPERSONATION')
        ) {
          submitStatus = d.raw_status;
        }

        const outItem: Record<string, any> = {
          lane_id: d.lane_id,
          result_time_str: outDirect,
          watches_str: outWatches,
          status: submitStatus,
          dq_reason: d.remark || '',
          remark: d.remark || '',
        };

        if (enableRt) {
          outItem.reaction_time_str = (d.reaction_time_str || '').trim();
        }
        if (showSplitCols) {
          const spMap: Record<number, string> = d.split_map || {};
          outItem.splits = splitDistances.map((dist) => ({
            distance: dist,
            cum_str: (spMap[dist] || '').trim(),
          }));
        }

        return outItem;
      });
      const fresh = await api.saveEventResults(meet.id, activeEvId, payload);
      clearDraft(draftKeyFor(activeEvId));
      setHasUnsaved(false);
      setSheet(fresh);
      setDrafts(buildDraftsFromSheet(fresh));
      const list = await api.listResultEvents(meet.id);
      setEvList(list);
      await onMeetUpdated();
      onToast('成绩已保存并实时重算名次与团体总分');
    } catch (e: any) {
      onToast(e.message, 'err');
    } finally {
      setSaving(false);
    }
  };

  const focusCell = (rowIdx: number, colIdx: number, dirRow = 0, dirCol = 0) => {
    let r = rowIdx;
    let c = colIdx;
    for (let step = 0; step < flatLanes.length + totalInputCols + 2; step++) {
      if (r < 0 || r >= flatLanes.length || c < 0 || c >= totalInputCols) return;
      const el = cellRefs.current[`r${r}_c${c}`];
      if (el && !el.disabled) {
        el.focus();
        el.select();
        return;
      }
      if (dirRow !== 0) r += dirRow;
      else if (dirCol !== 0) c += dirCol;
      else return;
    }
  };

  const handleCellKeyDown = (e: React.KeyboardEvent<HTMLInputElement>, rowIdx: number, colIdx: number) => {
    const inp = e.currentTarget;
    if (e.key === 'ArrowDown' || e.key === 'Enter') {
      e.preventDefault();
      focusCell(rowIdx + 1, colIdx, 1, 0);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      focusCell(rowIdx - 1, colIdx, -1, 0);
    } else if (e.key === 'ArrowRight') {
      if (inp.value === '' || (inp.selectionStart === inp.value.length && inp.selectionEnd === inp.value.length)) {
        e.preventDefault();
        focusCell(rowIdx, colIdx + 1, 0, 1);
      }
    } else if (e.key === 'ArrowLeft') {
      if (inp.value === '' || (inp.selectionStart === 0 && inp.selectionEnd === 0)) {
        e.preventDefault();
        focusCell(rowIdx, colIdx - 1, 0, -1);
      }
    }
  };

  // Preview table flags
  const previewHasPoints = Boolean(sheet?.ranked?.some((it: any) => it.points > 0));
  const previewHasRemarks = Boolean(sheet?.ranked?.some((it: any) => Boolean(it.remark)));

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      {/* Left Sidebar: Events Progress */}
      <div className="lg:col-span-3 bg-white rounded-2xl border border-slate-200 p-3 h-fit max-h-[82vh] overflow-y-auto">
        <div className="text-xs font-bold text-slate-500 px-2 pb-2 uppercase tracking-wide">
          赛程项目录入进度
        </div>
        <div className="space-y-1">
          {evList.map((ev) => {
            const isAct = ev.id === activeEvId;
            const done = ev.total_lanes > 0 && ev.recorded_lanes === ev.total_lanes;
            const partial = ev.recorded_lanes > 0 && !done;
            return (
              <button
                key={ev.id}
                onClick={() => {
                  setActiveEvId(ev.id);
                  loadSheet(ev.id);
                }}
                className={`w-full text-left px-3 py-2 rounded-xl text-xs transition flex items-center justify-between gap-2 cursor-pointer ${
                  isAct
                    ? 'bg-sky-600 text-white font-semibold shadow-xs'
                    : 'hover:bg-slate-100 text-slate-700'
                }`}
              >
                <span className="truncate">
                  {ev.event_no}. {ev.full_name}
                </span>
                <span
                  className={`shrink-0 inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[10px] font-mono ${
                    isAct
                      ? 'bg-white/20 text-white'
                      : done
                      ? 'bg-emerald-100 text-emerald-700'
                      : partial
                      ? 'bg-amber-100 text-amber-800'
                      : 'bg-slate-100 text-slate-500'
                  }`}
                >
                  {done && <CheckCircle2 className="w-3 h-3" />}
                  {ev.recorded_lanes}/{ev.total_lanes}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Right Main Area: Fast Entry + Instant Bulletin */}
      <div className="lg:col-span-9 space-y-4">
        {sheet ? (
          <>
            {/* Top Sticky Header & Mode/Feature Selector */}
            <div className="bg-white rounded-2xl border border-slate-200 p-4 space-y-3 sticky top-0 z-20 shadow-xs">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-base font-bold text-slate-800">
                      {sheet.event.session_short ? `${sheet.event.session_short}，` : ''}第 {sheet.event.event_no} 项：
                      {sheet.event.full_name}（{sheet.event.round_type}）
                    </h2>
                    {hasUnsaved && (
                      <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-100 text-amber-900 font-semibold">
                        未保存
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-slate-500 mt-0.5 flex items-center gap-1.5">
                    <Keyboard className="w-3.5 h-3.5 text-sky-600" />
                    <span>方向键 / Enter 切格 · Ctrl+S 保存</span>
                    <span className="text-slate-300">|</span>
                    <span>{meet.pool_length === 25 ? '25米短池' : '50米标准池'}</span>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    onClick={handleSave}
                    disabled={saving}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-sky-600 hover:bg-sky-700 text-white text-sm font-bold px-4 py-2 shadow-xs cursor-pointer disabled:opacity-50"
                  >
                    <Save className="w-4 h-4" />
                    {saving ? '保存中...' : '保存并算名次'}
                  </button>
                  <button
                    onClick={() => onOpenPrint('bulletin', activeEvId)}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold px-4 py-2 shadow-xs cursor-pointer"
                  >
                    <Printer className="w-4 h-4" />
                    打印 A4 公告单
                  </button>
                  <a
                    href={`/api/meets/${meet.id}/export/bulletin.docx?event_id=${activeEvId}`}
                    className="inline-flex items-center gap-1 rounded-xl border border-slate-300 hover:bg-slate-50 text-slate-700 text-xs font-medium px-3 py-2"
                  >
                    <Download className="w-3.5 h-3.5" /> Word
                  </a>
                </div>
              </div>

              {/* Non-parallel Mode & Feature Selector Bar */}
              <div className="flex flex-wrap items-center gap-3 pt-2.5 border-t border-slate-100 text-xs">
                {/* 1. Timing mode (mutually exclusive) */}
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-slate-500 font-medium inline-flex items-center gap-1">
                    <Timer className="w-3.5 h-3.5 text-sky-600" /> 计时方式：
                  </span>
                  <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5">
                    <button
                      type="button"
                      onClick={() => handleTimingModeChange('single')}
                      className={`px-2.5 py-1 rounded-md font-semibold transition cursor-pointer ${
                        !multiWatchMode
                          ? 'bg-sky-600 text-white shadow-xs'
                          : 'text-slate-600 hover:text-slate-900'
                      }`}
                    >
                      单成绩极速
                    </button>
                    <button
                      type="button"
                      onClick={() => handleTimingModeChange('multi_watch')}
                      className={`px-2.5 py-1 rounded-md font-semibold transition cursor-pointer ${
                        multiWatchMode
                          ? 'bg-amber-500 text-white shadow-xs'
                          : 'text-slate-600 hover:text-slate-900'
                      }`}
                    >
                      多表取中位
                    </button>
                  </div>
                  {multiWatchMode && (
                    <label className="inline-flex items-center gap-1 bg-amber-50 border border-amber-200 rounded-lg px-2 py-1 text-amber-900 font-medium">
                      <span>表数:</span>
                      <select
                        value={watchCount}
                        onChange={(e) => handleWatchCountChange(Number(e.target.value))}
                        className="bg-white border border-amber-300 rounded px-1.5 py-0.5 text-xs font-bold text-amber-900 focus:outline-none cursor-pointer"
                      >
                        {[2, 3, 4, 5, 6, 7, 8].map((n) => (
                          <option key={n} value={n}>
                            {n} 块表
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                </div>

                <span className="text-slate-200 hidden sm:inline">|</span>

                {/* 2. Independent feature switches (composable, synced to 成绩册 & 公告单) */}
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-slate-500 font-medium inline-flex items-center gap-1">
                    <SlidersHorizontal className="w-3.5 h-3.5 text-sky-600" /> 功能选项：
                  </span>
                  <label
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border cursor-pointer font-medium transition ${
                      enableRt
                        ? 'bg-sky-50 border-sky-300 text-sky-800'
                        : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={enableRt}
                      onChange={handleToggleRt}
                      className="accent-sky-600"
                    />
                    <span>R.T. 出发反应时</span>
                  </label>

                  <label
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border cursor-pointer font-medium transition ${
                      enableSplits
                        ? 'bg-indigo-50 border-indigo-300 text-indigo-800'
                        : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={enableSplits}
                      onChange={handleToggleSplits}
                      className="accent-indigo-600"
                    />
                    <span>分段成绩记录</span>
                  </label>

                  {enableSplits && (sheet.event.distance || 0) >= 400 && (
                    <div className="inline-flex items-center gap-1 bg-indigo-50/70 border border-indigo-200 rounded-lg px-2 py-0.5 text-[11px] text-indigo-900">
                      <span>分段间隔:</span>
                      {(meet.pool_length === 25 ? [25, 50, 100] : [50, 100]).map((step) => (
                        <button
                          key={step}
                          type="button"
                          onClick={() => handleSplitStepChange(step)}
                          className={`px-1.5 py-0.5 rounded font-semibold cursor-pointer ${
                            splitStep400 === step
                              ? 'bg-indigo-600 text-white'
                              : 'hover:bg-indigo-100 text-indigo-700'
                          }`}
                        >
                          {step}m
                        </button>
                      ))}
                    </div>
                  )}

                  <label
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border cursor-pointer font-medium transition ${
                      showBehind
                        ? 'bg-emerald-50 border-emerald-300 text-emerald-800'
                        : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={showBehind}
                      onChange={handleToggleBehind}
                      className="accent-emerald-600"
                    />
                    <span>显示落后秒差</span>
                  </label>

                  <HelpTip
                    title="录入模式与成绩册列联动说明"
                    text={
                      '• 计时方式（单成绩极速 / 多表取中位）互斥切换；多表模式可自由选择 2–8 块手表，奇数块取中位、偶数块取中间两表均值（按泳联规则 0.005s 向慢进位）。\n' +
                      '• R.T.、分段成绩、落后秒差可任意独立叠加。\n' +
                      '• 开启「分段成绩记录」后，输入每个距离节点的累计时刻（如 50M、100M），系统自动算出各段单趟用时，单成绩模式下末段自动同步为最终成绩；50米（长池）/25米（短池）单趟项目自动隐藏分段列。\n' +
                      '• 以上功能开关会同步控制实时预览、《单项成绩公告单》与《比赛成绩册》的对应列显隐。'
                    }
                  />
                </div>
              </div>
            </div>

            {/* Heats Entry Tables */}
            {sheet.heats.length === 0 ? (
              <div className="bg-white rounded-2xl border border-slate-200 p-10 text-center text-sm text-slate-400">
                该项目尚未分组排道，请先在「分组排道」页生成分组。
              </div>
            ) : (
              sheet.heats.map((h: any) => (
                <div key={h.id} className="bg-white rounded-2xl border border-slate-200 overflow-hidden shadow-xs">
                  <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
                    <div className="font-bold text-sm text-slate-800">
                      第 {h.heat_no} 组
                      {h.is_combined && (
                        <span className="ml-2 text-xs text-indigo-700 font-normal">{h.combined_label}</span>
                      )}
                    </div>
                    <span className="text-xs text-slate-500">{h.lanes.length} 道参赛</span>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b text-xs text-slate-500 bg-slate-50/40">
                          <th className="py-2 px-2 w-10 text-center">道次</th>
                          <th className="py-2 px-2 text-left min-w-[130px]">姓名 / 代表队</th>
                          {enableRt && (
                            <th className="py-2 px-1.5 w-20 text-center">
                              R.T.
                              <HelpTip text="出发反应时（秒），支持输入 0.68、.68 或两位简输 68 自动转为 0.68。" />
                            </th>
                          )}
                          {showSplitCols &&
                            splitDistances.map((dist) => (
                              <th key={dist} className="py-2 px-1.5 w-24 text-center text-indigo-700">
                                {dist}M
                              </th>
                            ))}
                          {multiWatchMode ? (
                            <>
                              {Array.from({ length: watchCount }, (_, wi) => (
                                <th key={wi} className="py-2 px-1.5 w-20 text-center">
                                  表 {wi + 1}
                                </th>
                              ))}
                              <th className="py-2 px-2 w-20 text-center">中位成绩</th>
                            </>
                          ) : (
                            <th className={`py-2 px-2 text-left ${showSplitCols ? 'w-32' : 'w-48'}`}>
                              比赛成绩
                              <HelpTip
                                title="成绩录入格式（简输 & 标准均支持）"
                                text={
                                  '• 1 分钟以内（如 25.37）：标准输入 25.37 或简输 2537。\n' +
                                  '• 超过 1 分钟（如 1:07.57）：标准输入 1:07.57、1:07:57 或简输 10757。\n' +
                                  '• 开启分段成绩时，录入最后一段累计时刻会自动同步至比赛成绩。'
                                }
                              />
                            </th>
                          )}
                          <th className="py-2 px-2 text-left">状态标记</th>
                          <th className="py-2 px-2 w-20 text-center">名次 / 分</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {h.lanes.map((ln: any) => {
                          const rIdx = laneRowIndex.get(ln.lane_id) ?? 0;
                          const dr = drafts[ln.lane_id] || {};
                          const nonFinish = ['DNS', 'DSQ', 'OTHER'].includes(dr.status);
                          const isDns = dr.status === 'DNS';
                          const preview = !nonFinish ? previewFormatTime(dr.result_time_str || '') : { formatted: '', error: '' };
                          const rtPrev = !isDns ? parseRtPreview(dr.reaction_time_str || '') : { ms: null, formatted: '', error: '' };
                          const splitPrevs =
                            showSplitCols && !isDns
                              ? previewSplits(splitDistances, dr.split_map || {})
                              : [];
                          const laneWatches: string[] = Array.isArray(dr.watches_str) ? dr.watches_str : [];
                          const activeWatches = Array.from({ length: watchCount }, (_, wi) => laneWatches[wi] || '');
                          const watchesPreview = !nonFinish
                            ? previewMultiWatches(activeWatches)
                            : { formatted: '', hasError: false };

                          let colCursor = 0;
                          const rtColIdx = enableRt ? colCursor++ : -1;
                          const splitColStart = showSplitCols ? colCursor : -1;
                          if (showSplitCols) colCursor += splitDistances.length;
                          const timeColStart = colCursor;
                          colCursor += multiWatchMode ? watchCount : 1;
                          const noteColIdx = colCursor;

                          return (
                            <tr key={ln.lane_id} className={ln.is_exhibition ? 'bg-amber-50/50' : 'hover:bg-slate-50/60'}>
                              <td className="py-2 px-2 text-center font-bold text-sky-800">{ln.lane_no}</td>
                              <td className="py-2 px-2">
                                <div className="font-bold text-slate-900 flex items-center gap-1.5 flex-wrap">
                                  <span>{ln.name}</span>
                                  {ln.is_exhibition && (
                                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-200 text-amber-900 font-semibold">
                                      测试
                                    </span>
                                  )}
                                  {h.is_combined && ln.event_id !== activeEvId && (
                                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-indigo-100 text-indigo-800">
                                      {ln.event_label}
                                    </span>
                                  )}
                                </div>
                                <div className="text-xs text-slate-500">{ln.unit_name}</div>
                                {ln.is_relay_team && (
                                  <div className="mt-1 flex items-center gap-1.5 flex-wrap">
                                    <button
                                      type="button"
                                      onClick={() => setLineupLane(ln)}
                                      className={`inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded border font-medium cursor-pointer ${
                                        ln.relay_members?.length > 0
                                          ? 'bg-indigo-50 border-indigo-200 text-indigo-800 hover:bg-indigo-100'
                                          : 'bg-sky-50 border-sky-200 text-sky-800 hover:bg-sky-100'
                                      }`}
                                    >
                                      <Users className="w-3 h-3" />
                                      {ln.relay_members?.length > 0
                                        ? `棒次(${ln.relay_members.length}人)`
                                        : '登记棒次'}
                                    </button>
                                    {ln.relay_members?.length > 0 && (
                                      <span className="text-[11px] text-slate-500 truncate max-w-[180px]" title={ln.relay_members.map((m: any) => m.name).join('、')}>
                                        {ln.relay_members.map((m: any) => m.name).join('、')}
                                      </span>
                                    )}
                                  </div>
                                )}
                              </td>

                              {/* Optional R.T. Input */}
                              {enableRt && (
                                <td className="py-2 px-1 align-top">
                                  <input
                                    ref={(el) => { cellRefs.current[`r${rIdx}_c${rtColIdx}`] = el; }}
                                    disabled={isDns}
                                    value={dr.reaction_time_str || ''}
                                    onChange={(e) => updateDraft(ln.lane_id, { reaction_time_str: e.target.value })}
                                    onKeyDown={(e) => handleCellKeyDown(e, rIdx, rtColIdx)}
                                    placeholder="0.68"
                                    title={rtPrev.error || rtPrev.formatted || ''}
                                    className={`w-full rounded-lg border px-1.5 py-1.5 text-xs font-mono text-center disabled:bg-slate-100 focus:outline-none focus:ring-2 focus:ring-sky-300 ${
                                      rtPrev.error ? 'border-rose-400 bg-rose-50' : 'border-slate-300'
                                    }`}
                                  />
                                  {rtPrev.error ? (
                                    <div className="text-[10px] text-rose-600 text-center mt-0.5">{rtPrev.error}</div>
                                  ) : rtPrev.formatted ? (
                                    <div className="text-[10px] text-slate-400 font-mono text-center mt-0.5">{rtPrev.formatted}</div>
                                  ) : null}
                                </td>
                              )}

                              {/* Optional Split Cumulative Time Inputs */}
                              {showSplitCols &&
                                splitDistances.map((dist, sIdx) => {
                                  const sp = splitPrevs[sIdx];
                                  const cIdx = splitColStart + sIdx;
                                  const rawVal = dr.split_map?.[dist] || '';
                                  return (
                                    <td key={dist} className="py-2 px-1 align-top">
                                      <input
                                        ref={(el) => { cellRefs.current[`r${rIdx}_c${cIdx}`] = el; }}
                                        disabled={isDns}
                                        value={rawVal}
                                        onChange={(e) => {
                                          const nextVal = e.target.value;
                                          const nextMap = { ...(dr.split_map || {}), [dist]: nextVal };
                                          const patch: Record<string, any> = { split_map: nextMap };
                                          // In single-time mode, editing the final split auto-syncs finish time
                                          if (!multiWatchMode && dist === finalSplitDist && !nonFinish) {
                                            patch.result_time_str = nextVal;
                                            patch.status = nextVal.trim() ? 'OK' : 'PENDING';
                                          }
                                          updateDraft(ln.lane_id, patch);
                                        }}
                                        onKeyDown={(e) => handleCellKeyDown(e, rIdx, cIdx)}
                                        placeholder={dist === finalSplitDist ? '终成绩' : `${dist}M`}
                                        className={`w-full rounded-lg border px-1.5 py-1.5 text-xs font-mono text-center disabled:bg-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-300 ${
                                          sp?.error ? 'border-rose-400 bg-rose-50' : 'border-indigo-200 bg-indigo-50/20'
                                        }`}
                                      />
                                      {sp?.error ? (
                                        <div className="text-[10px] text-rose-600 text-center mt-0.5">{sp.error}</div>
                                      ) : sp?.lapFormatted ? (
                                        <div className="text-[10px] text-indigo-700 font-mono text-center mt-0.5">
                                          ({sp.lapFormatted})
                                        </div>
                                      ) : null}
                                    </td>
                                  );
                                })}

                              {/* Timing Inputs: Multi-Watch (N watches) or Single */}
                              {multiWatchMode ? (
                                <>
                                  {activeWatches.map((wVal, wIdx) => {
                                    const wp = !nonFinish ? previewFormatTime(wVal) : { formatted: '', error: '' };
                                    const cIdx = timeColStart + wIdx;
                                    return (
                                      <td key={wIdx} className="py-2 px-1 align-top">
                                        <input
                                          ref={(el) => { cellRefs.current[`r${rIdx}_c${cIdx}`] = el; }}
                                          disabled={nonFinish}
                                          value={wVal}
                                          onChange={(e) => {
                                            const nextVal = e.target.value;
                                            const nextArr = Array.from(
                                              { length: Math.max(watchCount, laneWatches.length) },
                                              (_, i) => (i === wIdx ? nextVal : laneWatches[i] || '')
                                            );
                                            const anyWatch = nextArr.slice(0, watchCount).some((x) => x.trim());
                                            updateDraft(ln.lane_id, {
                                              watches_str: nextArr,
                                              status: anyWatch ? 'OK' : dr.result_time_str?.trim() ? 'OK' : 'PENDING',
                                            });
                                          }}
                                          onKeyDown={(e) => handleCellKeyDown(e, rIdx, cIdx)}
                                          placeholder="2537"
                                          title={wp.error || wp.formatted || ''}
                                          className={`w-full rounded-lg border px-1.5 py-1.5 text-xs font-mono text-center disabled:bg-slate-100 focus:outline-none focus:ring-2 focus:ring-sky-300 ${
                                            wp.error ? 'border-rose-400 bg-rose-50' : 'border-slate-300'
                                          }`}
                                        />
                                      </td>
                                    );
                                  })}
                                  <td className="py-2 px-2 text-center font-mono font-bold text-sky-800 align-top pt-3">
                                    {watchesPreview.hasError ? (
                                      <span className="text-xs text-rose-600 font-normal">格式有误</span>
                                    ) : (
                                      watchesPreview.formatted || dr.result_time_str || ln.result_time_str || '-'
                                    )}
                                  </td>
                                </>
                              ) : (
                                <td className="py-2 px-2 align-top">
                                  <div className="flex items-center gap-1.5">
                                    <input
                                      ref={(el) => { cellRefs.current[`r${rIdx}_c${timeColStart}`] = el; }}
                                      disabled={nonFinish}
                                      value={dr.result_time_str || ''}
                                      onChange={(e) => {
                                        const nextVal = e.target.value;
                                        const patch: Record<string, any> = {
                                          result_time_str: nextVal,
                                          status: nextVal.trim() ? 'OK' : 'PENDING',
                                        };
                                        if (showSplitCols && finalSplitDist) {
                                          patch.split_map = { ...(dr.split_map || {}), [finalSplitDist]: nextVal };
                                        }
                                        updateDraft(ln.lane_id, patch);
                                      }}
                                      onKeyDown={(e) => handleCellKeyDown(e, rIdx, timeColStart)}
                                      placeholder={showSplitCols ? '终成绩' : '25.37 / 2537'}
                                      className={`${showSplitCols ? 'w-24' : 'w-32'} rounded-lg border px-2 py-1.5 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-sky-300 disabled:bg-slate-100 ${
                                        preview.error ? 'border-rose-400 bg-rose-50' : 'border-slate-300'
                                      }`}
                                    />
                                    {preview.formatted && (
                                      <span className="text-xs font-mono text-emerald-700 font-semibold">
                                        {preview.formatted}
                                      </span>
                                    )}
                                    {preview.error && (
                                      <span className="text-[11px] text-rose-600">{preview.error}</span>
                                    )}
                                  </div>
                                </td>
                              )}

                              <td className="py-2 px-2 align-top">
                                <div className="flex flex-wrap items-center gap-1">
                                  {STATUS_BUTTONS.map((opt) => {
                                    const active = dr.status === opt.val;
                                    return (
                                      <button
                                        key={opt.val}
                                        type="button"
                                        onClick={() => {
                                          const nextStatus = active ? 'PENDING' : opt.val;
                                          const patch: Record<string, any> = {
                                            status: nextStatus,
                                            raw_status: nextStatus,
                                            result_time_str: '',
                                            watches_str: [],
                                          };
                                          if (nextStatus === 'DNS') {
                                            patch.reaction_time_str = '';
                                            patch.split_map = {};
                                          }
                                          updateDraft(ln.lane_id, patch);
                                          if (nextStatus === 'OTHER') {
                                            setTimeout(() => cellRefs.current[`r${rIdx}_c${noteColIdx}`]?.focus(), 30);
                                          }
                                        }}
                                        className={`px-2 py-1 rounded-md border text-xs font-medium transition cursor-pointer ${
                                          active
                                            ? opt.cls + ' ring-1 ring-slate-400 font-bold'
                                            : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-50'
                                        }`}
                                      >
                                        {opt.label}
                                      </button>
                                    );
                                  })}

                                  {(dr.status === 'OTHER' || dr.status === 'DSQ') && (
                                    <input
                                      ref={(el) => { cellRefs.current[`r${rIdx}_c${noteColIdx}`] = el; }}
                                      value={dr.remark || ''}
                                      onChange={(e) => updateDraft(ln.lane_id, { remark: e.target.value })}
                                      onKeyDown={(e) => handleCellKeyDown(e, rIdx, noteColIdx)}
                                      placeholder={dr.status === 'DSQ' ? '犯规原因(可选)' : '手动输入备注说明...'}
                                      className="rounded-md border border-amber-300 bg-amber-50/40 px-2 py-1 text-xs w-36 focus:outline-none focus:ring-2 focus:ring-amber-300"
                                    />
                                  )}
                                </div>
                              </td>

                              <td className="py-2 px-2 text-center align-top pt-2.5">
                                {ln.overall_rank ? (
                                  <div>
                                    <span className="font-bold text-sky-800">
                                      第{ln.overall_rank}名{ln.is_tied ? '(并)' : ''}
                                    </span>
                                    <div className="text-[11px] text-emerald-700 font-semibold">+{ln.points}分</div>
                                  </div>
                                ) : (
                                  <span className="text-xs text-slate-500">{ln.remark || '-'}</span>
                                )}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              ))
            )}

            {/* Instant Ranked Bulletin Preview — aligned with Reference Image & Results Book (retaining 组排名 in UI) */}
            {sheet.ranked?.length > 0 && (
              <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 font-bold text-slate-800 text-sm">
                    <Clock className="w-4 h-4 text-sky-600" />
                    <span>本项实时正式排名预览（格式与成绩册一致，界面保留组排名列）</span>
                  </div>
                  <button
                    onClick={() => onOpenPrint('bulletin', activeEvId)}
                    className="text-xs font-semibold text-emerald-700 hover:underline inline-flex items-center gap-1 cursor-pointer"
                  >
                    <Printer className="w-3.5 h-3.5" /> 直接弹出 A4 打印上墙
                  </button>
                </div>

                {/* Reference-aligned event header */}
                <div className="rounded-xl bg-slate-50/70 border border-slate-200 px-4 py-2.5 text-xs text-slate-700 space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold">
                      {sheet.event.session_short ? `${sheet.event.session_short}，` : ''}第{sheet.event.event_no}项
                    </span>
                    <span className="font-mono text-slate-600">{sheet.event.session_date}</span>
                  </div>
                  <div className="grid grid-cols-3 items-center">
                    <span className="font-bold text-slate-900">{sheet.event.full_name}</span>
                    <span className="text-center font-semibold text-slate-800">{sheet.event.round_type}</span>
                    <span className="text-right text-slate-600">
                      {sheet.event.venue}
                      {meet.pool_length === 25 ? '（25米短池）' : ''}
                    </span>
                  </div>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="border-t-2 border-b border-slate-700 text-slate-700 bg-slate-50/50">
                        <th className="py-2 px-2 text-center w-14">名次</th>
                        <th className="py-2 px-2 text-center w-14">组/道</th>
                        <th className="py-2 px-2 text-center w-14 text-sky-700">组排名</th>
                        <th className="py-2 px-2 text-left">单位</th>
                        <th className="py-2 px-2 text-left">运动员</th>
                        {enableRt && <th className="py-2 px-2 text-center w-14">R.T.</th>}
                        {showSplitCols &&
                          splitDistances.map((dist) => (
                            <th key={dist} className="py-2 px-2 text-center font-mono">
                              {dist}M
                            </th>
                          ))}
                        <th className="py-2 px-2 text-center w-20">成绩</th>
                        {showBehind && <th className="py-2 px-2 text-center w-16">落后</th>}
                        {previewHasPoints && <th className="py-2 px-2 text-center w-14">得分</th>}
                        {previewHasRemarks && <th className="py-2 px-2 text-left">备注</th>}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 border-b-2 border-slate-700">
                      {sheet.ranked.map((it: any) => {
                        const spByDist = new Map<number, any>(
                          (it.splits || []).map((s: any) => [Number(s.distance), s])
                        );
                        const unitCell = it.is_relay_team
                          ? it.name || it.unit_name
                          : meet.config.use_short_unit_name_in_heats
                          ? it.unit_short_name || it.unit_name
                          : it.unit_name;
                        const athleteCell = it.is_relay_team
                          ? (it.relay_members || []).map((m: any) => m.name).join('、')
                          : it.name;
                        return (
                          <tr key={it.lane_id} className={it.is_exhibition ? 'bg-amber-50/50' : ''}>
                            <td className="py-2 px-2 text-center font-bold">
                              {it.overall_rank ? `${it.overall_rank}${it.is_tied ? '(并)' : ''}` : ''}
                            </td>
                            <td className="py-2 px-2 text-center font-mono text-slate-600">
                              {it.heat_no ? `${it.heat_no}/${it.lane_no}` : ''}
                            </td>
                            <td className="py-2 px-2 text-center font-mono text-sky-700">
                              {it.heat_rank || ''}
                            </td>
                            <td className="py-2 px-2 text-slate-800">{unitCell}</td>
                            <td className="py-2 px-2 font-semibold text-slate-900">{athleteCell}</td>
                            {enableRt && (
                              <td className="py-2 px-2 text-center font-mono text-slate-700">
                                {it.reaction_time_str || ''}
                              </td>
                            )}
                            {showSplitCols &&
                              splitDistances.map((dist) => {
                                const sp = spByDist.get(dist);
                                return (
                                  <td key={dist} className="py-1.5 px-2 text-center font-mono leading-tight">
                                    {sp ? (
                                      <>
                                        <div>{sp.cum_str}</div>
                                        {sp.lap_str && (
                                          <div className="text-[10px] text-slate-500">({sp.lap_str})</div>
                                        )}
                                      </>
                                    ) : null}
                                  </td>
                                );
                              })}
                            <td className="py-2 px-2 text-center font-mono font-bold text-slate-900">
                              {it.result_time_str}
                            </td>
                            {showBehind && (
                              <td className="py-2 px-2 text-center font-mono text-slate-600">
                                {it.behind_str || ''}
                              </td>
                            )}
                            {previewHasPoints && (
                              <td className="py-2 px-2 text-center font-semibold text-emerald-700">
                                {it.points ? it.points : ''}
                              </td>
                            )}
                            {previewHasRemarks && (
                              <td className="py-2 px-2 text-slate-600">{it.remark}</td>
                            )}
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                {(enableRt || previewHasRemarks) && (
                  <div className="text-[11px] text-slate-500 flex flex-wrap gap-4 pt-1">
                    {enableRt && <span>R.T.-出发时间</span>}
                    <span>DNS-弃权</span>
                    <span>DSQ-犯规</span>
                  </div>
                )}
              </div>
            )}
          </>
        ) : (
          <div className="bg-white rounded-2xl border border-slate-200 p-10 text-center text-slate-400">
            请先在左侧选择一个赛程项目。
          </div>
        )}
      </div>

      {/* On-site Relay Lineup Registration Modal */}
      {lineupLane && sheet?.event && (
        <RelayLineupModal
          meetId={meet.id}
          entryId={lineupLane.entry_id}
          teamLabel={lineupLane.name || lineupLane.unit_name}
          unitId={lineupLane.unit_id}
          unitName={lineupLane.unit_name}
          eventName={sheet.event.full_name}
          eventGender={sheet.event.gender || '混合'}
          relaySize={sheet.event.relay_size || 4}
          initialMembers={lineupLane.relay_members || []}
          unitAthletes={athletes.filter((a) => a.unit_id === lineupLane.unit_id)}
          onClose={() => setLineupLane(null)}
          onSaved={async () => {
            if (activeEvId) {
              const fresh = await api.getEventResults(meet.id, activeEvId);
              setSheet(fresh);
            }
          }}
          onToast={onToast}
        />
      )}
    </div>
  );
};
