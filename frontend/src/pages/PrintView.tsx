import React, { useEffect, useState } from 'react';
import { ArrowLeft, Printer } from 'lucide-react';
import { api } from '../api';
import { PaginatedProgram } from '../components/PaginatedProgram';
import { CertificateLayout } from '../types';
import { loadDraft } from '../utils/drafts';

export type PrintMode =
  | 'program'
  | 'results_book'
  | 'bulletin'
  | 'callsheet'
  | 'timingsheet'
  | 'standings'
  | 'cert_full'
  | 'cert_overlay';

interface Props {
  meetId: number;
  mode: PrintMode;
  eventId?: number;
  scope?: string;
  maxRank?: number;
  onClose: () => void;
}

function shortSessionTag(sessionLabel: string): string {
  if (!sessionLabel) return '';
  const m = sessionLabel.trim().match(/^(第\d+场|第[一二三四五六七八九十]+场)/);
  return m ? m[1] : sessionLabel.split('（')[0].trim();
}

function splitCoverTitle(name: string): string[] {
  const s = (name || '').trim();
  if (s.length > 14) {
    for (const suffix of ['游泳挑战赛', '游泳锦标赛', '游泳运动会', '游泳比赛', '水上运动会', '水运会']) {
      if (s.endsWith(suffix) && s.length > suffix.length + 2) {
        let line1 = s.slice(0, -suffix.length).trim();
        if (/^\d{4}年/.test(line1)) {
          line1 = `${line1.slice(0, 4)} ${line1.slice(4)}`;
        }
        return [line1, suffix];
      }
    }
  }
  return [s];
}

/**
 * Reference-aligned (FINA / Singolym style) event results table & metadata header,
 * shared cleanly by 《单项成绩公告单》 and 《比赛成绩册》.
 * Strictly omits 组排名, strips date/time from session label, and hides disabled optional columns.
 */
const ReferenceEventResultTable: React.FC<{
  er: any;
  poolTag: string;
  useShortUnit: boolean;
  compact?: boolean;
}> = ({ er, poolTag, useShortUnit, compact = false }) => {
  const showRt = Boolean(er.enable_rt);
  const splitDists: number[] = er.enable_splits && Array.isArray(er.split_distances) ? er.split_distances : [];
  const showSplits = splitDists.length > 0;
  const showBehind = Boolean(er.show_behind);
  const showPoints = Boolean(er.has_points);
  const showRemarks = Boolean(er.has_remarks);
  const sessionShort = er.session_short || shortSessionTag(er.session_label || '');
  const leftTop = [sessionShort, `第${er.event_no}项`].filter(Boolean).join('，');
  const textCls = compact || splitDists.length >= 4 ? 'text-[8.5pt]' : 'text-[9.5pt]';

  return (
    <div>
      {/* 2-row Reference Header: Left (第X场, 第Y项 / 项目名), Center (赛次), Right (日期 / 场馆) */}
      <div className={`${compact ? 'text-[8.5pt]' : 'text-[9.5pt]'} text-black mb-1.5 space-y-0.5`}>
        <div className="flex items-baseline justify-between">
          <span className="font-semibold">{leftTop}</span>
          <span className="font-mono">{er.session_date || ''}</span>
        </div>
        <div className="grid grid-cols-3 items-baseline">
          <span className="font-bold">{er.full_name}</span>
          <span className="text-center font-semibold">{er.round_type}</span>
          <span className="text-right">
            {er.venue || ''}
            {poolTag}
          </span>
        </div>
      </div>

      <table className={`fina-table ${textCls}`}>
        <thead>
          <tr>
            <th className="py-1.5 px-1.5 text-center w-10">名次</th>
            <th className="py-1.5 px-1.5 text-center w-12">组/道</th>
            <th className="py-1.5 px-1.5 text-left">单位</th>
            <th className="py-1.5 px-1.5 text-left">运动员</th>
            {showRt && <th className="py-1.5 px-1.5 text-center w-12">R.T.</th>}
            {showSplits &&
              splitDists.map((d) => (
                <th key={d} className="py-1.5 px-1 text-center font-mono">
                  {d}M
                </th>
              ))}
            <th className="py-1.5 px-1.5 text-center w-16">成绩</th>
            {showBehind && <th className="py-1.5 px-1.5 text-center w-12">落后</th>}
            {showPoints && <th className="py-1.5 px-1.5 text-center w-10">得分</th>}
            {showRemarks && <th className="py-1.5 px-1.5 text-left">备注</th>}
          </tr>
        </thead>
        <tbody>
          {(er.items || []).map((it: any) => {
            const spByDist = new Map<number, any>((it.splits || []).map((s: any) => [Number(s.distance), s]));
            const unitCell = it.is_relay_team
              ? it.name || it.unit_name
              : useShortUnit
              ? it.unit_short_name || it.unit_name
              : it.unit_name;
            const athleteCell = it.is_relay_team
              ? (it.relay_members || []).map((m: any) => m.name).join('、')
              : it.name;
            return (
              <tr key={it.lane_id}>
                <td className="py-1.5 px-1.5 text-center font-bold align-top">
                  {it.overall_rank ? `${it.overall_rank}${it.is_tied ? '(并)' : ''}` : ''}
                </td>
                <td className="py-1.5 px-1.5 text-center font-mono align-top">
                  {it.heat_no ? `${it.heat_no}/${it.lane_no}` : ''}
                </td>
                <td className="py-1.5 px-1.5 text-left align-top">{unitCell}</td>
                <td className="py-1.5 px-1.5 text-left font-semibold align-top">{athleteCell}</td>
                {showRt && (
                  <td className="py-1.5 px-1.5 text-center font-mono align-top">
                    {it.reaction_time_str || ''}
                  </td>
                )}
                {showSplits &&
                  splitDists.map((d) => {
                    const sp = spByDist.get(d);
                    return (
                      <td key={d} className="py-1 px-1 text-center font-mono leading-tight align-top">
                        {sp ? (
                          <>
                            <div>{sp.cum_str}</div>
                            {sp.lap_str && <div className="text-[7.5pt] text-neutral-700">({sp.lap_str})</div>}
                          </>
                        ) : null}
                      </td>
                    );
                  })}
                <td className="py-1.5 px-1.5 text-center font-mono font-bold align-top">
                  {it.result_time_str}
                </td>
                {showBehind && (
                  <td className="py-1.5 px-1.5 text-center font-mono align-top">
                    {it.behind_str || ''}
                  </td>
                )}
                {showPoints && (
                  <td className="py-1.5 px-1.5 text-center align-top">{it.points ? it.points : ''}</td>
                )}
                {showRemarks && (
                  <td className="py-1.5 px-1.5 text-left align-top">{it.remark}</td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};

/**
 * Wraps flowing multi-page monochrome content in a table-head/foot spacer so that with
 * `@page { margin: 0; }` (which completely suppresses browser URL/date/title chrome),
 * EVERY printed page still has crisp 13mm top/bottom margins.
 */
const FlowingPrintSheet: React.FC<{
  children: React.ReactNode;
  pageBreakAfter?: boolean;
}> = ({ children, pageBreakAfter = false }) => (
  <div
    className={`bg-white text-black mx-auto max-w-[210mm] px-[14mm] py-6 print:p-0 shadow-md print:shadow-none mb-6 print:mb-0 ${
      pageBreakAfter ? 'print-page-break' : ''
    }`}
  >
    <table className="w-full border-collapse">
      <thead>
        <tr>
          <td className="hidden print:table-cell h-[13mm]" />
        </tr>
      </thead>
      <tbody>
        <tr>
          <td className="print:px-[14mm]">{children}</td>
        </tr>
      </tbody>
      <tfoot>
        <tr>
          <td className="hidden print:table-cell h-[13mm]" />
        </tr>
      </tfoot>
    </table>
  </div>
);

export const PrintView: React.FC<Props> = ({
  meetId,
  mode,
  eventId,
  scope = 'all',
  maxRank = 8,
  onClose,
}) => {
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    api.getPrintData(meetId, mode === 'bulletin' ? eventId : undefined, maxRank).then(setData);
  }, [meetId, mode, eventId, maxRank]);

  // Dynamically set document.title so Chrome "Save as PDF" proposes the exact content filename!
  useEffect(() => {
    if (!data) return;
    const prevTitle = document.title;
    const mName = data.meet.name;
    let smartTitle = mName;
    if (mode === 'bulletin') {
      if (eventId && data.event_results?.[0]) {
        const er = data.event_results[0];
        const sTag = shortSessionTag(er.session_label || data.meet.session_label || '');
        smartTitle = `${mName}-${sTag ? sTag + '-' : ''}第${er.event_no}项-${er.full_name}-成绩公告单`;
      } else {
        smartTitle = `${mName}-全部项目成绩公告单`;
      }
    } else if (mode === 'program') {
      smartTitle = `${mName}-秩序册`;
    } else if (mode === 'results_book') {
      smartTitle = `${mName}-比赛成绩册`;
    } else if (mode === 'callsheet') {
      smartTitle = `${mName}-检录单`;
    } else if (mode === 'timingsheet') {
      if (eventId) {
        const ev = (data.heats?.events || []).find((e: any) => e.id === eventId);
        if (ev) {
          const sTag = shortSessionTag(ev.session_label || data.meet.session_label || '');
          smartTitle = `${mName}-${sTag ? sTag + '-' : ''}第${ev.event_no}项-${ev.full_name}-游泳成绩记录表`;
        } else {
          smartTitle = `${mName}-游泳成绩记录表`;
        }
      } else {
        smartTitle = `${mName}-游泳成绩记录表`;
      }
    } else if (mode === 'standings') {
      smartTitle = `${mName}-团体总分与奖牌公告`;
    } else if (mode === 'cert_full' || mode === 'cert_overlay') {
      const scopeCn: Record<string, string> = { all: '全部', team: '团体', individual: '个人', relay: '接力' };
      const modeCn = mode === 'cert_overlay' ? '套打版' : '完整版';
      smartTitle = `${mName}-奖状-${scopeCn[scope] || '全部'}前${maxRank}名-${modeCn}`;
    }
    document.title = smartTitle;
    return () => {
      document.title = prevTitle;
    };
  }, [data, mode, eventId, scope, maxRank]);

  const isLandscape = mode === 'cert_full' || mode === 'cert_overlay' || mode === 'timingsheet';

  if (!data) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-100 text-slate-600">
        正在准备 A4 打印排版视图...
      </div>
    );
  }

  const meet = data.meet;
  const laneCount = meet.lane_count || 8;
  const lanesArr = Array.from({ length: laneCount }, (_, i) => i + 1);
  const poolTag = meet.pool_length === 25 ? '（25米短池）' : '';
  const useShortUnit = Boolean(meet.config?.use_short_unit_name_in_heats);
  const admission = meet.config?.admission_count || 8;

  const buildCertRecords = () => {
    const aw = data.awards;
    const out: any[] = [];
    if (scope === 'all' || scope === 'team') {
      out.push(...aw.team_awards.filter((x: any) => x.rank <= maxRank));
    }
    if (scope === 'all' || scope === 'individual') {
      out.push(...aw.individual_awards.filter((x: any) => x.rank <= maxRank));
    }
    if (scope === 'all' || scope === 'relay') {
      out.push(...aw.relay_awards.filter((x: any) => x.rank <= maxRank));
    }
    return out;
  };

  // Group active heats events by session_label
  const activeHeatEvents: any[] = (data.heats?.events || []).filter((e: any) => e.status !== 'cancelled');
  const sessionGroups: Array<{ label: string; events: any[] }> = [];
  for (const ev of activeHeatEvents) {
    const sl = ev.session_label || '';
    if (sessionGroups.length === 0 || sessionGroups[sessionGroups.length - 1].label !== sl) {
      sessionGroups.push({ label: sl, events: [ev] });
    } else {
      sessionGroups[sessionGroups.length - 1].events.push(ev);
    }
  }

  const coverTitleLines = splitCoverTitle(meet.name);
  const coverMetaLines = [
    meet.organizer && `主办单位：${meet.organizer}`,
    meet.undertaker && `承办单位：${meet.undertaker}`,
    meet.co_organizer && `协办单位：${meet.co_organizer}`,
    (meet.date_display || meet.start_date) && `竞赛时间：${meet.date_display || meet.start_date}`,
    meet.venue && `竞赛地点：${meet.venue}${poolTag}`,
  ].filter(Boolean) as string[];

  return (
    <div className="min-h-screen bg-slate-200 pb-12 print:min-h-0 print:bg-white print:pb-0">
      {/* margin: 0 suppresses ALL browser header/footer chrome (URL, title, date, page X/Y) */}
      <style>{`@page { size: A4 ${isLandscape ? 'landscape' : 'portrait'}; margin: 0; }`}</style>

      {/* Top Non-Print Toolbar */}
      <div className="no-print sticky top-0 z-50 bg-slate-900 text-white px-6 py-3 flex items-center justify-between shadow-lg">
        <button
          onClick={onClose}
          className="inline-flex items-center gap-2 text-sm text-slate-200 hover:text-white cursor-pointer"
        >
          <ArrowLeft className="w-4 h-4" /> 返回工作台
        </button>
        <div className="text-sm font-medium text-sky-200">打印预览</div>
        <button
          onClick={() => window.print()}
          className="inline-flex items-center gap-2 rounded-lg bg-emerald-500 hover:bg-emerald-600 text-white text-sm font-bold px-5 py-2 shadow cursor-pointer"
        >
          <Printer className="w-4 h-4" /> 立即打印 / 导出 PDF
        </button>
      </div>

      {/* PRINT CONTENT */}
      <div className="mx-auto mt-6 print:mt-0">
        {/* ======================== 0. FULL 秩序册 (Paginated A4 PDF with TOC & Page Numbers) ======================== */}
        {mode === 'program' && (
          <PaginatedProgram
            data={data}
            meet={meet}
            lanesArr={lanesArr}
            poolTag={poolTag}
            useShortUnit={useShortUnit}
            admission={admission}
            sessionGroups={sessionGroups}
            coverTitleLines={coverTitleLines}
            coverMetaLines={coverMetaLines}
          />
        )}

        {/* ======================== 1. A4 SINGLE / ALL EVENT BULLETINS (Monochrome, Reference-aligned) ======================== */}
        {mode === 'bulletin' &&
          data.event_results
            .filter((er: any) => eventId || er.items?.some((it: any) => it.status !== 'PENDING'))
            .map((er: any, idx: number, arr: any[]) => (
              <FlowingPrintSheet key={er.event_id} pageBreakAfter={idx < arr.length - 1}>
                <div className="text-center pb-2 mb-2">
                  <div className="text-[12pt] font-bold text-black">{meet.name}</div>
                  <div className="text-[16pt] font-bold tracking-[0.2em] text-black mt-0.5">汇总成绩公告</div>
                </div>

                <ReferenceEventResultTable er={er} poolTag={poolTag} useShortUnit={useShortUnit} />

                <div className="mt-5 border border-black px-3 py-2 text-[8.5pt] text-black space-y-1">
                  <div className="font-bold">注释：</div>
                  <div className="flex flex-wrap gap-x-6 gap-y-0.5">
                    {er.enable_rt && <span>R.T.-出发时间</span>}
                    <span>DNS-弃权</span>
                    <span>DSQ-犯规</span>
                  </div>
                </div>

                <div className="mt-4 flex justify-between text-[8.5pt] text-black">
                  <span>记录员：__________________</span>
                  <span>总裁判长审核签字：__________________</span>
                  <span>公告时间：____________</span>
                </div>
              </FlowingPrintSheet>
            ))}

        {/* ======================== 2. CALL SHEETS (检录单, Monochrome) ======================== */}
        {mode === 'callsheet' &&
          activeHeatEvents
            .filter((e: any) => !e.combined_with_event_id && e.heats.length > 0)
            .map((ev: any, idx: number, arr: any[]) => (
              <FlowingPrintSheet key={ev.id} pageBreakAfter={idx < arr.length - 1}>
                <div className="text-center mb-3">
                  <div className="text-sm font-bold text-black">{meet.name} — 检录单</div>
                  <div className="text-lg font-bold text-black mt-0.5">
                    {ev.heats[0]?.is_combined && ev.heats[0].combined_label
                      ? ev.heats[0].combined_label
                      : `第 ${ev.event_no} 项：${ev.full_name}（${ev.round_type}）`}
                    <span className="text-sm font-normal ml-2">共 {ev.heats.length} 组</span>
                  </div>
                </div>
                {ev.heats.map((h: any) => {
                  const lmap = new Map<number, any>(h.lanes.map((x: any) => [x.lane_no, x]));
                  return (
                    <div key={h.id} className="mb-4 print-avoid-break">
                      <div className="font-bold text-xs text-black mb-1">第 {h.heat_no} 组</div>
                      <table className="bw-table text-xs">
                        <thead>
                          <tr>
                            <th className="py-1 px-2 w-12 text-center">泳道</th>
                            <th className="py-1 px-2 w-28 text-center">姓名 / 接力队</th>
                            <th className="py-1 px-2 text-center">学号 / 队员</th>
                            <th className="py-1 px-2 text-center">代表队</th>
                            <th className="py-1 px-2 w-40 text-center">检录状态</th>
                            <th className="py-1 px-2 w-16 text-center">备注</th>
                          </tr>
                        </thead>
                        <tbody>
                          {lanesArr.map((ln) => {
                            const o = lmap.get(ln);
                            return (
                              <tr key={ln}>
                                <td className="py-1.5 text-center font-bold">{ln}道</td>
                                <td className="py-1.5 px-2 font-bold text-center">{o?.name || ''}</td>
                                <td className="py-1.5 px-2 text-center font-mono text-[11px]">
                                  {o
                                    ? o.is_relay_team
                                      ? o.relay_members?.length > 0
                                        ? o.relay_members.map((m: any) => m.name).join('、')
                                        : '1棒____ 2棒____ 3棒____ 4棒____'
                                      : o.student_id
                                    : ''}
                                </td>
                                <td className="py-1.5 px-2 text-center">{o?.unit_name || ''}</td>
                                <td className="py-1.5 px-2 text-center">
                                  {o ? '□到场  □请假  □弃权' : ''}
                                </td>
                                <td className="py-1.5 px-1 text-center font-semibold">
                                  {[o?.is_exhibition ? '测试' : '', h.is_combined && o?.event_short ? o.event_short : '']
                                    .filter(Boolean)
                                    .join(' / ')}
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  );
                })}
                <div className="mt-4 text-xs text-black flex justify-between">
                  <span>检录员签字：__________________</span>
                  <span>带队进场签字：__________________</span>
                </div>
              </FlowingPrintSheet>
            ))}

        {/* ======================== 3. 游泳成绩记录表 (A4 Landscape, Pure Monochrome, Supports Single Event) ======================== */}
        {mode === 'timingsheet' &&
          (() => {
            let targetPrimaryId: number | null = null;
            if (eventId) {
              const found = activeHeatEvents.find((e: any) => e.id === eventId);
              targetPrimaryId = found?.combined_with_event_id || eventId;
            }
            const cards: Array<{ ev: any; heat: any; totalHeats: number }> = [];
            for (const ev of activeHeatEvents) {
              if (ev.combined_with_event_id) continue;
              if (targetPrimaryId !== null && ev.id !== targetPrimaryId) continue;
              for (const h of ev.heats) {
                cards.push({ ev, heat: h, totalHeats: ev.heats.length });
              }
            }
            if (cards.length === 0) {
              return (
                <div className="bg-white max-w-lg mx-auto p-10 rounded-xl text-center text-slate-600">
                  该项目尚未排道，请先在「分组排道」页生成分组后再打印游泳成绩记录表。
                </div>
              );
            }
            const pages: Array<typeof cards> = [];
            for (let i = 0; i < cards.length; i += 2) {
              pages.push(cards.slice(i, i + 2));
            }
            return pages.map((pair, pi) => (
              <div
                key={pi}
                className={`bg-white text-black mx-auto shadow-md print:shadow-none mb-6 print:mb-0 box-border flex flex-col justify-between ${
                  pi < pages.length - 1 ? 'print-page-break' : ''
                }`}
                style={{ width: '297mm', minHeight: '208mm', padding: '10mm 12mm' }}
              >
                {pair.map(({ ev, heat, totalHeats }, ci) => {
                  const lmap = new Map<number, any>(heat.lanes.map((x: any) => [x.lane_no, x]));
                  return (
                    <div
                      key={heat.id}
                      className={ci === 0 && pair.length > 1 ? 'pb-5 mb-5 border-b border-dashed border-neutral-400' : ''}
                    >
                      <div className="flex items-baseline justify-between mb-2">
                        <span className="font-bold text-sm text-black">{meet.name} — 游泳成绩记录表</span>
                        <span className="text-sm font-bold text-black">
                          第{ev.event_no}项{' '}
                          {heat.is_combined && heat.combined_label ? heat.combined_label : `${ev.full_name}（${ev.round_type}）`}
                          　第 {heat.heat_no} / {totalHeats} 组
                        </span>
                      </div>
                      <table className="bw-table text-xs table-fixed">
                        <thead>
                          <tr>
                            <th className="py-1.5 w-20 text-center">泳道</th>
                            {lanesArr.map((ln) => (
                              <th key={ln} className="py-1.5 text-center">
                                第{ln}道
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          <tr>
                            <td className="py-2 text-center font-bold bg-neutral-50">姓名</td>
                            {lanesArr.map((ln) => {
                              const o = lmap.get(ln);
                              return (
                                <td key={ln} className="py-2 px-1 text-center font-bold">
                                  {o ? `${o.name}${o.is_exhibition ? '(测试)' : ''}` : ''}
                                </td>
                              );
                            })}
                          </tr>
                          <tr>
                            <td className="py-1.5 text-center font-bold bg-neutral-50">代表队</td>
                            {lanesArr.map((ln) => {
                              const o = lmap.get(ln);
                              return (
                                <td key={ln} className="py-1.5 px-1 text-center text-[11px] text-neutral-800">
                                  {o?.unit_short_name || ''}
                                </td>
                              );
                            })}
                          </tr>
                          <tr>
                            <td className="py-4 text-center font-bold bg-neutral-50">比赛成绩</td>
                            {lanesArr.map((ln) => (
                              <td key={ln} className="py-4 h-12" />
                            ))}
                          </tr>
                          <tr>
                            <td className="py-2.5 text-center font-bold bg-neutral-50">名次/备注</td>
                            {lanesArr.map((ln) => {
                              const o = lmap.get(ln);
                              return (
                                <td key={ln} className="py-2.5 text-center text-[10px] text-neutral-800">
                                  {[o?.is_exhibition ? '测试' : '', heat.is_combined && o?.event_short ? o.event_short : '']
                                    .filter(Boolean)
                                    .join(' ')}
                                </td>
                              );
                            })}
                          </tr>
                        </tbody>
                      </table>
                      <div className="mt-2.5 text-xs flex items-center justify-end text-black">
                        <span>计时员 / 裁判签字：____________________</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            ));
          })()}

        {/* ======================== 4. TEAM STANDINGS A4 (Monochrome) ======================== */}
        {mode === 'standings' && (
          <FlowingPrintSheet>
            <div className="text-center border-b border-black pb-3 mb-4">
              <div className="text-base font-bold text-black">{meet.name}</div>
              <div className="text-2xl font-bold tracking-[0.2em] text-black mt-1">团体总分(名次)表</div>
            </div>
            <table className="bw-table text-sm mb-6">
              <thead>
                <tr>
                  {['名次', '参赛单位', '男子总分', '女子总分', '总分'].map((h) => (
                    <th key={h} className="py-1.5 px-2 text-center">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.team_standings.map((s: any) => (
                  <tr key={s.unit_id}>
                    <td className="py-1.5 text-center font-bold">
                      {s.disqualified_team ? '取消' : s.rank || '-'}
                    </td>
                    <td className="py-1.5 px-3">{s.unit_name}</td>
                    <td className="py-1.5 text-center font-mono">{s.men_points}</td>
                    <td className="py-1.5 text-center font-mono">{s.women_points}</td>
                    <td className="py-1.5 text-center font-mono font-bold">{s.total_points}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </FlowingPrintSheet>
        )}

        {/* ======================== 5. FULL RESULTS BOOK (比赛成绩册, Monochrome A4 PDF) ======================== */}
        {mode === 'results_book' && (
          <>
            {/* Cover */}
            <div
              className="bg-white text-black mx-auto w-[210mm] min-h-[296mm] px-[18mm] py-[24mm] shadow-md print:shadow-none mb-6 print:mb-0 flex flex-col justify-between items-center text-center print-page-break box-border"
              style={{ fontFamily: '"KaiTi", "STKaiti", "SimSun", serif' }}
            >
              <div className="pt-10">
                <h1 className="text-[24pt] font-normal text-black tracking-wide">{meet.name}</h1>
              </div>
              <div className="text-6xl font-bold tracking-[0.5em] text-black">成 绩 册</div>
              <div className="space-y-2 text-[13.5pt] text-black pb-4">
                {meet.organizer && <div>主办单位：{meet.organizer}</div>}
                {meet.undertaker && <div>承办单位：{meet.undertaker}</div>}
                {(meet.date_display || meet.start_date) && <div>竞赛日期：{meet.date_display || meet.start_date}</div>}
                {meet.venue && <div>竞赛地点：{meet.venue}{poolTag}</div>}
              </div>
            </div>

            {/* Standings */}
            <FlowingPrintSheet pageBreakAfter>
              <h2 className="text-xl font-bold text-center text-black mb-4">团体总分(名次)表</h2>
              <table className="bw-table text-sm">
                <thead>
                  <tr>
                    {['名次', '参赛单位', '男子总分', '女子总分', '总分'].map((h) => (
                      <th key={h} className="py-1.5 px-2 text-center">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.team_standings.map((s: any) => (
                    <tr key={s.unit_id}>
                      <td className="py-1.5 text-center font-bold">
                        {s.disqualified_team ? '取消' : s.rank || '-'}
                      </td>
                      <td className="py-1.5 px-3">{s.unit_name}</td>
                      <td className="py-1.5 text-center font-mono">{s.men_points}</td>
                      <td className="py-1.5 text-center font-mono">{s.women_points}</td>
                      <td className="py-1.5 text-center font-mono font-bold">{s.total_points}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </FlowingPrintSheet>

            {/* Medals */}
            <FlowingPrintSheet pageBreakAfter>
              <h2 className="text-xl font-bold text-center text-black mb-4">奖牌统计</h2>
              <table className="bw-table text-sm">
                <thead>
                  <tr>
                    {['名次', '参赛单位', '金牌数', '银牌数', '铜牌数', '合计'].map((h) => (
                      <th key={h} className="py-1.5 px-2 text-center">{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.medal_table.map((m: any) => (
                    <tr key={m.unit_id}>
                      <td className="py-1.5 text-center font-bold">{m.rank || '-'}</td>
                      <td className="py-1.5 px-3">{m.unit_name}</td>
                      <td className="py-1.5 text-center font-bold">{m.gold}</td>
                      <td className="py-1.5 text-center">{m.silver}</td>
                      <td className="py-1.5 text-center">{m.bronze}</td>
                      <td className="py-1.5 text-center font-bold">{m.total}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </FlowingPrintSheet>

            {/* All Event Results (Reference-aligned, no 组排名 column) */}
            <FlowingPrintSheet pageBreakAfter>
              <h2 className="text-xl font-bold text-center text-black mb-4">比赛项目(名次)成绩表</h2>
              <div className="space-y-6">
                {data.event_results
                  .filter((er: any) => er.items?.length > 0)
                  .map((er: any) => (
                    <div key={er.event_id} className="print-avoid-break">
                      <ReferenceEventResultTable
                        er={er}
                        poolTag={poolTag}
                        useShortUnit={useShortUnit}
                        compact
                      />
                    </div>
                  ))}
              </div>
            </FlowingPrintSheet>

            {/* Top-8 Horizontal Summary Table */}
            <FlowingPrintSheet>
              <h2 className="text-xl font-bold text-center text-black mb-4">比赛项目(名次)统计表（前八名汇总）</h2>
              <table className="bw-table text-[8pt] table-fixed">
                <thead>
                  <tr>
                    <th className="py-1.5 px-1 w-24 text-center">项目</th>
                    {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
                      <th key={n} className="py-1.5 px-1 text-center">第{n}名</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.event_results.map((er: any) => {
                    const effAdm = er.effective_admission ?? 8;
                    return (
                      <tr key={er.event_id} className="print-avoid-break">
                        <td className="py-1.5 px-1 text-center font-bold">{er.full_name}</td>
                        {[1, 2, 3, 4, 5, 6, 7, 8].map((rk) => {
                          const bucket = (er.items || []).filter(
                            (it: any) => !it.is_exhibition && it.overall_rank === rk && rk <= effAdm
                          );
                          return (
                            <td key={rk} className="py-1 px-0.5 text-center align-middle leading-tight">
                              {bucket.map((it: any, bi: number) => (
                                <div key={it.lane_id} className={bi > 0 ? 'mt-1 pt-1 border-t border-dotted border-neutral-400' : ''}>
                                  <div className="font-bold">
                                    {it.name}
                                    {bucket.length > 1 ? '(并)' : ''}
                                  </div>
                                  <div className="text-[7pt] text-neutral-700">{it.unit_short_name}</div>
                                  <div className="font-mono">{it.result_time_str}</div>
                                </div>
                              ))}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </FlowingPrintSheet>
          </>
        )}

        {/* ======================== 6. CERTIFICATES (COLOR PRESERVED!) ======================== */}
        {(mode === 'cert_full' || mode === 'cert_overlay') &&
          (() => {
            const recs = buildCertRecords();
            const draftLayout = loadDraft<CertificateLayout>(`cert_layout_${meetId}`);
            const layout = draftLayout || meet.config.certificate_layout;
            if (recs.length === 0) {
              return (
                <div className="bg-white max-w-lg mx-auto p-10 rounded-xl text-center text-slate-600">
                  暂无符合条件的获奖记录，请先录入比赛成绩。
                </div>
              );
            }
            return recs.map((rec: any, idx: number) => {
              const recipient =
                rec.award_type === 'team'
                  ? `${rec.unit_name}：`
                  : rec.award_type === 'relay'
                  ? `${rec.unit_name}${
                      rec.relay_members?.length
                        ? `（${rec.relay_members.map((m: any) => m.name).join('、')}）`
                        : ''
                    }：`
                  : `${rec.unit_name}  ${rec.name} 同学：`;
              const body =
                rec.award_type === 'team'
                  ? `在 ${meet.name} 中，团结拼搏、成绩优异，荣获`
                  : `在 ${meet.name} 比赛中奋勇争先，荣获`;
              const eventRank =
                rec.award_type === 'team'
                  ? `团体总分  ${rec.rank_label}（总分 ${rec.total_points} 分）`
                  : `${rec.event_name}  ${rec.rank_label}`;
              const scoreLine = rec.result_time_str ? `比赛成绩：${rec.result_time_str}` : '';

              if (mode === 'cert_full') {
                return (
                  <div
                    key={idx}
                    className={`bg-white mx-auto shadow-md print:shadow-none mb-6 print:mb-0 relative box-border flex items-center justify-center ${
                      idx < recs.length - 1 ? 'print-page-break' : ''
                    }`}
                    style={{ width: '297mm', height: '210mm', padding: '14mm' }}
                  >
                    <div className="w-full h-full border-[5px] border-double border-amber-700 p-10 flex flex-col justify-between relative">
                      <div className="text-center">
                        <div className="text-5xl font-black tracking-[0.45em] text-red-700 mt-4">荣誉证书</div>
                      </div>
                      <div className="px-10 space-y-5">
                        <div className="text-2xl font-bold text-slate-900">{recipient}</div>
                        <div className="text-xl text-slate-800 indent-10 leading-relaxed">{body}</div>
                        <div className="text-center text-3xl font-black text-red-700 py-2">{eventRank}</div>
                        {scoreLine && <div className="text-center text-lg text-slate-700">{scoreLine}</div>}
                        <div className="text-xl text-slate-800 indent-10">特发此证，以资鼓励。</div>
                      </div>
                      <div className="text-right px-10 space-y-1.5 text-lg font-semibold text-slate-900">
                        <div>{layout.org_title || meet.organizer}</div>
                        <div>{layout.cert_date || meet.date_display}</div>
                      </div>
                    </div>
                  </div>
                );
              }

              const fieldsMap: Record<string, string> = {
                recipient,
                body,
                event_rank: eventRank,
                score: scoreLine,
                issuer: layout.org_title || meet.organizer || '',
                date: layout.cert_date || meet.date_display || '',
              };
              return (
                <div
                  key={idx}
                  className={`bg-white mx-auto shadow-md print:shadow-none mb-6 print:mb-0 relative overflow-hidden ${
                    idx < recs.length - 1 ? 'print-page-break' : ''
                  }`}
                  style={{ width: '297mm', height: '210mm' }}
                >
                  {Object.entries(fieldsMap).map(([k, txt]) => {
                    const f = layout.fields?.[k];
                    if (!f || !txt) return null;
                    return (
                      <div
                        key={k}
                        style={{
                          position: 'absolute',
                          left: `${f.x}mm`,
                          top: `${f.y}mm`,
                          fontSize: `${f.size}pt`,
                          fontWeight: f.bold ? 700 : 400,
                        }}
                        className="text-black whitespace-nowrap"
                      >
                        {txt}
                      </div>
                    );
                  })}
                </div>
              );
            });
          })()}
      </div>
    </div>
  );
};
