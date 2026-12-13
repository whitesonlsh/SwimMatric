import React, { useRef, useState } from 'react';
import {
  CheckCircle2,
  Circle,
  DatabaseBackup,
  Download,
  Plus,
  Sparkles,
  Trash2,
  Upload,
  Waves,
} from 'lucide-react';
import { api } from '../api';
import { Meet } from '../types';

interface Props {
  meets: Meet[];
  activeMeet: Meet | null;
  onSelectMeet: (id: number) => void;
  onRefreshMeets: (selectId?: number) => Promise<void>;
  onNavigate: (tab: string) => void;
  onToast: (msg: string, type?: 'ok' | 'err') => void;
}

export const DashboardPage: React.FC<Props> = ({
  meets,
  activeMeet,
  onSelectMeet,
  onRefreshMeets,
  onNavigate,
  onToast,
}) => {
  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState('');
  const [newVenue, setNewVenue] = useState('');
  const [newDate, setNewDate] = useState('');
  const [newLanes, setNewLanes] = useState(8);
  const [newPool, setNewPool] = useState(50);
  const [busy, setBusy] = useState(false);
  const restoreInputRef = useRef<HTMLInputElement>(null);

  const createScutJinyangguangPreset = async () => {
    setBusy(true);
    try {
      const m = await api.createMeet({
        name: '',
        preset: 'scut_jinyangguang',
      });
      await onRefreshMeets(m.id);
      onToast('已创建华南理工大学“金阳光杯”游泳挑战赛模板（含历届通用规程、19 项赛程与阳光/测试组）');
    } catch (e: any) {
      onToast(e.message, 'err');
    } finally {
      setBusy(false);
    }
  };

  const createCustom = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    setBusy(true);
    try {
      const m = await api.createMeet({
        name: newName.trim(),
        venue: newVenue.trim(),
        start_date: newDate.trim(),
        date_display: newDate.trim(),
        lane_count: newLanes,
        pool_length: newPool,
      });
      setShowCreate(false);
      setNewName('');
      await onRefreshMeets(m.id);
      onToast('新赛事已创建');
    } catch (e: any) {
      onToast(e.message, 'err');
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (m: Meet) => {
    if (!confirm(`确定删除赛事「${m.name}」及其全部报名、编排和成绩数据？建议先导出备份。`)) return;
    try {
      await api.deleteMeet(m.id);
      await onRefreshMeets();
      onToast('赛事已删除');
    } catch (e: any) {
      onToast(e.message, 'err');
    }
  };

  const handleRestore = async (file: File) => {
    if (!confirm('恢复备份将替换当前全部数据库内容（系统会自动留一份恢复前快照）。确认继续？')) return;
    try {
      await api.restoreBackup(file);
      await onRefreshMeets();
      onToast('备份已成功恢复');
    } catch (e: any) {
      onToast(e.message, 'err');
    }
  };

  const st = activeMeet?.stats;
  const steps = activeMeet
    ? [
        {
          done: (st?.events || 0) > 0,
          title: '1. 配置赛事信息、规程与赛程',
          desc: `${activeMeet.pool_length}米池 · ${activeMeet.lane_count}泳道 · ${st?.events || 0}个项目`,
          tab: 'setup',
        },
        {
          done: (st?.athletes || 0) > 0,
          title: '2. 批量导入各单位报名表并清洗审核',
          desc: `已导入 ${st?.units || 0} 个学院，${st?.athletes || 0} 名运动员，${st?.entries || 0} 条报项`,
          tab: 'registration',
        },
        {
          done: (st?.heats || 0) > 0,
          title: '3. 分组排道与手工微调',
          desc: `已编排 ${st?.heats || 0} 组`,
          tab: 'seeding',
        },
        {
          done: (st?.heats || 0) > 0,
          title: '4. 导出《秩序册》《检录单》《游泳成绩记录表》',
          desc: 'Word / Excel / PDF',
          tab: 'exports',
        },
        {
          done: (st?.completed_events || 0) > 0,
          title: '5. 现场录入成绩与打印《成绩公告单》',
          desc: `已完成 ${st?.completed_events || 0} / ${st?.events || 0} 个项目`,
          tab: 'results',
        },
        {
          done: (st?.completed_events || 0) > 0 && st?.completed_events === st?.events,
          title: '6. 团体总分/奖牌榜、《成绩册》与《奖状》',
          desc: '总分榜、成绩册、获奖名单与奖状',
          tab: 'standings',
        },
      ]
    : [];

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="rounded-2xl bg-gradient-to-r from-sky-900 via-sky-800 to-cyan-700 p-6 text-white shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 text-cyan-200 text-sm font-medium mb-1">
              <Waves className="w-4 h-4" />
              <span>SwimMatric · 开源游泳比赛编排管理系统</span>
            </div>
            <h1 className="text-2xl font-bold tracking-tight">
              {activeMeet ? activeMeet.name : '欢迎使用 SwimMatric'}
            </h1>
            <p className="text-sky-100 text-sm mt-1">
              {activeMeet
                ? `${activeMeet.date_display || activeMeet.start_date || '待定日期'} · ${activeMeet.venue || '待定地点'} · ${activeMeet.lane_count}泳道${activeMeet.pool_length === 25 ? '（25米短池）' : ''}`
                : '报名审核 → 分组排道 → 秩序册与记录表 → 成绩录入 → 公告单与奖状'}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              onClick={createScutJinyangguangPreset}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-xl bg-white text-sky-900 px-4 py-2 text-sm font-semibold shadow hover:bg-sky-50 transition cursor-pointer disabled:opacity-50"
            >
              <Sparkles className="w-4 h-4 text-amber-500" />
              创建华南理工大学金阳光杯模板
            </button>
            <button
              onClick={() => setShowCreate(true)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-sky-700/70 hover:bg-sky-700 border border-sky-400/40 px-4 py-2 text-sm font-medium text-white transition cursor-pointer"
            >
              <Plus className="w-4 h-4" />
              新建自定义赛事
            </button>
          </div>
        </div>
      </div>

      {/* Active Meet KPI & Workflow */}
      {activeMeet && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="lg:col-span-2 bg-white rounded-2xl border border-slate-200 p-5 shadow-xs">
            <h2 className="text-base font-bold text-slate-800 mb-4">赛事编排全流程向导</h2>
            <div className="space-y-2.5">
              {steps.map((s) => (
                <button
                  key={s.title}
                  onClick={() => onNavigate(s.tab)}
                  className="w-full text-left flex items-start gap-3 p-3 rounded-xl border border-slate-100 hover:border-sky-300 hover:bg-sky-50/50 transition cursor-pointer"
                >
                  {s.done ? (
                    <CheckCircle2 className="w-5 h-5 text-emerald-500 shrink-0 mt-0.5" />
                  ) : (
                    <Circle className="w-5 h-5 text-slate-300 shrink-0 mt-0.5" />
                  )}
                  <div className="flex-1 min-w-0">
                    <div className="font-semibold text-sm text-slate-800">{s.title}</div>
                    <div className="text-xs text-slate-500 mt-0.5">{s.desc}</div>
                  </div>
                  <span className="text-xs font-medium text-sky-700 shrink-0 mt-1">进入 →</span>
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-4">
            <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs">
              <h2 className="text-base font-bold text-slate-800 mb-3">当前赛事统计</h2>
              <div className="grid grid-cols-2 gap-3">
                {[
                  ['参赛单位', st?.units || 0, 'text-sky-700'],
                  ['运动员人数', st?.athletes || 0, 'text-cyan-700'],
                  ['赛程项目', st?.events || 0, 'text-indigo-700'],
                  ['已排组数', st?.heats || 0, 'text-amber-600'],
                  ['总报名人次', st?.entries || 0, 'text-slate-700'],
                  ['已完赛项目', `${st?.completed_events || 0}/${st?.events || 0}`, 'text-emerald-600'],
                ].map(([label, val, cls]) => (
                  <div key={String(label)} className="rounded-xl bg-slate-50 p-3 border border-slate-100">
                    <div className="text-xs text-slate-500">{label}</div>
                    <div className={`text-xl font-bold mt-0.5 ${cls}`}>{val}</div>
                  </div>
                ))}
              </div>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs">
              <div className="flex items-center gap-2 font-bold text-slate-800 text-sm mb-2">
                <DatabaseBackup className="w-4 h-4 text-sky-600" />
                <span>数据一键备份与恢复</span>
              </div>
              <p className="text-xs text-slate-500 mb-3">
                打包当前数据库与封面图片，便于随时恢复。
              </p>
              <div className="flex gap-2">
                <a
                  href="/api/backup/download"
                  className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg bg-sky-600 hover:bg-sky-700 text-white text-xs font-semibold py-2 px-3 transition"
                >
                  <Download className="w-3.5 h-3.5" />
                  下载完整备份 (.zip)
                </a>
                <button
                  onClick={() => restoreInputRef.current?.click()}
                  className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-slate-300 hover:bg-slate-50 text-slate-700 text-xs font-medium py-2 px-3 transition cursor-pointer"
                >
                  <Upload className="w-3.5 h-3.5" />
                  恢复
                </button>
                <input
                  ref={restoreInputRef}
                  type="file"
                  accept=".zip"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleRestore(f);
                    e.target.value = '';
                  }}
                />
              </div>
            </div>
          </div>
        </div>
      )}

      {/* All Meets List */}
      <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-xs">
        <h2 className="text-base font-bold text-slate-800 mb-3">全部赛事列表 ({meets.length})</h2>
        {meets.length === 0 ? (
          <div className="text-center py-10 text-slate-500 text-sm">
            还没有赛事，请点击上方「创建华南理工大学金阳光杯模板」或「新建自定义赛事」。
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {meets.map((m) => {
              const isAct = activeMeet?.id === m.id;
              return (
                <div
                  key={m.id}
                  onClick={() => onSelectMeet(m.id)}
                  className={`rounded-xl border p-4 cursor-pointer transition ${
                    isAct
                      ? 'border-sky-500 bg-sky-50/60 ring-2 ring-sky-200'
                      : 'border-slate-200 hover:border-sky-300 hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="font-bold text-sm text-slate-800 leading-snug">{m.name}</div>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handleDelete(m);
                      }}
                      className="text-slate-400 hover:text-rose-600 p-1 rounded cursor-pointer"
                      title="删除赛事"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                  <div className="text-xs text-slate-500 mt-1">
                    {m.date_display || m.start_date || '日期未填'} · {m.pool_length}m / {m.lane_count}道
                  </div>
                  <div className="flex flex-wrap gap-2 mt-3 text-xs">
                    <span className="px-2 py-0.5 rounded-full bg-white border border-slate-200 text-slate-600">
                      {m.stats.units} 单位
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-white border border-slate-200 text-slate-600">
                      {m.stats.athletes} 人
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-white border border-slate-200 text-slate-600">
                      {m.stats.events} 项 / {m.stats.heats} 组
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Create Modal */}
      {showCreate && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4">
          <form onSubmit={createCustom} className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4">
            <h3 className="text-lg font-bold text-slate-800">新建自定义游泳赛事</h3>
            <div>
              <label className="block text-xs font-semibold text-slate-600 mb-1">赛事名称 *</label>
              <input
                required
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="如：2026年春季校运会游泳比赛"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-sky-500 focus:outline-none"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">比赛日期</label>
                <input
                  value={newDate}
                  onChange={(e) => setNewDate(e.target.value)}
                  placeholder="2026-12-13"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">比赛地点</label>
                <input
                  value={newVenue}
                  onChange={(e) => setNewVenue(e.target.value)}
                  placeholder="标准游泳馆"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">泳池长度</label>
                <select
                  value={newPool}
                  onChange={(e) => setNewPool(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value={50}>50 米标准池</option>
                  <option value={25}>25 米短池</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">泳道数 (3–10)</label>
                <input
                  type="number"
                  min={3}
                  max={10}
                  value={newLanes}
                  onChange={(e) => setNewLanes(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="px-4 py-2 rounded-lg border border-slate-300 text-sm text-slate-700 hover:bg-slate-50 cursor-pointer"
              >
                取消
              </button>
              <button
                type="submit"
                disabled={busy}
                className="px-4 py-2 rounded-lg bg-sky-600 text-white text-sm font-semibold hover:bg-sky-700 cursor-pointer"
              >
                创建赛事
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};
