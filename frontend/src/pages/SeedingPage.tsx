import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowLeftRight,
  GitMerge,
  GripVertical,
  Lock,
  Plus,
  Printer,
  RefreshCw,
  Shuffle,
  Trash2,
  Unlock,
  Unlink,
} from 'lucide-react';
import { api } from '../api';
import { HelpTip } from '../components/HelpTip';
import { HeatsEventGroup, LaneItem, Meet } from '../types';
import { PrintMode } from './PrintView';

interface Props {
  meet: Meet;
  onMeetUpdated: () => Promise<void>;
  onOpenPrint: (mode: PrintMode, eventId?: number) => void;
  onToast: (msg: string, type?: 'ok' | 'err') => void;
}

interface DragState {
  laneId: number;
  eventId: number;
  sourceHeatId: number;
  sourceLaneNo: number;
  occ: LaneItem;
  x: number;
  y: number;
}

interface DropTarget {
  heatId: number;
  laneNo: number;
  eventId: number;
}

export const SeedingPage: React.FC<Props> = ({ meet, onMeetUpdated, onOpenPrint, onToast }) => {
  const [laneCount, setLaneCount] = useState(meet.lane_count || 8);
  const [events, setEvents] = useState<HeatsEventGroup[]>([]);
  const [selectedLane, setSelectedLane] = useState<{
    laneId: number;
    eventId: number;
    label: string;
  } | null>(null);
  const [busy, setBusy] = useState(false);

  // Floating drag-and-drop state
  const [dragging, setDragging] = useState<DragState | null>(null);
  const [dropTarget, setDropTarget] = useState<DropTarget | null>(null);
  const suppressClickRef = useRef(false);

  // Combine modal
  const [showCombine, setShowCombine] = useState(false);
  const [combinePrimary, setCombinePrimary] = useState<number>(0);
  const [combineSecondary, setCombineSecondary] = useState<number[]>([]);

  const loadHeats = async () => {
    const res = await api.getHeats(meet.id);
    setLaneCount(res.lane_count);
    setEvents(res.events);
  };

  useEffect(() => {
    loadHeats();
  }, [meet.id]);

  const handleAutoSeed = async (eventIds?: number[]) => {
    setBusy(true);
    try {
      const res = await api.autoSeed(meet.id, {
        event_ids: eventIds || null,
        avoid_same_unit: true,
      });
      await loadHeats();
      await onMeetUpdated();
      onToast(
        `已完成 ${res.seeded_events} 个项目的智能排道` +
          (res.skipped_locked?.length ? `（跳过 ${res.skipped_locked.length} 个已锁定项目）` : '')
      );
    } catch (e: any) {
      onToast(e.message, 'err');
    } finally {
      setBusy(false);
    }
  };

  const executeSwap = async (laneId: number, targetHeatId: number, targetLaneNo: number) => {
    try {
      await api.swapLane(meet.id, laneId, targetHeatId, targetLaneNo);
      await loadHeats();
      onToast('道次调整已保存');
    } catch (e: any) {
      onToast(e.message, 'err');
    }
  };

  // Smooth pointer drag-and-drop: press on swimmer, move > 5px -> floating card follows cursor!
  const handleCellPointerDown = (
    e: React.PointerEvent,
    heatId: number,
    laneNo: number,
    eventId: number,
    locked: boolean,
    occ: LaneItem | undefined
  ) => {
    if (e.button !== 0 || !occ || locked) return;

    const startX = e.clientX;
    const startY = e.clientY;
    let isDragActive = false;
    let currentTarget: DropTarget | null = null;

    const findTarget = (cx: number, cy: number): DropTarget | null => {
      const els = document.elementsFromPoint(cx, cy);
      for (const el of els) {
        const cell = (el as HTMLElement).closest?.('[data-heat-id][data-lane-no][data-event-id]') as HTMLElement | null;
        if (cell) {
          const tHeat = Number(cell.dataset.heatId);
          const tLane = Number(cell.dataset.laneNo);
          const tEvent = Number(cell.dataset.eventId);
          // Only allow dropping within the same event table
          if (tEvent === eventId) {
            return { heatId: tHeat, laneNo: tLane, eventId: tEvent };
          }
          return null;
        }
      }
      return null;
    };

    const onMove = (ev: PointerEvent) => {
      const dist = Math.hypot(ev.clientX - startX, ev.clientY - startY);
      if (!isDragActive && dist >= 5) {
        isDragActive = true;
        suppressClickRef.current = true;
        setSelectedLane(null);
      }
      if (!isDragActive) return;

      ev.preventDefault();
      // Gentle viewport auto-scroll when dragging near top/bottom edge
      if (ev.clientY < 70) window.scrollBy(0, -10);
      else if (ev.clientY > window.innerHeight - 70) window.scrollBy(0, 10);

      setDragging({
        laneId: occ.lane_id,
        eventId,
        sourceHeatId: heatId,
        sourceLaneNo: laneNo,
        occ,
        x: ev.clientX,
        y: ev.clientY,
      });

      const tgt = findTarget(ev.clientX, ev.clientY);
      currentTarget = tgt;
      setDropTarget(tgt);
    };

    const cleanup = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onCancel);
      setDragging(null);
      setDropTarget(null);
      setTimeout(() => {
        suppressClickRef.current = false;
      }, 60);
    };

    const onUp = () => {
      const shouldDrop =
        isDragActive &&
        currentTarget &&
        !(currentTarget.heatId === heatId && currentTarget.laneNo === laneNo);
      const targetToCommit = currentTarget;
      cleanup();
      if (shouldDrop && targetToCommit) {
        executeSwap(occ.lane_id, targetToCommit.heatId, targetToCommit.laneNo);
      }
    };

    const onCancel = () => {
      cleanup();
    };

    window.addEventListener('pointermove', onMove, { passive: false });
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onCancel);
  };

  // Keep click-to-select fallback for quick clicks or touchpads
  const handleCellClick = async (
    heatId: number,
    laneNo: number,
    eventId: number,
    locked: boolean,
    occupant: LaneItem | undefined
  ) => {
    if (suppressClickRef.current) return;
    if (locked) {
      if (occupant || selectedLane) {
        onToast('该项目排道已锁定，请先点击右上角「已锁定」解锁后再调道', 'err');
      }
      return;
    }
    if (!selectedLane) {
      if (!occupant) return;
      setSelectedLane({ laneId: occupant.lane_id, eventId, label: `${occupant.name} (${occupant.unit_short_name})` });
      return;
    }
    if (occupant && occupant.lane_id === selectedLane.laneId) {
      setSelectedLane(null);
      return;
    }
    if (selectedLane.eventId !== eventId) {
      onToast('仅支持在同一项目内调整泳道或组次', 'err');
      return;
    }
    const srcId = selectedLane.laneId;
    setSelectedLane(null);
    await executeSwap(srcId, heatId, laneNo);
  };

  const handleCombineSubmit = async () => {
    if (!combinePrimary || combineSecondary.length === 0) {
      onToast('请选择主项目和至少 1 个并组项目', 'err');
      return;
    }
    try {
      const res = await api.combineEvents(meet.id, combinePrimary, combineSecondary);
      setShowCombine(false);
      setCombineSecondary([]);
      await loadHeats();
      await onMeetUpdated();
      onToast(`并组完成：${res.combined_label}（共 ${res.heats} 组，出成绩时仍各自独立排名）`);
    } catch (e: any) {
      onToast(e.message, 'err');
    }
  };

  const laneNumbers = Array.from({ length: laneCount }, (_, i) => i + 1);
  const activeEvents = events.filter((e) => e.status !== 'cancelled');

  return (
    <div className={`space-y-4 ${dragging ? 'select-none cursor-grabbing' : ''}`}>
      {/* Toolbar */}
      <div className="bg-white rounded-2xl border border-slate-200 p-4 flex flex-wrap items-center justify-between gap-3 sticky top-0 z-20 shadow-xs">
        <div>
          <h2 className="font-bold text-slate-800 text-base inline-flex items-center">
            分组排道
            <HelpTip
              title="排道规则与调道说明"
              text={
                '1. 自动排道：遵循泳联中心向外排道（8道：4-5-3-6-2-7-1-8）与同单位避让原则；\n' +
                '2. 测试组排在项目最后一组的紧邻高编号边道（如 7、8 道或 6、7、8 道）；\n' +
                '3. 手工调道：拖动选手卡片至目标泳道松开即可互换或移入空道（也支持单击选择）。'
              }
            />
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">拖动选手卡片可调整道次</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {selectedLane && (
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-sky-100 text-sky-900 text-xs font-semibold">
              <ArrowLeftRight className="w-3.5 h-3.5" />
              <span>已选中：{selectedLane.label} — 请点击目标泳道</span>
              <button onClick={() => setSelectedLane(null)} className="underline ml-1 cursor-pointer">取消</button>
            </div>
          )}
          <button
            onClick={() => {
              const unlocked = activeEvents.filter((e) => !e.heats_locked && !e.combined_with_event_id);
              setCombinePrimary(unlocked[0]?.id || 0);
              setCombineSecondary([]);
              setShowCombine(true);
            }}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 hover:bg-slate-50 text-slate-700 text-sm font-medium px-3.5 py-2 cursor-pointer"
          >
            <GitMerge className="w-4 h-4 text-indigo-600" />
            <span>并组比赛</span>
            <HelpTip
              text="将人数较少的 2 个或多个项目合在同一组同池比赛以节省赛程时间；录入成绩与计算名次积分时仍各自独立排名，互不影响。"
              className="text-slate-400 hover:text-indigo-600"
            />
          </button>
          <button
            onClick={() => handleAutoSeed()}
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-xl bg-sky-600 hover:bg-sky-700 text-white text-sm font-semibold px-4 py-2 shadow-xs cursor-pointer disabled:opacity-50"
          >
            <Shuffle className="w-4 h-4" />
            {busy ? '排道中...' : '全赛程自动排道'}
          </button>
        </div>
      </div>

      {/* Event Heat Grids */}
      <div className="space-y-4">
        {activeEvents.map((ev) => {
          if (ev.combined_with_event_id) {
            const primary = events.find((x) => x.id === ev.combined_with_event_id);
            return (
              <div key={ev.id} className="bg-indigo-50/70 rounded-xl border border-indigo-200 px-4 py-3 flex items-center justify-between text-sm">
                <span className="text-indigo-900">
                  <b>{ev.event_no}. {ev.full_name}</b> 已与「{primary?.event_no}. {primary?.full_name}」并组同游（成绩仍独立排名）
                </span>
                <button
                  disabled={Boolean(primary?.heats_locked || ev.heats_locked)}
                  onClick={async () => {
                    try {
                      await api.uncombineEvent(meet.id, ev.id);
                      await loadHeats();
                      onToast('已拆分并组并重新独立排道');
                    } catch (err: any) {
                      onToast(err.message, 'err');
                    }
                  }}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-700 hover:underline cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  <Unlink className="w-3.5 h-3.5" /> 解除并组
                </button>
              </div>
            );
          }

          return (
            <div key={ev.id} className="bg-white rounded-2xl border border-slate-200 overflow-hidden shadow-xs">
              <div className="px-4 py-3 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <span className="inline-flex items-center justify-center w-6 h-6 rounded-full bg-sky-600 text-white text-xs font-bold">
                    {ev.event_no}
                  </span>
                  <span className="font-bold text-slate-800">
                    {ev.heats[0]?.is_combined && ev.heats[0].combined_label
                      ? ev.heats[0].combined_label
                      : `${ev.full_name} (${ev.round_type})`}
                  </span>
                  <span className="text-xs text-slate-500">
                    正式 {ev.official_count}{ev.is_relay ? '队' : '人'}
                    {ev.exhibition_count > 0 && (
                      <span className="text-amber-700 font-semibold ml-1">
                        + 测试 {ev.exhibition_count}{ev.is_relay ? '队' : '人'}
                      </span>
                    )}
                    {' · '}共 {ev.heats.length} 组
                  </span>
                </div>

                <div className="flex items-center gap-1.5">
                  {ev.heats[0]?.is_combined && (
                    <button
                      disabled={ev.heats_locked}
                      onClick={async () => {
                        try {
                          await api.uncombineEvent(meet.id, ev.id);
                          await loadHeats();
                          onToast('已解除并组');
                        } catch (err: any) {
                          onToast(err.message, 'err');
                        }
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-100 text-indigo-800 text-xs font-medium cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                    >
                      <Unlink className="w-3 h-3" /> 拆分并组
                    </button>
                  )}
                  {ev.heats.length > 0 && (
                    <button
                      onClick={() => onOpenPrint('timingsheet', ev.id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-xs font-medium text-emerald-800 cursor-pointer"
                      title="单独打印本项目的游泳成绩记录表"
                    >
                      <Printer className="w-3 h-3" /> 记录表
                    </button>
                  )}
                  <button
                    disabled={ev.heats_locked}
                    onClick={async () => {
                      try {
                        await api.addHeat(meet.id, ev.id);
                        await loadHeats();
                      } catch (err: any) {
                        onToast(err.message, 'err');
                      }
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-xs text-slate-700 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
                  >
                    <Plus className="w-3 h-3" /> 加一组
                  </button>
                  <button
                    onClick={() => handleAutoSeed([ev.id])}
                    disabled={ev.heats_locked}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-xs text-slate-700 disabled:opacity-40 cursor-pointer"
                  >
                    <RefreshCw className="w-3 h-3" /> 重排本项
                  </button>
                  <button
                    onClick={async () => {
                      await api.updateEvent(meet.id, ev.id, { heats_locked: !ev.heats_locked });
                      await loadHeats();
                    }}
                    className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium cursor-pointer ${
                      ev.heats_locked
                        ? 'bg-amber-100 text-amber-900 border border-amber-300'
                        : 'border border-slate-300 bg-white text-slate-600'
                    }`}
                  >
                    {ev.heats_locked ? <Lock className="w-3 h-3" /> : <Unlock className="w-3 h-3" />}
                    {ev.heats_locked ? '已锁定' : '锁定'}
                  </button>
                </div>
              </div>

              {ev.heats.length === 0 ? (
                <div className="p-6 text-center text-xs text-slate-400">
                  尚未排道（点击「重排本项」或顶部「一键全赛程自动排道」生成）。
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs table-fixed">
                    <thead>
                      <tr className="border-b bg-slate-50/70 text-slate-600">
                        <th className="py-2 px-2 w-16 text-center">组次</th>
                        {laneNumbers.map((ln) => (
                          <th key={ln} className="py-2 px-1 text-center font-semibold">
                            第{ln}道
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {ev.heats.map((h) => {
                        const laneMap = new Map(h.lanes.map((x) => [x.lane_no, x]));
                        return (
                          <tr key={h.id}>
                            <td className="py-2 px-2 text-center font-bold text-slate-700 bg-slate-50/50">
                              <div>第{h.heat_no}组</div>
                              {h.lanes.length === 0 && !ev.heats_locked && (
                                <button
                                  onClick={async () => {
                                    try {
                                      await api.deleteHeat(meet.id, h.id);
                                      await loadHeats();
                                    } catch (err: any) {
                                      onToast(err.message, 'err');
                                    }
                                  }}
                                  className="text-rose-500 hover:text-rose-700 mt-1 cursor-pointer"
                                  title="删除空组"
                                >
                                  <Trash2 className="w-3 h-3 inline" />
                                </button>
                              )}
                            </td>
                            {laneNumbers.map((ln) => {
                              const occ = laneMap.get(ln);
                              const isSel = occ && selectedLane?.laneId === occ.lane_id;
                              const isSource =
                                dragging && dragging.sourceHeatId === h.id && dragging.sourceLaneNo === ln;
                              const isDropHover =
                                dragging &&
                                !isSource &&
                                dropTarget?.heatId === h.id &&
                                dropTarget?.laneNo === ln;
                              const isSameEventWhileDragging = dragging && dragging.eventId === ev.id;

                              return (
                                <td
                                  key={ln}
                                  data-heat-id={h.id}
                                  data-lane-no={ln}
                                  data-event-id={ev.id}
                                  onPointerDown={(e) => handleCellPointerDown(e, h.id, ln, ev.id, ev.heats_locked, occ)}
                                  onClick={() => handleCellClick(h.id, ln, ev.id, ev.heats_locked, occ)}
                                  className={`p-1.5 border-l border-slate-100 text-center align-middle transition relative select-none ${
                                    isSource
                                      ? 'bg-sky-50/60 opacity-40 ring-2 ring-inset ring-sky-400 ring-dashed'
                                      : isDropHover
                                      ? 'bg-emerald-100 ring-2 ring-inset ring-emerald-500 scale-[1.01]'
                                      : isSel
                                      ? 'bg-sky-200 ring-2 ring-inset ring-sky-600'
                                      : occ?.is_exhibition
                                      ? `bg-amber-50 ${ev.heats_locked ? '' : 'hover:bg-amber-100/80 cursor-grab'}`
                                      : occ
                                      ? `${ev.heats_locked ? '' : 'hover:bg-sky-50 cursor-grab'}`
                                      : !ev.heats_locked && (isSameEventWhileDragging || selectedLane?.eventId === ev.id)
                                      ? 'bg-emerald-50/30 hover:bg-emerald-100/60 cursor-pointer'
                                      : 'bg-slate-50/20'
                                  }`}
                                >
                                  {occ ? (
                                    <div className="space-y-0.5">
                                      <div className="font-bold text-slate-900 truncate flex items-center justify-center gap-0.5" title={occ.name}>
                                        {!ev.heats_locked && <GripVertical className="w-3 h-3 text-slate-300 shrink-0" />}
                                        <span className="truncate">{occ.name}</span>
                                      </div>
                                      <div className="text-[11px] text-slate-500 truncate" title={occ.unit_name}>
                                        {meet.config.use_short_unit_name_in_heats ? occ.unit_short_name : occ.unit_name}
                                      </div>
                                      {occ.is_exhibition && (
                                        <span className="inline-block text-[10px] px-1.5 py-0.2 rounded bg-amber-200 text-amber-900 font-semibold">
                                          测试
                                        </span>
                                      )}
                                      {h.is_combined && (
                                        <div className="text-[10px] text-indigo-700 font-medium truncate">
                                          [{occ.event_short}]
                                        </div>
                                      )}
                                      {isDropHover && (
                                        <div className="text-[10px] font-bold text-emerald-700">松开交换</div>
                                      )}
                                    </div>
                                  ) : (
                                    <span className={`text-[11px] ${isDropHover ? 'text-emerald-700 font-bold' : 'text-slate-300'}`}>
                                      {isDropHover ? '松开移入' : selectedLane?.eventId === ev.id ? '移至此道' : '—'}
                                    </span>
                                  )}
                                </td>
                              );
                            })}
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Floating Card Following Cursor While Dragging */}
      {dragging && (
        <div
          style={{
            position: 'fixed',
            left: dragging.x,
            top: dragging.y,
            transform: 'translate(-50%, -50%) scale(1.04)',
          }}
          className={`z-[9998] pointer-events-none rounded-xl px-3.5 py-2.5 min-w-[125px] max-w-[180px] text-center shadow-2xl ring-2 ring-sky-500 ${
            dragging.occ.is_exhibition ? 'bg-amber-50' : 'bg-white'
          }`}
        >
          <div className="font-bold text-xs text-slate-900 flex items-center justify-center gap-1 truncate">
            <GripVertical className="w-3.5 h-3.5 text-sky-500 shrink-0" />
            <span className="truncate">{dragging.occ.name}</span>
          </div>
          <div className="text-[11px] text-slate-500 truncate mt-0.5">
            {meet.config.use_short_unit_name_in_heats ? dragging.occ.unit_short_name : dragging.occ.unit_name}
          </div>
          {dragging.occ.is_exhibition && (
            <span className="inline-block mt-1 text-[10px] px-1.5 py-0.2 rounded bg-amber-200 text-amber-900 font-semibold">
              测试
            </span>
          )}
        </div>
      )}

      {/* Combine Modal */}
      {showCombine && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-xl space-y-4">
            <h3 className="text-lg font-bold text-slate-800">并组比赛设置</h3>
            <p className="text-xs text-slate-500">
              将人数较少的项目合并至同一泳池组次同游以节省时间；成绩录入和名次积分仍严格按各自项目独立计算。
            </p>
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">选择主项目</label>
              <select
                value={combinePrimary}
                onChange={(e) => setCombinePrimary(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              >
                {activeEvents
                  .filter((e) => !e.heats_locked)
                  .map((e) => (
                    <option key={e.id} value={e.id}>
                      {e.event_no}. {e.full_name} ({e.official_count + e.exhibition_count}人/队)
                    </option>
                  ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">勾选要并入的项目（可多选，已锁定项目需先解锁）</label>
              <div className="max-h-52 overflow-y-auto border rounded-xl p-2 space-y-1">
                {activeEvents
                  .filter((e) => e.id !== combinePrimary && !e.heats_locked)
                  .map((e) => {
                    const checked = combineSecondary.includes(e.id);
                    return (
                      <label key={e.id} className="flex items-center gap-2 p-1.5 hover:bg-slate-50 rounded cursor-pointer text-xs">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(ev) => {
                            setCombineSecondary(
                              ev.target.checked
                                ? [...combineSecondary, e.id]
                                : combineSecondary.filter((x) => x !== e.id)
                            );
                          }}
                        />
                        <span>
                          {e.event_no}. {e.full_name}（{e.official_count + e.exhibition_count}{e.is_relay ? '队' : '人'}）
                        </span>
                      </label>
                    );
                  })}
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button onClick={() => setShowCombine(false)} className="px-4 py-2 rounded-lg border border-slate-300 text-sm cursor-pointer">
                取消
              </button>
              <button onClick={handleCombineSubmit} className="px-4 py-2 rounded-lg bg-indigo-600 text-white text-sm font-semibold hover:bg-indigo-700 cursor-pointer">
                确认并组
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
