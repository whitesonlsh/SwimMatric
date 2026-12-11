import React, { useEffect, useState } from 'react';
import { Award, Medal, Printer, RefreshCw, Trophy } from 'lucide-react';
import { api } from '../api';
import { HelpTip } from '../components/HelpTip';
import { MedalRow, Meet, TeamStanding } from '../types';

interface Props {
  meet: Meet;
  onOpenPrint: (mode: 'standings') => void;
  onToast: (msg: string, type?: 'ok' | 'err') => void;
}

export const StandingsPage: React.FC<Props> = ({ meet, onOpenPrint, onToast }) => {
  const [subTab, setSubTab] = useState<'team' | 'medals' | 'top8'>('team');
  const [standings, setStandings] = useState<TeamStanding[]>([]);
  const [medals, setMedals] = useState<MedalRow[]>([]);
  const [top8, setTop8] = useState<any[]>([]);

  const load = async () => {
    const res = await api.getStandings(meet.id);
    setStandings(res.team_standings);
    setMedals(res.medal_table);
    setTop8(res.top8_matrix);
  };

  useEffect(() => {
    load();
  }, [meet.id]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-2 bg-white p-1.5 rounded-xl border border-slate-200">
          {[
            ['team', '团体总分(名次)表'],
            ['medals', '奖牌统计榜'],
            ['top8', '各项目前八名汇总'],
          ].map(([k, lbl]) => (
            <button
              key={k}
              onClick={() => setSubTab(k as any)}
              className={`px-4 py-2 rounded-lg text-sm font-medium transition cursor-pointer ${
                subTab === k ? 'bg-sky-600 text-white shadow-xs' : 'text-slate-600 hover:bg-slate-100'
              }`}
            >
              {lbl}
            </button>
          ))}
        </div>

        <div className="flex gap-2">
          <button
            onClick={async () => {
              await api.recalculateMeet(meet.id);
              await load();
              onToast('已重算全赛名次与团体总分');
            }}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 px-3.5 py-2 text-xs font-medium text-slate-700 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" /> 强制重算
          </button>
          <button
            onClick={() => onOpenPrint('standings')}
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white px-4 py-2 text-xs font-semibold cursor-pointer"
          >
            <Printer className="w-4 h-4" /> 打印 A4 团体总分公告
          </button>
        </div>
      </div>

      {/* TEAM STANDINGS */}
      {subTab === 'team' && (
        <div className="bg-white rounded-2xl border border-slate-200 overflow-hidden shadow-xs">
          <div className="p-4 border-b border-slate-100 flex items-center gap-2">
            <Trophy className="w-5 h-5 text-amber-500" />
            <h3 className="font-bold text-slate-800">
              团体总分榜
              <HelpTip text="按最终总分从高到低排名；如总分相同，依次比较第一名数、第二名数……直至分出先后。得分为 0 的单位不排正式名次（显示为 -）。如需手动加减分（如扣分或道德风尚加分），可在「报名与审核 → 参赛单位」中设置。" />
            </h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b bg-slate-50 text-xs text-slate-600">
                  <th className="py-2.5 px-3 text-center w-16">名次</th>
                  <th className="py-2.5 px-3 text-left">参赛单位</th>
                  <th className="py-2.5 px-3 text-right">男子总分</th>
                  <th className="py-2.5 px-3 text-right">女子总分</th>
                  <th className="py-2.5 px-3 text-right">最终总分</th>
                  <th className="py-2.5 px-3 text-center">名次分布 (1–8名)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {standings.map((s) => (
                  <tr
                    key={s.unit_id}
                    className={
                      s.disqualified_team
                        ? 'bg-rose-50/70 text-rose-800'
                        : s.rank && s.rank <= 8 && s.total_points > 0
                        ? 'bg-sky-50/30 hover:bg-sky-50/60'
                        : 'hover:bg-slate-50'
                    }
                  >
                    <td className="py-2.5 px-3 text-center font-bold">
                      {s.disqualified_team ? (
                        <span className="text-xs px-2 py-0.5 rounded bg-rose-200 text-rose-800">取消</span>
                      ) : s.rank && s.rank <= 3 ? (
                        <span className="inline-flex items-center justify-center w-7 h-7 rounded-full bg-amber-100 text-amber-900">
                          {s.rank}
                        </span>
                      ) : s.rank ? (
                        s.rank
                      ) : (
                        <span className="text-slate-400 font-normal">-</span>
                      )}
                    </td>
                    <td className="py-2.5 px-3">
                      <div className="font-semibold text-slate-900">{s.unit_name}</div>
                      {s.disqualified_team && (
                        <div className="text-xs text-rose-600">{s.disqualified_reason || '已取消团体总分'}</div>
                      )}
                      {s.base_score !== 0 && !s.disqualified_team && (
                        <div className="text-[11px] text-slate-500">
                          含手动调整分：{s.base_score > 0 ? `+${s.base_score}` : s.base_score}
                        </div>
                      )}
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono">{s.men_points}</td>
                    <td className="py-2.5 px-3 text-right font-mono">{s.women_points}</td>
                    <td className="py-2.5 px-3 text-right font-mono font-bold text-base text-sky-900">
                      {s.total_points}
                    </td>
                    <td className="py-2.5 px-3 text-center font-mono text-xs text-slate-500">
                      {s.place_counts.join(' / ')}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* MEDAL TABLE */}
      {subTab === 'medals' && (
        <div className="bg-white rounded-2xl border border-slate-200 overflow-hidden shadow-xs">
          <div className="p-4 border-b border-slate-100 flex items-center gap-2">
            <Medal className="w-5 h-5 text-amber-500" />
            <h3 className="font-bold text-slate-800">奖牌统计榜</h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b bg-slate-50 text-xs text-slate-600">
                  <th className="py-2.5 px-3 text-center w-16">名次</th>
                  <th className="py-2.5 px-3 text-left">参赛单位</th>
                  <th className="py-2.5 px-3 text-center">金牌 (男/女)</th>
                  <th className="py-2.5 px-3 text-center">银牌 (男/女)</th>
                  <th className="py-2.5 px-3 text-center">铜牌 (男/女)</th>
                  <th className="py-2.5 px-3 text-center">奖牌总数</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {medals.map((m) => (
                  <tr key={m.unit_id} className="hover:bg-slate-50">
                    <td className="py-2.5 px-3 text-center font-bold">{m.rank || '-'}</td>
                    <td className="py-2.5 px-3 font-semibold text-slate-900">{m.unit_name}</td>
                    <td className="py-2.5 px-3 text-center font-bold text-amber-600">
                      {m.gold} <span className="text-[11px] font-normal text-slate-400">({m.men_gold}/{m.women_gold})</span>
                    </td>
                    <td className="py-2.5 px-3 text-center font-bold text-slate-600">
                      {m.silver} <span className="text-[11px] font-normal text-slate-400">({m.men_silver}/{m.women_silver})</span>
                    </td>
                    <td className="py-2.5 px-3 text-center font-bold text-orange-700">
                      {m.bronze} <span className="text-[11px] font-normal text-slate-400">({m.men_bronze}/{m.women_bronze})</span>
                    </td>
                    <td className="py-2.5 px-3 text-center font-bold text-sky-900">{m.total}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TOP-8 HORIZONTAL MATRIX */}
      {subTab === 'top8' && (
        <div className="bg-white rounded-2xl border border-slate-200 overflow-hidden shadow-xs">
          <div className="p-4 border-b border-slate-100 flex items-center gap-2">
            <Award className="w-5 h-5 text-sky-600" />
            <h3 className="font-bold text-slate-800">比赛项目前八名横向汇总表</h3>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b bg-slate-50 text-slate-600">
                  <th className="py-2 px-2 text-left w-32">比赛项目</th>
                  {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
                    <th key={n} className="py-2 px-2 text-center">第{n}名</th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {top8.map((row) => (
                  <tr key={row.event_id} className="hover:bg-slate-50/70">
                    <td className="py-2 px-2 font-bold text-slate-800">
                      {row.event_no}. {row.full_name}
                    </td>
                    {[1, 2, 3, 4, 5, 6, 7, 8].map((rankNo) => {
                      const bucket = (row.top8 || []).filter((x: any) => x.overall_rank === rankNo);
                      return (
                        <td key={rankNo} className="py-2 px-1.5 text-center border-l border-slate-100 align-middle">
                          {bucket.length > 0 ? (
                            <div className="space-y-1.5">
                              {bucket.map((it: any) => (
                                <div key={it.lane_id}>
                                  <div className="font-semibold text-slate-900">
                                    {it.name}
                                    {bucket.length > 1 && (
                                      <span className="text-[10px] text-amber-700 font-normal ml-0.5">(并)</span>
                                    )}
                                  </div>
                                  <div className="text-[10px] text-slate-500">{it.unit_short_name}</div>
                                  <div className="font-mono text-[11px] text-sky-800">{it.result_time_str}</div>
                                </div>
                              ))}
                            </div>
                          ) : (
                            <span className="text-slate-300">-</span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
