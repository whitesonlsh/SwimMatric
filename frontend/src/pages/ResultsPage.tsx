import React, { useEffect, useRef, useState } from 'react';
import {
  CheckCircle2,
  Clock,
  Download,
  Keyboard,
  Printer,
  Save,
  Timer,
} from 'lucide-react';
import { api } from '../api';
import { HelpTip } from '../components/HelpTip';
import { Meet } from '../types';
import { clearDraft, loadDraft, saveDraft } from '../utils/drafts';
import { previewFormatTime, previewHandWatches } from '../utils/time';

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
  const [threeWatchMode, setThreeWatchMode] = useState(false);
  const [drafts, setDrafts] = useState<Record<number, any>>({});
  const [hasUnsaved, setHasUnsaved] = useState(false);
  const [saving, setSaving] = useState(false);

  // 2D cell refs: `r${rowIdx}_c${colIdx}`
  const cellRefs = useRef<Record<string, HTMLInputElement | null>>({});

  const draftKeyFor = (evId: number) => `results_${meet.id}_${evId}`;

  const buildDraftsFromSheet = (data: any) => {
    const d: Record<number, any> = {};
    for (const h of data.heats || []) {
      for (const ln of h.lanes || []) {
        const rawStatus = ln.status || 'PENDING';
        let uiStatus = rawStatus;
        if (uiStatus === 'DNS_EXCUSED' || uiStatus === 'DNS_UNEXCUSED') uiStatus = 'DNS';
        if (uiStatus === 'DNF' || uiStatus === 'DQ_IMPERSONATION') uiStatus = 'OTHER';
        d[ln.lane_id] = {
          lane_id: ln.lane_id,
          result_time_str: ln.result_time_str || '',
          orig_result_time_str: ln.result_time_str || '',
          watch1_str: ln.watch1_str || '',
          watch2_str: ln.watch2_str || '',
          watch3_str: ln.watch3_str || '',
          status: uiStatus,
          raw_status: rawStatus,
          remark: ln.dq_reason || (uiStatus === 'OTHER' ? ln.remark : '') || '',
        };
      }
    }
    return d;
  };

  const loadList = async (selectId?: number) => {
    const list = await api.listResultEvents(meet.id);
    setEvList(list);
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
          merged[lid] = { ...merged[lid], ...(v as any), lane_id: lid };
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

  const toggleWatchMode = () => {
    const nextMode = !threeWatchMode;
    // When switching from 3-watch mode to single mode, backfill computed median into empty result_time_str so unsaved watches carry over
    if (!nextMode) {
      setDrafts((prev) => {
        const next: Record<number, any> = { ...prev };
        let changed = false;
        for (const k of Object.keys(next)) {
          const d = next[Number(k)];
          if (d && !d.result_time_str?.trim()) {
            const wp = previewHandWatches(d.watch1_str, d.watch2_str, d.watch3_str);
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
    setThreeWatchMode(nextMode);
  };

  const handleSave = async () => {
    if (!activeEvId || !sheet) return;
    setSaving(true);
    try {
      const payload = Object.values(drafts).map((d: any) => {
        const w1 = d.watch1_str?.trim() || null;
        const w2 = d.watch2_str?.trim() || null;
        const w3 = d.watch3_str?.trim() || null;
        const hasWatches = Boolean(w1 || w2 || w3);
        const directStr = d.result_time_str?.trim() || null;

        let outDirect: string | null = null;
        let outW1: string | null = null;
        let outW2: string | null = null;
        let outW3: string | null = null;

        if (threeWatchMode) {
          if (hasWatches) {
            // Compute from watches
            outDirect = null;
            outW1 = w1;
            outW2 = w2;
            outW3 = w3;
          } else {
            // Preserve previously saved single-mode time on untouched lanes!
            outDirect = directStr;
          }
        } else {
          outDirect = directStr;
          if (!outDirect && hasWatches) {
            outW1 = w1;
            outW2 = w2;
            outW3 = w3;
          } else if (outDirect && outDirect === d.orig_result_time_str && hasWatches) {
            outW1 = w1;
            outW2 = w2;
            outW3 = w3;
          }
        }

        // Preserve exact backend sub-status (e.g. DNS_UNEXCUSED / DQ_IMPERSONATION) unless user changed the UI status bucket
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

        return {
          lane_id: d.lane_id,
          result_time_str: outDirect,
          watch1_str: outW1,
          watch2_str: outW2,
          watch3_str: outW3,
          status: submitStatus,
          dq_reason: d.remark || '',
          remark: d.remark || '',
        };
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
    const maxCols = threeWatchMode ? 4 : 2;
    let r = rowIdx;
    let c = colIdx;
    for (let step = 0; step < flatLanes.length + maxCols + 2; step++) {
      if (r < 0 || r >= flatLanes.length || c < 0 || c >= maxCols) return;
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
            {/* Top Bar */}
            <div className="bg-white rounded-2xl border border-slate-200 p-4 flex flex-wrap items-center justify-between gap-3 sticky top-0 z-20 shadow-xs">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-base font-bold text-slate-800">
                    第 {sheet.event.event_no} 项：{sheet.event.full_name}（{sheet.event.round_type}）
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
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  onClick={toggleWatchMode}
                  className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold cursor-pointer ${
                    threeWatchMode
                      ? 'bg-amber-50 border-amber-300 text-amber-900'
                      : 'border-slate-300 text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  <Timer className="w-3.5 h-3.5" />
                  <span>{threeWatchMode ? '三表取中位模式 (开)' : '单成绩极速模式'}</span>
                  <HelpTip
                    title="单成绩极速模式 vs 三表模式"
                    text={
                      '• 单成绩极速模式：终点裁判已在计时单上核好最终成绩，每道只需敲 1 个时间，录入最快。\n' +
                      '• 三表取中位模式：依次录入该道 3 块手表的读数，系统自动按泳联规则取中间值（2 块表自动取平均）作为最终成绩。'
                    }
                  />
                </button>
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
                          <th className="py-2 px-2 w-12 text-center">道次</th>
                          <th className="py-2 px-2 text-left">姓名 / 代表队</th>
                          {threeWatchMode ? (
                            <>
                              <th className="py-2 px-2 w-24 text-center">表 1</th>
                              <th className="py-2 px-2 w-24 text-center">表 2</th>
                              <th className="py-2 px-2 w-24 text-center">表 3</th>
                              <th className="py-2 px-2 w-24 text-center">中位成绩</th>
                            </>
                          ) : (
                            <th className="py-2 px-2 w-52 text-left">
                              比赛成绩
                              <HelpTip
                                title="成绩录入格式（简输 & 标准均支持）"
                                text={
                                  '• 1 分钟以内（显示为 25.37）：\n' +
                                  '  标准输入 25.37 或 0:25.37；\n' +
                                  '  纯数字简输 2537（免敲小数点）自动转 25.37。\n' +
                                  '• 超过 1 分钟（显示为 1:07.57）：\n' +
                                  '  标准输入 1:07.57 或 1:07:57；\n' +
                                  '  纯数字简输 10757 自动转 1:07.57（6位如 102537 转 10:25.37）。'
                                }
                              />
                            </th>
                          )}
                          <th className="py-2 px-2 text-left">
                            状态标记
                            <HelpTip
                              title="状态标记说明"
                              text={
                                '• 正常完赛：直接录入成绩即可，无需点任何状态。\n' +
                                '• DNS：弃权 / 未出发（不计成绩和名次）。\n' +
                                '• DSQ：犯规取消本项成绩（可填犯规原因）。\n' +
                                '• 其他：点击后会弹出备注输入框，可自由填写 DNF、请假、伤退等任意情况说明。'
                              }
                            />
                          </th>
                          <th className="py-2 px-2 w-20 text-center">名次 / 分</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {h.lanes.map((ln: any) => {
                          const rIdx = laneRowIndex.get(ln.lane_id) ?? 0;
                          const dr = drafts[ln.lane_id] || {};
                          const nonFinish = ['DNS', 'DSQ', 'OTHER'].includes(dr.status);
                          const preview = !nonFinish ? previewFormatTime(dr.result_time_str || '') : { formatted: '', error: '' };
                          const watchesPreview = !nonFinish
                            ? previewHandWatches(dr.watch1_str, dr.watch2_str, dr.watch3_str)
                            : { formatted: '', hasError: false };
                          const noteColIdx = threeWatchMode ? 3 : 1;

                          return (
                            <tr key={ln.lane_id} className={ln.is_exhibition ? 'bg-amber-50/50' : 'hover:bg-slate-50/60'}>
                              <td className="py-2 px-2 text-center font-bold text-sky-800">{ln.lane_no}</td>
                              <td className="py-2 px-2">
                                <div className="font-bold text-slate-900 flex items-center gap-1.5">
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
                              </td>

                              {threeWatchMode ? (
                                <>
                                  {(['watch1_str', 'watch2_str', 'watch3_str'] as const).map((wk, wIdx) => {
                                    const wp = !nonFinish ? previewFormatTime(dr[wk] || '') : { formatted: '', error: '' };
                                    return (
                                      <td key={wk} className="py-2 px-1">
                                        <input
                                          ref={(el) => { cellRefs.current[`r${rIdx}_c${wIdx}`] = el; }}
                                          disabled={nonFinish}
                                          value={dr[wk] || ''}
                                          onChange={(e) => {
                                            const nextVal = e.target.value;
                                            const nextRow = { ...dr, [wk]: nextVal };
                                            const anyWatch = Boolean(
                                              nextRow.watch1_str?.trim() ||
                                                nextRow.watch2_str?.trim() ||
                                                nextRow.watch3_str?.trim()
                                            );
                                            updateDraft(ln.lane_id, {
                                              [wk]: nextVal,
                                              status: anyWatch ? 'OK' : dr.result_time_str?.trim() ? 'OK' : 'PENDING',
                                            });
                                          }}
                                          onKeyDown={(e) => handleCellKeyDown(e, rIdx, wIdx)}
                                          placeholder="2537"
                                          title={wp.error || wp.formatted || ''}
                                          className={`w-full rounded-lg border px-2 py-1.5 text-sm font-mono text-center disabled:bg-slate-100 focus:outline-none focus:ring-2 focus:ring-sky-300 ${
                                            wp.error ? 'border-rose-400 bg-rose-50' : 'border-slate-300'
                                          }`}
                                        />
                                      </td>
                                    );
                                  })}
                                  <td className="py-2 px-2 text-center font-mono font-bold text-sky-800">
                                    {watchesPreview.hasError ? (
                                      <span className="text-xs text-rose-600 font-normal">格式有误</span>
                                    ) : (
                                      watchesPreview.formatted || dr.result_time_str || ln.result_time_str || '-'
                                    )}
                                  </td>
                                </>
                              ) : (
                                <td className="py-2 px-2">
                                  <div className="flex items-center gap-2">
                                    <input
                                      ref={(el) => { cellRefs.current[`r${rIdx}_c0`] = el; }}
                                      disabled={nonFinish}
                                      value={dr.result_time_str || ''}
                                      onChange={(e) =>
                                        updateDraft(ln.lane_id, {
                                          result_time_str: e.target.value,
                                          status: e.target.value.trim() ? 'OK' : 'PENDING',
                                        })
                                      }
                                      onKeyDown={(e) => handleCellKeyDown(e, rIdx, 0)}
                                      placeholder="25.37 / 2537 / 1:07.57"
                                      className={`w-36 rounded-lg border px-2.5 py-1.5 text-sm font-mono focus:outline-none focus:ring-2 focus:ring-sky-300 disabled:bg-slate-100 ${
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

                              <td className="py-2 px-2">
                                <div className="flex flex-wrap items-center gap-1.5">
                                  {STATUS_BUTTONS.map((opt) => {
                                    const active = dr.status === opt.val;
                                    return (
                                      <button
                                        key={opt.val}
                                        type="button"
                                        onClick={() => {
                                          const nextStatus = active ? 'PENDING' : opt.val;
                                          updateDraft(ln.lane_id, {
                                            status: nextStatus,
                                            raw_status: nextStatus,
                                            result_time_str: '',
                                            watch1_str: '',
                                            watch2_str: '',
                                            watch3_str: '',
                                          });
                                          if (nextStatus === 'OTHER') {
                                            setTimeout(() => cellRefs.current[`r${rIdx}_c${noteColIdx}`]?.focus(), 30);
                                          }
                                        }}
                                        className={`px-2.5 py-1 rounded-md border text-xs font-medium transition cursor-pointer ${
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
                                      className="rounded-md border border-amber-300 bg-amber-50/40 px-2 py-1 text-xs w-40 focus:outline-none focus:ring-2 focus:ring-amber-300"
                                    />
                                  )}
                                </div>
                              </td>

                              <td className="py-2 px-2 text-center">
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

            {/* Instant Ranked Bulletin Preview */}
            {sheet.ranked?.length > 0 && (
              <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs">
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center gap-2 font-bold text-slate-800 text-sm">
                    <Clock className="w-4 h-4 text-sky-600" />
                    <span>本项实时正式排名预览（保存后即时刷新）</span>
                  </div>
                  <button
                    onClick={() => onOpenPrint('bulletin', activeEvId)}
                    className="text-xs font-semibold text-emerald-700 hover:underline inline-flex items-center gap-1 cursor-pointer"
                  >
                    <Printer className="w-3.5 h-3.5" /> 直接弹出 A4 打印上墙
                  </button>
                </div>
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b bg-slate-50 text-xs text-slate-600">
                      <th className="py-2 px-2 text-center w-16">名次</th>
                      <th className="py-2 px-2 text-left">姓名</th>
                      <th className="py-2 px-2 text-left">代表队</th>
                      <th className="py-2 px-2 text-center">组名次</th>
                      <th className="py-2 px-2 text-center">成绩</th>
                      <th className="py-2 px-2 text-center">得分</th>
                      <th className="py-2 px-2 text-left">备注</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {sheet.ranked.map((it: any) => (
                      <tr key={it.lane_id} className={it.is_exhibition ? 'bg-amber-50/50' : ''}>
                        <td className="py-1.5 px-2 text-center font-bold">
                          {it.overall_rank ? `${it.overall_rank}${it.is_tied ? '(并)' : ''}` : ''}
                        </td>
                        <td className="py-1.5 px-2 font-semibold">{it.name}</td>
                        <td className="py-1.5 px-2 text-xs text-slate-600">{it.unit_name}</td>
                        <td className="py-1.5 px-2 text-center text-xs">{it.heat_rank || ''}</td>
                        <td className="py-1.5 px-2 text-center font-mono font-bold text-slate-900">
                          {it.result_time_str}
                        </td>
                        <td className="py-1.5 px-2 text-center font-semibold text-emerald-700">
                          {it.points ? it.points : ''}
                        </td>
                        <td className="py-1.5 px-2 text-xs text-slate-600">{it.remark}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        ) : (
          <div className="bg-white rounded-2xl border border-slate-200 p-10 text-center text-slate-400">
            请先在左侧选择一个赛程项目。
          </div>
        )}
      </div>
    </div>
  );
};
