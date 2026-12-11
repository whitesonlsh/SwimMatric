import React, { useEffect, useRef, useState } from 'react';
import {
  Award,
  BookOpen,
  ClipboardCheck,
  Download,
  FileSpreadsheet,
  FileText,
  Printer,
  Save,
  Timer,
} from 'lucide-react';
import { api } from '../api';
import { HelpTip } from '../components/HelpTip';
import { CertificateLayout, Meet } from '../types';
import { clearDraft, loadDraft, saveDraft } from '../utils/drafts';
import { PrintMode } from './PrintView';

interface Props {
  meet: Meet;
  onMeetUpdated: () => Promise<void>;
  onOpenPrint: (
    mode: PrintMode,
    eventId?: number,
    extra?: { scope?: string; maxRank?: number }
  ) => void;
  onToast: (msg: string, type?: 'ok' | 'err') => void;
}

const FIELD_LABELS: Record<string, string> = {
  recipient: '获奖者/单位称呼',
  body: '赛事正文描述',
  event_rank: '获奖项目与名次',
  score: '比赛成绩',
  issuer: '发证落款单位',
  date: '发证日期',
};

export const ExportsPage: React.FC<Props> = ({ meet, onMeetUpdated, onOpenPrint, onToast }) => {
  const draftKey = `cert_layout_${meet.id}`;

  const [certScope, setCertScope] = useState<'all' | 'team' | 'individual' | 'relay'>('all');
  const [certMaxRank, setCertMaxRank] = useState<number>(meet.config.admission_count || 8);
  const [layout, setLayout] = useState<CertificateLayout>(() => loadDraft<CertificateLayout>(draftKey) || meet.config.certificate_layout);
  const [layoutDirty, setLayoutDirty] = useState(() => loadDraft(draftKey) !== null);
  const [awardsSummary, setAwardsSummary] = useState<any>(null);
  const [activeEvents, setActiveEvents] = useState<any[]>([]);
  const [timingEventId, setTimingEventId] = useState<number>(0);

  const coordRefs = useRef<Record<string, HTMLInputElement | null>>({});

  useEffect(() => {
    const d = loadDraft<CertificateLayout>(`cert_layout_${meet.id}`);
    setLayout(d || meet.config.certificate_layout);
    setLayoutDirty(d !== null);
    setTimingEventId(0);
    api.getAwards(meet.id, certMaxRank).then(setAwardsSummary);
    api.listEvents(meet.id).then((evs) => {
      setActiveEvents((evs || []).filter((e: any) => e.status !== 'cancelled'));
    });
  }, [meet.id, certMaxRank]);

  const updateLayout = (next: CertificateLayout) => {
    setLayout(next);
    saveDraft(draftKey, next);
    setLayoutDirty(true);
  };

  const updateField = (key: string, patch: Partial<{ x: number; y: number; size: number; bold: boolean }>) => {
    updateLayout({
      ...layout,
      fields: {
        ...layout.fields,
        [key]: { ...layout.fields[key], ...patch },
      },
    });
  };

  const saveLayout = async (silent = false) => {
    try {
      await api.updateMeet(meet.id, { config: { certificate_layout: layout } });
      clearDraft(draftKey);
      setLayoutDirty(false);
      await onMeetUpdated();
      if (!silent) {
        onToast('奖状套打坐标与落款模板已保存');
      }
      return true;
    } catch (e: any) {
      onToast(e.message, 'err');
      return false;
    }
  };

  const handleOpenCertPrint = async (mode: 'cert_full' | 'cert_overlay') => {
    if (layoutDirty) {
      await saveLayout(true);
    }
    onOpenPrint(mode, undefined, { scope: certScope, maxRank: certMaxRank });
  };

  const handleDownloadCertDocx = async (mode: 'full' | 'overlay') => {
    if (layoutDirty) {
      await saveLayout(true);
    }
    window.location.href = `/api/meets/${meet.id}/export/certificates.docx?scope=${certScope}&mode=${mode}&max_rank=${certMaxRank}`;
  };

  const fieldKeys = Object.keys(layout.fields || {});
  const handleCoordKey = (e: React.KeyboardEvent<HTMLInputElement>, rIdx: number, cIdx: number) => {
    const cols = ['x', 'y', 'size'];
    if (e.key === 'ArrowDown' || e.key === 'Enter') {
      e.preventDefault();
      coordRefs.current[`${rIdx + 1}_${cols[cIdx]}`]?.focus();
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      coordRefs.current[`${rIdx - 1}_${cols[cIdx]}`]?.focus();
    } else if (e.key === 'ArrowRight' && cIdx < 2) {
      e.preventDefault();
      coordRefs.current[`${rIdx}_${cols[cIdx + 1]}`]?.focus();
    } else if (e.key === 'ArrowLeft' && cIdx > 0) {
      e.preventDefault();
      coordRefs.current[`${rIdx}_${cols[cIdx - 1]}`]?.focus();
    }
  };

  const totalCerts = awardsSummary
    ? (certScope === 'all' || certScope === 'team' ? awardsSummary.team_awards.length : 0) +
      (certScope === 'all' || certScope === 'individual' ? awardsSummary.individual_awards.length : 0) +
      (certScope === 'all' || certScope === 'relay' ? awardsSummary.relay_awards.length : 0)
    : 0;

  return (
    <div className="space-y-6">
      {/* Phase 1: Pre-meet exports */}
      <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
        <div className="flex items-center gap-2 font-bold text-slate-800">
          <BookOpen className="w-5 h-5 text-sky-600" />
          <span>赛前编排与赛场工作用表</span>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
          {/* 秩序册 */}
          <div className="rounded-xl border border-slate-200 p-4 flex flex-col justify-between gap-3 bg-slate-50/50">
            <div>
              <div className="font-bold text-slate-800 text-sm">《秩序册》完整版</div>
              <p className="text-xs text-slate-500 mt-1">
                含专属封面、目录、规程、裁判名单、参赛队统计、代表队名单、竞赛日程、项目分组表。
              </p>
            </div>
            <div className="space-y-2">
              <button
                onClick={() => onOpenPrint('program')}
                className="w-full inline-flex items-center justify-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold py-2 cursor-pointer"
              >
                <Printer className="w-3.5 h-3.5" /> A4 打印 / 导出 PDF
              </button>
              <div className="flex gap-2">
                <a
                  href={`/api/meets/${meet.id}/export/program.docx`}
                  className="flex-1 inline-flex items-center justify-center gap-1 rounded-lg bg-sky-600 hover:bg-sky-700 text-white text-xs font-semibold py-1.5"
                >
                  <FileText className="w-3.5 h-3.5" /> Word
                </a>
                <a
                  href={`/api/meets/${meet.id}/export/program.xlsx`}
                  className="flex-1 inline-flex items-center justify-center gap-1 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold py-1.5"
                >
                  <FileSpreadsheet className="w-3.5 h-3.5 text-emerald-600" /> Excel
                </a>
              </div>
            </div>
          </div>

          {/* 检录单 */}
          <div className="rounded-xl border border-slate-200 p-4 flex flex-col justify-between gap-3 bg-slate-50/50">
            <div>
              <div className="font-bold text-slate-800 text-sm flex items-center gap-1.5">
                <ClipboardCheck className="w-4 h-4 text-sky-600" />
                《检录单》
              </div>
              <p className="text-xs text-slate-500 mt-1">
                按项目组次分页，含道次、学号、姓名、代表队、到场/请假/弃权勾选栏与测试标注。
              </p>
            </div>
            <div className="flex gap-2">
              <button
                onClick={() => onOpenPrint('callsheet')}
                className="flex-1 inline-flex items-center justify-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold py-2 cursor-pointer"
              >
                <Printer className="w-3.5 h-3.5" /> 打印 / PDF
              </button>
              <a
                href={`/api/meets/${meet.id}/export/call-sheet.docx`}
                className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold py-2 px-3"
              >
                <Download className="w-3.5 h-3.5" /> Word
              </a>
            </div>
          </div>

          {/* 游泳成绩记录表 */}
          <div className="rounded-xl border border-slate-200 p-4 flex flex-col justify-between gap-3 bg-slate-50/50">
            <div>
              <div className="font-bold text-slate-800 text-sm flex items-center gap-1.5">
                <Timer className="w-4 h-4 text-amber-600" />
                《游泳成绩记录表》
              </div>
              <p className="text-xs text-slate-500 mt-1">
                A4 横向排版，1–{meet.lane_count} 道对应泳道，支持全部或单项打印。
              </p>
            </div>
            <div className="space-y-2">
              <select
                value={timingEventId}
                onChange={(e) => setTimingEventId(Number(e.target.value))}
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-700"
              >
                <option value={0}>全部项目（共 {activeEvents.length} 项）</option>
                {activeEvents.map((ev) => (
                  <option key={ev.id} value={ev.id}>
                    第 {ev.event_no} 项 · {ev.full_name}
                  </option>
                ))}
              </select>
              <div className="flex gap-2">
                <button
                  onClick={() => onOpenPrint('timingsheet', timingEventId || undefined)}
                  className="flex-1 inline-flex items-center justify-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold py-2 cursor-pointer"
                >
                  <Printer className="w-3.5 h-3.5" /> {timingEventId ? '打印单项 / PDF' : '打印全部 / PDF'}
                </button>
                <a
                  href={`/api/meets/${meet.id}/export/timing-sheet.docx${timingEventId ? `?event_id=${timingEventId}` : ''}`}
                  className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold py-2 px-3"
                >
                  <Download className="w-3.5 h-3.5" /> Word
                </a>
              </div>
            </div>
          </div>

          {/* 标准报名表模板 */}
          <div className="rounded-xl border border-slate-200 p-4 flex flex-col justify-between gap-3 bg-slate-50/50">
            <div>
              <div className="font-bold text-slate-800 text-sm">《标准电子报名表模板》</div>
              <p className="text-xs text-slate-500 mt-1">
                带当前赛事项目下拉校验的 .xlsx 报名表模板。
              </p>
            </div>
            <a
              href={`/api/meets/${meet.id}/export/registration-template.xlsx`}
              className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold py-2"
            >
              <FileSpreadsheet className="w-3.5 h-3.5 text-emerald-600" /> 下载模板 (.xlsx)
            </a>
          </div>
        </div>
      </div>

      {/* Phase 2: In-meet & Post-meet Results */}
      <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
        <div className="flex items-center gap-2 font-bold text-slate-800">
          <FileText className="w-5 h-5 text-emerald-600" />
          <span>赛中公告与赛后《成绩册》/ 获奖汇总</span>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="rounded-xl border border-slate-200 p-4 flex flex-col justify-between gap-3 bg-slate-50/50">
            <div>
              <div className="font-bold text-slate-800 text-sm">A4《单项成绩公告单》（全部已录项目）</div>
              <p className="text-xs text-slate-500 mt-1">
                每项独立一页 A4，直接打印张贴公告栏；也可在「成绩录入」页对单个刚结束项目即时打印。
              </p>
            </div>
            <div className="flex gap-2">
              <button
                onClick={() => onOpenPrint('bulletin')}
                className="flex-1 inline-flex items-center justify-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold py-2 cursor-pointer"
              >
                <Printer className="w-3.5 h-3.5" /> A4 打印 / PDF
              </button>
              <a
                href={`/api/meets/${meet.id}/export/bulletin.docx`}
                className="inline-flex items-center justify-center gap-1 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold py-2 px-3"
              >
                <Download className="w-3.5 h-3.5" /> Word
              </a>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 p-4 flex flex-col justify-between gap-3 bg-slate-50/50">
            <div>
              <div className="font-bold text-slate-800 text-sm">完整《比赛成绩册》</div>
              <p className="text-xs text-slate-500 mt-1">
                含封面、团体总分表、奖牌统计、各项目成绩表、前八名横向统计表（Excel 另含单位得分分布）。
              </p>
            </div>
            <div className="space-y-2">
              <button
                onClick={() => onOpenPrint('results_book')}
                className="w-full inline-flex items-center justify-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold py-2 cursor-pointer"
              >
                <Printer className="w-3.5 h-3.5" /> A4 打印 / 导出 PDF
              </button>
              <div className="flex gap-2">
                <a
                  href={`/api/meets/${meet.id}/export/results-book.docx`}
                  className="flex-1 inline-flex items-center justify-center gap-1 rounded-lg bg-sky-600 hover:bg-sky-700 text-white text-xs font-semibold py-1.5"
                >
                  <FileText className="w-3.5 h-3.5" /> Word
                </a>
                <a
                  href={`/api/meets/${meet.id}/export/results-book.xlsx`}
                  className="flex-1 inline-flex items-center justify-center gap-1 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold py-1.5"
                >
                  <FileSpreadsheet className="w-3.5 h-3.5 text-emerald-600" /> Excel
                </a>
              </div>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 p-4 flex flex-col justify-between gap-3 bg-slate-50/50">
            <div>
              <div className="font-bold text-slate-800 text-sm">《获奖名单与综测核对汇总表》</div>
              <p className="text-xs text-slate-500 mt-1">
                包含个人前八（带学号）、接力前八（拆到每名队员带学号）、团体前八与全体参赛人员名单。
              </p>
            </div>
            <a
              href={`/api/meets/${meet.id}/export/awards.xlsx?max_rank=${certMaxRank}`}
              className="inline-flex items-center justify-center gap-1 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-semibold py-2"
            >
              <FileSpreadsheet className="w-3.5 h-3.5" /> 导出获奖汇总 (.xlsx)
            </a>
          </div>
        </div>
      </div>

      {/* Phase 3: Certificates 3-in-1 Workbench */}
      <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
          <div className="flex items-center gap-2 font-bold text-slate-800">
            <Award className="w-5 h-5 text-amber-500" />
            <span>《奖状》批量生成与空白纸套打工作台</span>
            <HelpTip
              title="奖状两种打印模式说明"
              text={
                '• A4 完整版直接彩打：自带红色“荣誉证书”标题与金色边框，直接装入普通 A4 白纸彩色打印即可。\n' +
                '• 预印纸坐标套打：页面背景全白，只打印获奖人/项目/名次/落款文字；可通过下方 X/Y 毫米坐标精准对齐学校领来的预印空白奖状纸。'
              }
            />
          </div>
          <div className="flex items-center gap-3 text-xs text-slate-500">
            {layoutDirty && (
              <span className="px-2 py-0.5 rounded-full bg-amber-100 text-amber-900 font-medium">未保存</span>
            )}
            <span>
              当前符合条件共 <b className="text-sky-700 text-sm">{totalCerts}</b> 张奖状
            </span>
          </div>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
          {/* Controls */}
          <div className="xl:col-span-5 space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">导出范围</label>
                <select
                  value={certScope}
                  onChange={(e) => setCertScope(e.target.value as any)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="all">全部奖状（团体+个人+接力）</option>
                  <option value="team">仅团体总分前八</option>
                  <option value="individual">仅个人单项获奖</option>
                  <option value="relay">仅接力项目获奖</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">颁发名次范围</label>
                <input
                  type="number"
                  min={1}
                  max={20}
                  value={certMaxRank}
                  onChange={(e) => setCertMaxRank(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">发证落款单位</label>
                <input
                  value={layout.org_title}
                  onChange={(e) => updateLayout({ ...layout, org_title: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">发证日期</label>
                <input
                  value={layout.cert_date}
                  onChange={(e) => updateLayout({ ...layout, cert_date: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2 pt-1">
              <button
                onClick={() => handleOpenCertPrint('cert_full')}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold py-2.5 px-3 cursor-pointer"
              >
                <Printer className="w-4 h-4" /> A4 完整版直接彩打
              </button>
              <button
                onClick={() => handleOpenCertPrint('cert_overlay')}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-sky-600 hover:bg-sky-700 text-white text-xs font-bold py-2.5 px-3 cursor-pointer"
              >
                <Printer className="w-4 h-4" /> 预印纸坐标套打
              </button>
              <button
                type="button"
                onClick={() => handleDownloadCertDocx('full')}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 hover:bg-slate-50 text-slate-700 text-xs font-semibold py-2 px-3 cursor-pointer"
              >
                <Download className="w-3.5 h-3.5" /> 导出完整版 Word
              </button>
              <button
                type="button"
                onClick={() => handleDownloadCertDocx('overlay')}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 hover:bg-slate-50 text-slate-700 text-xs font-semibold py-2 px-3 cursor-pointer"
              >
                <Download className="w-3.5 h-3.5" /> 导出套打版 Word
              </button>
            </div>

            {/* Overlay coordinate fine-tuning */}
            <div className="border-t border-slate-100 pt-3 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-slate-700">
                  预印纸套打坐标微调（mm / pt）
                </span>
                <button
                  onClick={() => saveLayout(false)}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-sky-700 hover:underline cursor-pointer"
                >
                  <Save className="w-3.5 h-3.5" /> 保存坐标
                </button>
              </div>
              <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
                {fieldKeys.map((k, rIdx) => {
                  const f = layout.fields[k];
                  return (
                    <div key={k} className="grid grid-cols-12 gap-1.5 items-center text-xs bg-slate-50 rounded-lg px-2 py-1.5">
                      <span className="col-span-4 font-medium text-slate-700 truncate">{FIELD_LABELS[k] || k}</span>
                      <label className="col-span-2 flex items-center gap-0.5">
                        X
                        <input
                          ref={(el) => { coordRefs.current[`${rIdx}_x`] = el; }}
                          type="number"
                          value={f.x}
                          onKeyDown={(e) => handleCoordKey(e, rIdx, 0)}
                          onChange={(e) => updateField(k, { x: Number(e.target.value) })}
                          className="w-full rounded border border-slate-300 px-1 py-0.5 text-center"
                        />
                      </label>
                      <label className="col-span-2 flex items-center gap-0.5">
                        Y
                        <input
                          ref={(el) => { coordRefs.current[`${rIdx}_y`] = el; }}
                          type="number"
                          value={f.y}
                          onKeyDown={(e) => handleCoordKey(e, rIdx, 1)}
                          onChange={(e) => updateField(k, { y: Number(e.target.value) })}
                          className="w-full rounded border border-slate-300 px-1 py-0.5 text-center"
                        />
                      </label>
                      <label className="col-span-2 flex items-center gap-0.5">
                        字
                        <input
                          ref={(el) => { coordRefs.current[`${rIdx}_size`] = el; }}
                          type="number"
                          value={f.size}
                          onKeyDown={(e) => handleCoordKey(e, rIdx, 2)}
                          onChange={(e) => updateField(k, { size: Number(e.target.value) })}
                          className="w-full rounded border border-slate-300 px-1 py-0.5 text-center"
                        />
                      </label>
                      <label className="col-span-2 flex items-center justify-center gap-0.5 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={f.bold}
                          onChange={(e) => updateField(k, { bold: e.target.checked })}
                        />
                        粗
                      </label>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          {/* Live Scaled A4 Landscape Preview */}
          <div className="xl:col-span-7">
            <div className="text-xs font-semibold text-slate-500 mb-2">
              A4 横向套打预览（297 × 210 mm）
            </div>
            <div
              className="relative w-full border-2 border-dashed border-amber-400 rounded-xl bg-amber-50/20 overflow-hidden shadow-inner"
              style={{ aspectRatio: '297 / 210' }}
            >
              <div className="absolute inset-3 border border-amber-300/60 pointer-events-none flex items-start justify-center pt-3">
                <span className="text-amber-300/70 font-bold text-xl tracking-[0.5em]">荣誉证书（预印纸区域示意）</span>
              </div>
              {[
                ['recipient', '材料科学与工程学院  张三 同学：'],
                ['body', `在 ${meet.name} 比赛中表现优异，荣获`],
                ['event_rank', '男子50米自由泳  第1名'],
                ['score', '比赛成绩：25.37'],
                ['issuer', layout.org_title],
                ['date', layout.cert_date],
              ].map(([k, sample]) => {
                const f = layout.fields?.[k];
                if (!f) return null;
                return (
                  <div
                    key={k}
                    style={{
                      position: 'absolute',
                      left: `${(f.x / 297) * 100}%`,
                      top: `${(f.y / 210) * 100}%`,
                      fontSize: `${Math.max(9, f.size * 0.65)}px`,
                      fontWeight: f.bold ? 700 : 400,
                    }}
                    className="text-slate-900 whitespace-nowrap"
                  >
                    {sample}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
