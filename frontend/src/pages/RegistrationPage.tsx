import React, { useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Edit3,
  FilePlus2,
  FileSpreadsheet,
  FolderOpen,
  Hash,
  Info,
  Plus,
  RefreshCw,
  Search,
  Split,
  Trash2,
  Undo2,
  Upload,
  Users,
  X,
} from 'lucide-react';
import { api } from '../api';
import { HelpTip } from '../components/HelpTip';
import { RelayLineupModal } from '../components/RelayLineupModal';
import { AthleteItem, EntryItem, EventItem, Meet, UnitItem } from '../types';
import { clearDraft, loadDraft, saveDraft } from '../utils/drafts';

interface Props {
  meet: Meet;
  onMeetUpdated: () => Promise<void>;
  onToast: (msg: string, type?: 'ok' | 'err') => void;
}

export const RegistrationPage: React.FC<Props> = ({ meet, onMeetUpdated, onToast }) => {
  const draftPreviewKey = `reg_preview_${meet.id}`;

  const [subTab, setSubTab] = useState<'import' | 'athletes' | 'units' | 'relays' | 'conflicts'>('import');
  const [folderPath, setFolderPath] = useState('');
  const [preview, setPreview] = useState<any>(() => loadDraft(draftPreviewKey));
  const [replaceExisting, setReplaceExisting] = useState(true);
  const [autoSplitRelays, setAutoSplitRelays] = useState(false);
  const [busy, setBusy] = useState(false);

  const [units, setUnits] = useState<UnitItem[]>([]);
  const [athletes, setAthletes] = useState<AthleteItem[]>([]);
  const [events, setEvents] = useState<EventItem[]>([]);
  const [entries, setEntries] = useState<EntryItem[]>([]);
  const [audit, setAudit] = useState<any>(null);
  const [conflicts, setConflicts] = useState<any>(null);

  const [searchQ, setSearchQ] = useState('');
  const [filterUnit, setFilterUnit] = useState<number>(0);
  const [filterExh, setFilterExh] = useState<'all' | 'official' | 'exh'>('all');

  const [editAth, setEditAth] = useState<any>(null);
  const [newUnitName, setNewUnitName] = useState('');
  const [relayModal, setRelayModal] = useState<{
    id?: number;
    event_id: number;
    unit_id: number;
    relay_team_label: string;
    seed_time_str: string;
    is_exhibition: boolean;
  } | null>(null);
  const [lineupTarget, setLineupTarget] = useState<EntryItem | null>(null);

  const folderInputRef = useRef<HTMLInputElement>(null);
  const appendFileInputRef = useRef<HTMLInputElement>(null);
  const unitInputRefs = useRef<Record<string, HTMLInputElement | null>>({});

  const loadAll = async () => {
    const [u, a, ev, ent, aud, conf] = await Promise.all([
      api.listUnits(meet.id),
      api.listAthletes(meet.id),
      api.listEvents(meet.id),
      api.listEntries(meet.id),
      api.getAudit(meet.id),
      api.getConflicts(meet.id, 2),
    ]);
    setUnits(u);
    setAthletes(a);
    setEvents(ev);
    setEntries(ent);
    setAudit(aud);
    setConflicts(conf);
  };

  useEffect(() => {
    setPreview(loadDraft(`reg_preview_${meet.id}`));
    loadAll();
  }, [meet.id]);

  const setPreviewAndSave = (val: any) => {
    setPreview(val);
    if (val) saveDraft(draftPreviewKey, val);
    else clearDraft(draftPreviewKey);
  };

  const handleScanFolderPath = async () => {
    if (!folderPath.trim()) {
      onToast('请输入本地报名文件夹路径，或直接点击左侧「选择文件夹」弹窗选取', 'err');
      return;
    }
    setBusy(true);
    try {
      const res = await api.previewFolder(meet.id, folderPath.trim());
      setPreviewAndSave(res);
      onToast(`扫描完成：读取 ${res.stats.file_count} 份文件，共 ${res.stats.total_athletes} 名运动员`);
    } catch (e: any) {
      onToast(e.message, 'err');
    } finally {
      setBusy(false);
    }
  };

  const handleUploadFiles = async (fileList: FileList | null, appendToExisting = false) => {
    if (!fileList || fileList.length === 0) return;
    const valid = Array.from(fileList)
      .filter((f) => {
        const nm = f.name.toLowerCase();
        return !f.name.startsWith('~$') && (nm.endsWith('.xls') || nm.endsWith('.xlsx'));
      })
      .map((f) => ({
        file: f,
        relPath: (f as any).webkitRelativePath || f.name,
      }));
    if (valid.length === 0) {
      onToast('所选目录/文件中未找到 .xls 或 .xlsx 报名表', 'err');
      return;
    }
    setBusy(true);
    try {
      const res = await api.previewUpload(meet.id, valid, appendToExisting && preview ? preview : undefined);
      setPreviewAndSave(res);
      onToast(
        appendToExisting && preview
          ? `已追加 ${valid.length} 份文件，当前共 ${res.stats.file_count} 份文件、${res.stats.total_athletes} 名运动员`
          : `解析完成：读取 ${res.stats.file_count} 份文件，共 ${res.stats.total_athletes} 名运动员`
      );
    } catch (e: any) {
      onToast(e.message, 'err');
    } finally {
      setBusy(false);
    }
  };

  const handleRemovePreviewFile = async (fileName: string) => {
    if (!preview) return;
    setBusy(true);
    try {
      const res = await api.reauditImportPreview(meet.id, preview, [fileName]);
      setPreviewAndSave(res.preview || null);
      if (res.preview) {
        onToast(`已移除文件「${fileName}」，剩余 ${res.preview.stats.file_count} 份文件`);
      } else {
        onToast(`已移除最后一个文件「${fileName}」，待导入列表已清空`);
      }
    } catch (e: any) {
      onToast(e.message, 'err');
    } finally {
      setBusy(false);
    }
  };

  const handleClearPreview = () => {
    setPreviewAndSave(null);
    onToast('已撤销并清空待导入预审列表');
  };

  const handleCommit = async () => {
    if (!preview) return;
    setBusy(true);
    try {
      const res = await api.commitImport(meet.id, preview, replaceExisting, autoSplitRelays);
      setPreviewAndSave(null);
      await loadAll();
      await onMeetUpdated();
      onToast(`导入成功：${res.units_total} 个单位，${res.athletes_created} 名运动员，${res.entries_created} 条报项`);
      setSubTab('athletes');
    } catch (e: any) {
      onToast(e.message, 'err');
    } finally {
      setBusy(false);
    }
  };

  const saveAthleteModal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editAth) return;
    try {
      if (editAth.id) {
        await api.updateAthlete(meet.id, editAth.id, {
          unit_id: editAth.unit_id,
          name: editAth.name,
          student_id: editAth.student_id,
          bib_number: editAth.bib_number,
          gender: editAth.gender,
          is_exhibition: editAth.is_exhibition,
          remark: editAth.remark,
          event_ids: editAth.event_ids,
        });
        onToast('运动员信息与报项已更新');
      } else {
        await api.createAthlete(meet.id, editAth);
        onToast('运动员已添加');
      }
      setEditAth(null);
      await loadAll();
      await onMeetUpdated();
    } catch (err: any) {
      onToast(err.message, 'err');
    }
  };

  const handleUnitKeyDown = (e: React.KeyboardEvent<HTMLInputElement>, rowIdx: number, col: 'short' | 'base') => {
    if (e.key === 'ArrowDown' || e.key === 'Enter') {
      e.preventDefault();
      unitInputRefs.current[`${rowIdx + 1}_${col}`]?.focus();
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      unitInputRefs.current[`${rowIdx - 1}_${col}`]?.focus();
    } else if (e.key === 'ArrowRight' && col === 'short') {
      const inp = e.currentTarget;
      if (inp.selectionStart === inp.value.length) {
        e.preventDefault();
        unitInputRefs.current[`${rowIdx}_base`]?.focus();
      }
    } else if (e.key === 'ArrowLeft' && col === 'base') {
      const inp = e.currentTarget;
      if (inp.selectionStart === 0) {
        e.preventDefault();
        unitInputRefs.current[`${rowIdx}_short`]?.focus();
      }
    }
  };

  const filteredAthletes = athletes.filter((a) => {
    if (filterUnit && a.unit_id !== filterUnit) return false;
    if (filterExh === 'official' && a.is_exhibition) return false;
    if (filterExh === 'exh' && !a.is_exhibition) return false;
    if (searchQ.trim()) {
      const q = searchQ.trim().toLowerCase();
      return (
        a.name.toLowerCase().includes(q) ||
        a.unit_name.toLowerCase().includes(q) ||
        a.student_id.toLowerCase().includes(q) ||
        a.bib_number.toLowerCase().includes(q)
      );
    }
    return true;
  });

  const relayEntries = entries.filter((e) => e.is_relay_team);
  const indEvents = events.filter((e) => !e.is_relay && e.status !== 'cancelled');
  const relayEvents = events.filter((e) => e.is_relay && e.status !== 'cancelled');

  const suggestRelayLabel = (unitId: number, eventId: number) => {
    const unit = units.find((u) => u.id === unitId);
    const base = unit?.name || '';
    if (!base) return '';
    const existing = relayEntries.filter((r) => r.unit_id === unitId && r.event_id === eventId);
    if (existing.length === 0) return base;
    const suffixes = ['A队', 'B队', 'C队', 'D队', 'E队', 'F队'];
    const suf = suffixes[existing.length] || `${existing.length + 1}队`;
    return `${base}${suf}`;
  };

  const saveRelayModal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!relayModal) return;
    if (!relayModal.event_id || !relayModal.unit_id) {
      onToast('请选择接力项目和参赛单位', 'err');
      return;
    }
    try {
      if (relayModal.id) {
        await api.updateEntry(meet.id, relayModal.id, {
          event_id: relayModal.event_id,
          unit_id: relayModal.unit_id,
          relay_team_label: relayModal.relay_team_label.trim(),
          seed_time_str: relayModal.seed_time_str.trim(),
          is_exhibition: relayModal.is_exhibition,
        });
        onToast('接力队伍信息已更新');
      } else {
        await api.createEntry(meet.id, {
          event_id: relayModal.event_id,
          unit_id: relayModal.unit_id,
          is_relay_team: true,
          relay_team_label: relayModal.relay_team_label.trim(),
          relay_members: [],
          seed_time_str: relayModal.seed_time_str.trim(),
          is_exhibition: relayModal.is_exhibition,
          remark: relayModal.is_exhibition ? '测试' : '',
        });
        onToast('接力队伍已添加（棒次人选可在开赛前按需登记）');
      }
      setRelayModal(null);
      await loadAll();
      await onMeetUpdated();
    } catch (err: any) {
      onToast(err.message, 'err');
    }
  };

  return (
    <div className="space-y-4">
      {/* Live Audit Summary Strip */}
      {audit && audit.warnings?.length > 0 && (
        <div className="rounded-xl border border-amber-300 bg-amber-50 p-4">
          <div className="flex items-center justify-between gap-2 mb-2">
            <div className="flex items-center gap-2 font-bold text-amber-900 text-sm">
              <AlertTriangle className="w-4 h-4 text-amber-600" />
              <span>当前数据库报名规程审核预警（{audit.warnings.length} 条）</span>
            </div>
            <button onClick={loadAll} className="text-xs text-amber-800 hover:underline inline-flex items-center gap-1 cursor-pointer">
              <RefreshCw className="w-3 h-3" /> 重新检查
            </button>
          </div>
          <ul className="space-y-1 text-xs text-amber-900 list-disc pl-5">
            {audit.warnings.map((w: any, i: number) => (
              <li key={i} className={w.level === 'error' ? 'font-semibold text-rose-700' : ''}>
                {w.message}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Sub-tabs */}
      <div className="flex flex-wrap gap-2 bg-white p-1.5 rounded-xl border border-slate-200 w-fit">
        {[
          ['import', 'Excel 批量导入与清洗'],
          ['athletes', `运动员与报项 (${athletes.length})`],
          ['units', `参赛单位 (${units.length})`],
          ['relays', `接力队伍 (${relayEntries.length})`],
          ['conflicts', `兼项冲突统计 (${conflicts?.close_warnings?.length || 0}预警)`],
        ].map(([k, lbl]) => (
          <button
            key={k}
            onClick={() => setSubTab(k as any)}
            className={`px-3.5 py-2 rounded-lg text-sm font-medium transition cursor-pointer ${
              subTab === k ? 'bg-sky-600 text-white shadow-xs' : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            {lbl}
          </button>
        ))}
      </div>

      {/* TAB 1: BULK EXCEL IMPORT */}
      {subTab === 'import' && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Native Folder Picker + Optional Path */}
            <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
              <div className="flex items-center gap-2 font-bold text-slate-800">
                <FolderOpen className="w-5 h-5 text-sky-600" />
                <span>方式一：扫描报名表文件夹</span>
                <HelpTip
                  title="智能文件夹扫描"
                  text="点击「选择文件夹」将弹出系统文件管理器，选中存放所有单位报名表的根目录即可自动递归读取全部 .xls 和 .xlsx 文件（含多层子文件夹），自动去重、清洗项目别名与识别测试组。"
                />
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => folderInputRef.current?.click()}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-sky-600 hover:bg-sky-700 text-white text-sm font-semibold px-4 py-2 shadow-xs cursor-pointer disabled:opacity-50"
                >
                  <FolderOpen className="w-4 h-4" />
                  {busy ? '扫描解析中...' : '选择文件夹并扫描'}
                </button>
                <input
                  ref={folderInputRef}
                  type="file"
                  multiple
                  {...({ webkitdirectory: '', directory: '' } as any)}
                  className="hidden"
                  onChange={(e) => {
                    handleUploadFiles(e.target.files);
                    e.target.value = '';
                  }}
                />
                <span className="text-xs text-slate-400">支持 .xls / .xlsx</span>
              </div>
              <details className="text-xs text-slate-500 pt-1">
                <summary className="cursor-pointer hover:text-sky-700">或手动粘贴本机文件夹路径扫描</summary>
                <div className="flex gap-2 mt-2">
                  <input
                    value={folderPath}
                    onChange={(e) => setFolderPath(e.target.value)}
                    placeholder="例如：D:\比赛报名表文件夹"
                    className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-mono"
                  />
                  <button
                    onClick={handleScanFolderPath}
                    disabled={busy}
                    className="rounded-lg bg-slate-700 hover:bg-slate-800 text-white text-xs font-semibold px-3 py-1.5 cursor-pointer"
                  >
                    扫描
                  </button>
                </div>
              </details>
            </div>

            {/* File Upload */}
            <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3">
              <div className="flex items-center gap-2 font-bold text-slate-800">
                <Upload className="w-5 h-5 text-cyan-600" />
                <span>方式二：多选单个 Excel 报名表上传</span>
                <HelpTip text="兼容索美电子报名表 .xls 以及现代 .xlsx 格式，适合零星补交或少量单位手动选取上传。" />
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <label className="inline-flex items-center gap-2 rounded-lg bg-cyan-600 hover:bg-cyan-700 text-white text-sm font-semibold px-4 py-2 cursor-pointer">
                  <FileSpreadsheet className="w-4 h-4" />
                  选择 .xls / .xlsx 文件（可多选）
                  <input
                    type="file"
                    multiple
                    accept=".xls,.xlsx"
                    className="hidden"
                    onChange={(e) => {
                      handleUploadFiles(e.target.files);
                      e.target.value = '';
                    }}
                  />
                </label>
                <a
                  href={`/api/meets/${meet.id}/export/registration-template.xlsx`}
                  className="text-xs text-sky-700 hover:underline font-medium"
                >
                  下载标准电子报名表模板 (.xlsx)
                </a>
              </div>
            </div>
          </div>

          {/* Preview & Audit Report */}
          {preview && (
            <div className="bg-white rounded-2xl border-2 border-sky-200 p-5 space-y-5 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
                <div>
                  <h3 className="text-base font-bold text-slate-800">导入前清洗与规则审核预览</h3>
                  <div className="text-xs text-slate-500 mt-0.5">
                    读取 {preview.stats.file_count} 份文件 · {preview.stats.unit_count} 个单位 · 去重后{' '}
                    <span className="font-bold text-sky-700">{preview.stats.total_athletes}</span> 名运动员（正式组{' '}
                    {preview.stats.official_athletes} 人，测试组 {preview.stats.exhibition_athletes} 人，移除重复行{' '}
                    {preview.stats.duplicates_removed_count} 条）
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  <label className="inline-flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={replaceExisting}
                      onChange={(e) => setReplaceExisting(e.target.checked)}
                    />
                    清空旧报名并重新导入
                  </label>
                  <label className="inline-flex items-center gap-1.5 text-xs text-slate-700 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={autoSplitRelays}
                      onChange={(e) => setAutoSplitRelays(e.target.checked)}
                    />
                    <span>旧表接力超 4 人按每 4 人拆为多队</span>
                    <HelpTip text="接力现统一按参赛单位组队，导入时不绑定具体棒次人选（开赛前再可选登记）。开启此项时，若旧版报名表中同一单位有超 4 人勾报同一接力，自动拆为 A队、B队… 分别排道。" />
                  </label>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => appendFileInputRef.current?.click()}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-sky-300 bg-sky-50 hover:bg-sky-100 text-sky-800 text-xs font-semibold px-3 py-2 cursor-pointer disabled:opacity-50"
                  >
                    <FilePlus2 className="w-4 h-4" />
                    追加文件
                  </button>
                  <input
                    ref={appendFileInputRef}
                    type="file"
                    multiple
                    accept=".xls,.xlsx"
                    className="hidden"
                    onChange={(e) => {
                      handleUploadFiles(e.target.files, true);
                      e.target.value = '';
                    }}
                  />
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleClearPreview}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 hover:bg-rose-100 text-rose-700 text-xs font-semibold px-3.5 py-2 cursor-pointer disabled:opacity-50"
                  >
                    <Undo2 className="w-4 h-4" />
                    撤销清空
                  </button>
                  <button
                    onClick={handleCommit}
                    disabled={busy}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-bold px-5 py-2 shadow cursor-pointer disabled:opacity-50"
                  >
                    <CheckCircle2 className="w-4 h-4" />
                    确认清洗并导入系统
                  </button>
                </div>
              </div>

              {/* Uploaded / Staged File List with per-file cancel */}
              {preview.files?.length > 0 && (
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-700">
                      已暂存待导入文件清单（{preview.files.length} 份）
                    </span>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-2">
                    {preview.files.map((fr: any) => (
                      <div
                        key={fr.file}
                        className={`flex items-center justify-between gap-2 rounded-xl border px-3 py-2 text-xs ${
                          fr.status === 'error'
                            ? 'bg-rose-50 border-rose-200 text-rose-800'
                            : 'bg-slate-50 border-slate-200 text-slate-700'
                        }`}
                      >
                        <div className="min-w-0 flex-1">
                          <div className="font-semibold truncate flex items-center gap-1.5" title={fr.file}>
                            <FileSpreadsheet className="w-3.5 h-3.5 shrink-0 text-sky-600" />
                            <span className="truncate">{fr.file}</span>
                          </div>
                          <div className="text-[11px] text-slate-500 truncate mt-0.5">
                            {fr.status === 'error'
                              ? `读取失败：${fr.error || ''}`
                              : `${fr.units?.length ? fr.units.join('、') : '未识别单位'} · ${fr.raw_rows}人${
                                  fr.relay_rows ? ` / ${fr.relay_rows}项接力` : ''
                                }`}
                          </div>
                        </div>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleRemovePreviewFile(fr.file)}
                          title={`移除文件 ${fr.file}`}
                          className="shrink-0 inline-flex items-center gap-0.5 rounded-lg border border-slate-200 bg-white hover:border-rose-300 hover:bg-rose-50 hover:text-rose-700 px-2 py-1 text-[11px] font-medium text-slate-600 cursor-pointer disabled:opacity-40"
                        >
                          <X className="w-3 h-3" /> 移除
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Warnings */}
              {preview.warnings?.length > 0 && (
                <div className="space-y-1.5">
                  <div className="text-xs font-bold text-slate-700">审核与去重提示 ({preview.warnings.length})</div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                    {preview.warnings.map((w: any, idx: number) => (
                      <div
                        key={idx}
                        className={`text-xs px-3 py-2 rounded-lg border flex items-start gap-2 ${
                          w.level === 'error'
                            ? 'bg-rose-50 border-rose-200 text-rose-800'
                            : w.level === 'warning'
                            ? 'bg-amber-50 border-amber-200 text-amber-800'
                            : 'bg-sky-50 border-sky-200 text-sky-800'
                        }`}
                      >
                        {w.level === 'info' ? (
                          <Info className="w-4 h-4 shrink-0 mt-0.5" />
                        ) : (
                          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                        )}
                        <span>{w.message}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Event Counts Grid */}
              {preview.event_summary?.length > 0 && (
                <div>
                  <div className="text-xs font-bold text-slate-700 mb-2">各项目报名人数预览</div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-2">
                    {preview.event_summary.map((es: any) => (
                      <div
                        key={es.event_id}
                        className={`rounded-lg border p-2.5 text-xs ${
                          es.under_min ? 'bg-rose-50 border-rose-300' : 'bg-slate-50 border-slate-200'
                        }`}
                      >
                        <div className="font-semibold text-slate-800">
                          {es.event_no}. {es.gender === '男' || es.gender === '女' ? `${es.gender}子${es.name}` : es.name}
                        </div>
                        <div className="mt-1 flex items-center justify-between text-[11px]">
                          <span className={es.under_min ? 'text-rose-700 font-bold' : 'text-slate-600'}>
                            正式: {es.official_count}
                            {es.is_relay ? '队' : '人'}
                          </span>
                          {es.exhibition_count > 0 && (
                            <span className="text-amber-700 font-medium">测试: {es.exhibition_count}</span>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {preview.normalization_logs?.length > 0 && (
                <details className="text-xs text-slate-600">
                  <summary className="cursor-pointer font-semibold text-sky-700">
                    查看自动清洗的项目名称变体（{preview.normalization_logs.length} 条）
                  </summary>
                  <div className="mt-2 max-h-40 overflow-y-auto bg-slate-50 rounded-lg p-3 space-y-1 font-mono">
                    {preview.normalization_logs.map((n: any, i: number) => (
                      <div key={i}>
                        {n.unit_name} {n.name}: {n.changes.join(', ')}
                      </div>
                    ))}
                  </div>
                </details>
              )}
            </div>
          )}
        </div>
      )}

      {/* TAB 2: ATHLETES */}
      {subTab === 'athletes' && (
        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                <input
                  value={searchQ}
                  onChange={(e) => setSearchQ(e.target.value)}
                  placeholder="搜索姓名 / 学号 / 单位..."
                  className="pl-9 pr-3 py-1.5 rounded-lg border border-slate-300 text-sm w-56"
                />
              </div>
              <select
                value={filterUnit}
                onChange={(e) => setFilterUnit(Number(e.target.value))}
                className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
              >
                <option value={0}>全部单位 ({units.length})</option>
                {units.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name} ({u.total_count})
                  </option>
                ))}
              </select>
              <select
                value={filterExh}
                onChange={(e) => setFilterExh(e.target.value as any)}
                className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm"
              >
                <option value="all">全部组别</option>
                <option value="official">仅正式组</option>
                <option value="exh">仅测试组</option>
              </select>
            </div>

            <div className="flex gap-2 items-center">
              <button
                onClick={async () => {
                  const res = await api.autoBibs(meet.id);
                  await loadAll();
                  onToast(`已为 ${res.assigned} 名运动员自动分配号码`);
                }}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 hover:bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 cursor-pointer"
              >
                <Hash className="w-3.5 h-3.5 text-sky-600" />
                <span>自动编排号码</span>
                <HelpTip text="按代表队顺序自动为男女运动员生成连续 4 位运动员编号（如 0101、0151），适合需要张贴号码或印制参赛证的赛事。" />
              </button>
              <button
                onClick={() =>
                  setEditAth({
                    unit_id: units[0]?.id || 0,
                    name: '',
                    student_id: '',
                    bib_number: '',
                    gender: '男',
                    is_exhibition: false,
                    remark: '',
                    event_ids: [],
                  })
                }
                disabled={units.length === 0}
                className="inline-flex items-center gap-1 rounded-lg bg-sky-600 hover:bg-sky-700 text-white px-3 py-1.5 text-xs font-semibold cursor-pointer disabled:opacity-40"
              >
                <Plus className="w-3.5 h-3.5" /> 手工新增运动员
              </button>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b bg-slate-50 text-xs text-slate-600">
                  <th className="py-2 px-2 text-left">号码</th>
                  <th className="py-2 px-2 text-left">单位</th>
                  <th className="py-2 px-2 text-left">姓名</th>
                  <th className="py-2 px-2 text-center">性别</th>
                  <th className="py-2 px-2 text-left">学号/ID</th>
                  <th className="py-2 px-2 text-center">类型</th>
                  <th className="py-2 px-2 text-left">参赛项目</th>
                  <th className="py-2 px-2 text-right">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredAthletes.map((a) => (
                  <tr key={a.id} className={a.is_exhibition ? 'bg-amber-50/40' : 'hover:bg-slate-50/70'}>
                    <td className="py-2 px-2 font-mono text-xs text-slate-500">{a.bib_number || '-'}</td>
                    <td className="py-2 px-2 text-xs text-slate-700">{a.unit_name}</td>
                    <td className="py-2 px-2 font-semibold text-slate-900">{a.name}</td>
                    <td className="py-2 px-2 text-center text-xs">{a.gender}</td>
                    <td className="py-2 px-2 font-mono text-xs text-slate-500">{a.student_id || '-'}</td>
                    <td className="py-2 px-2 text-center">
                      {a.is_exhibition ? (
                        <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 font-semibold">
                          测试
                        </span>
                      ) : (
                        <span className="text-[11px] px-2 py-0.5 rounded-full bg-sky-50 text-sky-700">正式</span>
                      )}
                    </td>
                    <td className="py-2 px-2">
                      <div className="flex flex-wrap gap-1">
                        {a.entries.map((en, idx) => (
                          <span
                            key={idx}
                            className={`text-[11px] px-2 py-0.5 rounded border ${
                              en.is_relay
                                ? 'bg-indigo-50 border-indigo-200 text-indigo-700'
                                : 'bg-white border-slate-200 text-slate-700'
                            }`}
                          >
                            {en.event_name}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-2 px-2 text-right whitespace-nowrap">
                      <button
                        onClick={() => setEditAth({ ...a })}
                        className="p-1 text-slate-500 hover:text-sky-700 cursor-pointer"
                        title="编辑/改项"
                      >
                        <Edit3 className="w-4 h-4" />
                      </button>
                      <button
                        onClick={async () => {
                          if (!confirm(`确定删除运动员「${a.name}」及其所有报项？`)) return;
                          await api.deleteAthlete(meet.id, a.id);
                          await loadAll();
                          await onMeetUpdated();
                        }}
                        className="p-1 text-slate-400 hover:text-rose-600 cursor-pointer"
                        title="删除"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 3: UNITS */}
      {subTab === 'units' && (
        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
          <div className="flex items-center justify-between gap-3">
            <h3 className="font-bold text-slate-800">
              参赛单位与领队管理
              <HelpTip text="支持使用键盘上下左右方向键快速在简称和手动加减分格子间跳转，失焦自动保存。" />
            </h3>
            <div className="flex gap-2">
              <input
                value={newUnitName}
                onChange={(e) => setNewUnitName(e.target.value)}
                placeholder="新增参赛单位名称"
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm w-56"
              />
              <button
                onClick={async () => {
                  if (!newUnitName.trim()) return;
                  await api.createUnit(meet.id, { name: newUnitName.trim() });
                  setNewUnitName('');
                  await loadAll();
                  await onMeetUpdated();
                }}
                className="inline-flex items-center gap-1 rounded-lg bg-sky-600 text-white text-xs font-semibold px-3 py-1.5 cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" /> 添加单位
              </button>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b bg-slate-50 text-xs text-slate-600">
                  <th className="py-2 px-2 text-left">规范全称</th>
                  <th className="py-2 px-2 text-left">短名(窄表可选)</th>
                  <th className="py-2 px-2 text-center">男 / 女 / 合计</th>
                  <th className="py-2 px-2 text-left">领队 / 教练</th>
                  <th className="py-2 px-2 text-center">
                    手动加减分
                    <HelpTip text="默认 0。若现场遇特殊情况需给某单位加分（如体育道德风尚分）或扣分（如无故弃权扣 -2 分），直接在此输入正负数即可自动计入团体总分。" />
                  </th>
                  <th className="py-2 px-2 text-center">
                    团体总分资格
                    <HelpTip text="若发现冒名顶替等严重违规，可一键取消该单位团体总分资格。" />
                  </th>
                  <th className="py-2 px-2 text-right">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {units.map((u, idx) => (
                  <tr key={u.id} className={u.disqualified_team ? 'bg-rose-50/50' : ''}>
                    <td className="py-2 px-2 font-semibold text-slate-800">{u.name}</td>
                    <td className="py-2 px-2">
                      <input
                        ref={(el) => { unitInputRefs.current[`${idx}_short`] = el; }}
                        defaultValue={u.short_name}
                        onKeyDown={(e) => handleUnitKeyDown(e, idx, 'short')}
                        onBlur={async (e) => {
                          if (e.target.value !== u.short_name) {
                            await api.updateUnit(meet.id, u.id, { short_name: e.target.value });
                            await loadAll();
                          }
                        }}
                        className="rounded border border-slate-200 px-2 py-0.5 text-xs w-28"
                      />
                    </td>
                    <td className="py-2 px-2 text-center text-xs">
                      {u.men_count} / {u.women_count} / <b>{u.total_count}</b>
                      {u.exhibition_count > 0 && <span className="text-amber-600 ml-1">(测{u.exhibition_count})</span>}
                    </td>
                    <td className="py-2 px-2 text-xs text-slate-600">
                      {u.leader || '-'} / {u.coach || '-'}
                    </td>
                    <td className="py-2 px-2 text-center">
                      <input
                        ref={(el) => { unitInputRefs.current[`${idx}_base`] = el; }}
                        type="number"
                        step="0.5"
                        defaultValue={u.base_score || 0}
                        onKeyDown={(e) => handleUnitKeyDown(e, idx, 'base')}
                        onBlur={async (e) => {
                          const v = Number(e.target.value) || 0;
                          if (v !== (u.base_score || 0)) {
                            await api.updateUnit(meet.id, u.id, { base_score: v });
                            await loadAll();
                            onToast(`已更新「${u.name}」手动加减分为 ${v}`);
                          }
                        }}
                        className="rounded border border-slate-200 px-2 py-0.5 text-xs w-20 text-center font-mono"
                      />
                    </td>
                    <td className="py-2 px-2 text-center">
                      <button
                        onClick={async () => {
                          const next = !u.disqualified_team;
                          if (next && !confirm(`确认取消「${u.name}」的团体总分资格？`)) return;
                          await api.updateUnit(meet.id, u.id, {
                            disqualified_team: next,
                            disqualified_reason: next ? '取消团体总分资格' : '',
                          });
                          await loadAll();
                          onToast(next ? `已取消「${u.name}」团体总分资格` : `已恢复「${u.name}」团体总分资格`);
                        }}
                        className={`text-xs px-2 py-0.5 rounded-full border cursor-pointer ${
                          u.disqualified_team
                            ? 'bg-rose-100 border-rose-300 text-rose-700 font-semibold'
                            : 'bg-emerald-50 border-emerald-200 text-emerald-700'
                        }`}
                      >
                        {u.disqualified_team ? '已取消' : '正常计分'}
                      </button>
                    </td>
                    <td className="py-2 px-2 text-right">
                      <button
                        onClick={async () => {
                          if (!confirm(`确定删除单位「${u.name}」及下属所有运动员？`)) return;
                          await api.deleteUnit(meet.id, u.id);
                          await loadAll();
                          await onMeetUpdated();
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
          </div>
        </div>
      )}

      {/* TAB 4: RELAYS */}
      {subTab === 'relays' && (
        <div className="bg-white rounded-2xl border border-slate-200 p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="font-bold text-slate-800 inline-flex items-center gap-1.5">
                <span>接力报名队伍列表 ({relayEntries.length})</span>
                <HelpTip
                  title="接力以队伍为单位报名"
                  text={
                    '• 接力报名以参赛单位为主体，无需在报名阶段确定具体棒次人选，秩序册仅印制队伍名称。\n' +
                    '• 接力场次开赛前，可在此处或「成绩录入」页点击「登记棒次」从本单位本次已报名名单中选定 1–4 棒队员。\n' +
                    '• 棒次人选为可选项：不填则出成绩时仅显示队名；填写后出成绩时自动展示具体人选。'
                  }
                />
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                以参赛单位为单位报名接力，具体棒次人选可留空，开赛前再按需登记
              </p>
            </div>
            <button
              type="button"
              disabled={units.length === 0 || relayEvents.length === 0}
              onClick={() => {
                const defaultEvId = relayEvents[0]?.id || 0;
                const defaultUnitId = units[0]?.id || 0;
                setRelayModal({
                  event_id: defaultEvId,
                  unit_id: defaultUnitId,
                  relay_team_label: suggestRelayLabel(defaultUnitId, defaultEvId),
                  seed_time_str: '',
                  is_exhibition: false,
                });
              }}
              className="inline-flex items-center gap-1.5 rounded-xl bg-sky-600 hover:bg-sky-700 text-white text-xs font-semibold px-3.5 py-2 shadow-xs cursor-pointer disabled:opacity-40"
            >
              <Plus className="w-4 h-4" /> 手动添加接力队
            </button>
          </div>
          {relayEvents.length === 0 && (
            <div className="rounded-xl bg-amber-50 border border-amber-200 px-4 py-3 text-xs text-amber-900">
              当前赛程中暂无接力项目，请先在「赛事设置 → 场次、组别与赛程」中添加接力项目。
            </div>
          )}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b bg-slate-50 text-xs text-slate-600">
                  <th className="py-2 px-3 text-left">接力项目</th>
                  <th className="py-2 px-3 text-left">队伍名称</th>
                  <th className="py-2 px-3 text-left">参赛单位</th>
                  <th className="py-2 px-3 text-center">类型</th>
                  <th className="py-2 px-3 text-left">棒次人选（可选·开赛前登记）</th>
                  <th className="py-2 px-3 text-right">操作</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {relayEntries.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-8 text-center text-xs text-slate-400">
                      暂无接力报名队伍，点击右上角「手动添加接力队」或通过 Excel 批量导入。
                    </td>
                  </tr>
                ) : (
                  relayEntries.map((re) => (
                    <tr key={re.id} className={re.is_exhibition ? 'bg-amber-50/40' : 'hover:bg-slate-50/60'}>
                      <td className="py-2.5 px-3 font-medium">{re.event_name}</td>
                      <td className="py-2.5 px-3 font-semibold text-slate-900">
                        {re.relay_team_label || re.unit_name}
                        {re.seed_time_str && (
                          <span className="ml-2 text-[11px] font-mono text-slate-400">报名 {re.seed_time_str}</span>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-xs text-slate-600">{re.unit_name}</td>
                      <td className="py-2.5 px-3 text-center">
                        {re.is_exhibition ? (
                          <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 font-semibold">测试</span>
                        ) : (
                          <span className="text-[11px] px-2 py-0.5 rounded-full bg-sky-50 text-sky-700">正式</span>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-xs text-slate-700">
                        {re.relay_members.length > 0 ? (
                          <div className="flex flex-wrap items-center gap-1">
                            {re.relay_members.map((m, idx) => (
                              <span
                                key={idx}
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-indigo-50 border border-indigo-200 text-indigo-800 text-[11px]"
                              >
                                <span className="text-indigo-500 font-semibold">{m.leg || idx + 1}棒</span>
                                <span>{m.name}</span>
                              </span>
                            ))}
                          </div>
                        ) : (
                          <span className="text-slate-400 italic">未登记（开赛前可选填，出成绩仅显队名）</span>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-right whitespace-nowrap space-x-1.5">
                        <button
                          type="button"
                          onClick={() => setLineupTarget(re)}
                          className={`inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded-lg border font-medium cursor-pointer ${
                            re.relay_members.length > 0
                              ? 'border-indigo-200 bg-indigo-50 hover:bg-indigo-100 text-indigo-800'
                              : 'border-sky-200 bg-sky-50 hover:bg-sky-100 text-sky-800'
                          }`}
                        >
                          <Users className="w-3.5 h-3.5" />
                          {re.relay_members.length > 0 ? '修改棒次' : '登记棒次'}
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            setRelayModal({
                              id: re.id,
                              event_id: re.event_id,
                              unit_id: re.unit_id,
                              relay_team_label: re.relay_team_label || re.unit_name,
                              seed_time_str: re.seed_time_str || '',
                              is_exhibition: re.is_exhibition,
                            })
                          }
                          className="p-1 text-slate-500 hover:text-sky-700 cursor-pointer"
                          title="编辑接力队信息"
                        >
                          <Edit3 className="w-4 h-4 inline" />
                        </button>
                        {re.relay_members.length > 4 && (
                          <button
                            type="button"
                            onClick={async () => {
                              await api.splitRelay(meet.id, re.id, 4);
                              await loadAll();
                              onToast('已按每 4 人拆分为多支接力队');
                            }}
                            className="inline-flex items-center gap-1 text-xs px-2.5 py-1 rounded-lg bg-amber-100 hover:bg-amber-200 text-amber-900 font-semibold cursor-pointer"
                          >
                            <Split className="w-3.5 h-3.5" /> 拆队
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={async () => {
                            if (!confirm(`确定删除接力报名队「${re.relay_team_label || re.unit_name}」？`)) return;
                            await api.deleteEntry(meet.id, re.id);
                            await loadAll();
                            await onMeetUpdated();
                          }}
                          className="p-1 text-slate-400 hover:text-rose-600 cursor-pointer"
                          title="删除"
                        >
                          <Trash2 className="w-4 h-4 inline" />
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 5: CONFLICTS */}
      {subTab === 'conflicts' && conflicts && (
        <div className="space-y-4">
          <div className="bg-white rounded-2xl border border-slate-200 p-5">
            <h3 className="font-bold text-slate-800 mb-1">
              紧邻赛程兼项预警（间隔 ≤ 2 个项目，共 {conflicts.close_warnings.length} 人次）
              <HelpTip text="同一名运动员兼报的两个项目如果赛程序号相距过近，容易导致体能恢复不足或检录冲突。可在「场次、组别与赛程」中调整项目先后顺序。" />
            </h3>
            <p className="text-xs text-slate-500 mb-3">
              全赛共 {conflicts.multi_event_athlete_count} 名兼项运动员。
            </p>
            {conflicts.close_warnings.length === 0 ? (
              <div className="text-sm text-emerald-700 bg-emerald-50 rounded-xl p-4">
                当前赛程顺序下没有间隔 ≤ 2 项的紧邻兼项冲突。
              </div>
            ) : (
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b bg-slate-50 text-xs text-slate-600">
                    <th className="py-2 px-3 text-left">姓名</th>
                    <th className="py-2 px-3 text-left">单位</th>
                    <th className="py-2 px-3 text-left">前一项</th>
                    <th className="py-2 px-3 text-left">后一项</th>
                    <th className="py-2 px-3 text-center">项目间隔</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {conflicts.close_warnings.map((w: any, i: number) => (
                    <tr key={i} className={w.event_gap === 1 ? 'bg-rose-50/50' : ''}>
                      <td className="py-2 px-3 font-semibold">{w.athlete_name}</td>
                      <td className="py-2 px-3 text-xs text-slate-600">{w.unit_name}</td>
                      <td className="py-2 px-3 text-xs">第{w.event1_no}项 {w.event1_name}</td>
                      <td className="py-2 px-3 text-xs">第{w.event2_no}项 {w.event2_name}</td>
                      <td className="py-2 px-3 text-center">
                        <span
                          className={`text-xs px-2 py-0.5 rounded-full font-semibold ${
                            w.event_gap === 1 ? 'bg-rose-100 text-rose-700' : 'bg-amber-100 text-amber-800'
                          }`}
                        >
                          间隔 {w.event_gap} 项
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          <div className="bg-white rounded-2xl border border-slate-200 p-5">
            <h3 className="font-bold text-slate-800 mb-3">项目兼项交叉汇总 ({conflicts.pairs.length} 对)</h3>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              {conflicts.pairs.map((p: any, idx: number) => (
                <div key={idx} className="rounded-xl border border-slate-200 p-3 text-xs">
                  <div className="flex items-center justify-between font-semibold text-slate-800">
                    <span>
                      [{p.event1_no}] {p.event1_name} ⇄ [{p.event2_no}] {p.event2_name}
                    </span>
                    <span className="px-2 py-0.5 rounded-full bg-sky-100 text-sky-800">{p.count}人兼项</span>
                  </div>
                  <div className="text-slate-500 mt-1">{p.athletes.join('、')}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Athlete Create/Edit Modal */}
      {editAth && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4">
          <form onSubmit={saveAthleteModal} className="bg-white rounded-2xl max-w-xl w-full p-6 shadow-xl space-y-4 max-h-[90vh] overflow-y-auto">
            <h3 className="text-lg font-bold text-slate-800">{editAth.id ? '编辑运动员与改项' : '手工新增运动员'}</h3>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">单位 *</label>
                <select
                  value={editAth.unit_id}
                  onChange={(e) => setEditAth({ ...editAth, unit_id: Number(e.target.value) })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  {units.map((u) => (
                    <option key={u.id} value={u.id}>{u.name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">姓名 *</label>
                <input
                  required
                  value={editAth.name}
                  onChange={(e) => setEditAth({ ...editAth, name: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">性别</label>
                <select
                  value={editAth.gender}
                  onChange={(e) => {
                    const nextGender = e.target.value;
                    const validIds = new Set(
                      indEvents.filter((ev) => ev.gender === nextGender || ev.gender === '混合').map((ev) => ev.id)
                    );
                    setEditAth({
                      ...editAth,
                      gender: nextGender,
                      event_ids: (editAth.event_ids || []).filter((id: number) => validIds.has(id)),
                    });
                  }}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="男">男</option>
                  <option value="女">女</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">学号 / ID</label>
                <input
                  value={editAth.student_id}
                  onChange={(e) => setEditAth({ ...editAth, student_id: e.target.value })}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>
            <label className="inline-flex items-center gap-2 text-sm text-amber-900 cursor-pointer">
              <input
                type="checkbox"
                checked={editAth.is_exhibition}
                onChange={(e) => setEditAth({ ...editAth, is_exhibition: e.target.checked })}
              />
              标记为「测试组」（不计名次和分数，排道时放在最后一组紧邻高编号边道）
            </label>

            <div>
              <div className="text-xs font-semibold text-slate-600 mb-2">
                勾选个人参赛项目（仅显示{editAth.gender}子项目）：
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                {indEvents
                  .filter((ev) => ev.gender === editAth.gender)
                  .map((ev) => {
                    const checked = (editAth.event_ids || []).includes(ev.id);
                    return (
                      <label
                        key={ev.id}
                        className={`flex items-center gap-2 p-2 rounded-lg border text-xs cursor-pointer ${
                          checked ? 'bg-sky-50 border-sky-400 text-sky-900 font-semibold' : 'border-slate-200'
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => {
                            const cur: number[] = editAth.event_ids || [];
                            const next = e.target.checked ? [...cur, ev.id] : cur.filter((x) => x !== ev.id);
                            setEditAth({ ...editAth, event_ids: next });
                          }}
                        />
                        <span>{ev.name}</span>
                      </label>
                    );
                  })}
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setEditAth(null)}
                className="px-4 py-2 rounded-lg border border-slate-300 text-sm cursor-pointer"
              >
                取消
              </button>
              <button
                type="submit"
                className="px-4 py-2 rounded-lg bg-sky-600 text-white text-sm font-semibold hover:bg-sky-700 cursor-pointer"
              >
                保存
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Relay Team Create / Edit Modal */}
      {relayModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4">
          <form
            onSubmit={saveRelayModal}
            className="bg-white rounded-2xl max-w-md w-full p-6 shadow-xl space-y-4"
          >
            <h3 className="text-lg font-bold text-slate-800">
              {relayModal.id ? '编辑接力报名队' : '手动添加接力队伍'}
            </h3>
            <div className="space-y-3">
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">接力项目 *</label>
                <select
                  value={relayModal.event_id}
                  onChange={(e) => {
                    const nextEvId = Number(e.target.value);
                    setRelayModal((prev) =>
                      prev
                        ? {
                            ...prev,
                            event_id: nextEvId,
                            relay_team_label: prev.id
                              ? prev.relay_team_label
                              : suggestRelayLabel(prev.unit_id, nextEvId),
                          }
                        : null
                    );
                  }}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  {relayEvents.map((ev) => (
                    <option key={ev.id} value={ev.id}>
                      第 {ev.event_no} 项 · {ev.full_name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">参赛单位 *</label>
                <select
                  value={relayModal.unit_id}
                  onChange={(e) => {
                    const nextUnitId = Number(e.target.value);
                    setRelayModal((prev) =>
                      prev
                        ? {
                            ...prev,
                            unit_id: nextUnitId,
                            relay_team_label: prev.id
                              ? prev.relay_team_label
                              : suggestRelayLabel(nextUnitId, prev.event_id),
                          }
                        : null
                    );
                  }}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                >
                  {units.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  队伍名称（秩序册/成绩表展示，同单位多队可加 A队/B队）
                </label>
                <input
                  required
                  value={relayModal.relay_team_label}
                  onChange={(e) => setRelayModal({ ...relayModal, relay_team_label: e.target.value })}
                  placeholder="例如：材料科学与工程学院 / A队"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-600 mb-1">
                  报名成绩（可选，如 1:52.30，不填则随机抽道）
                </label>
                <input
                  value={relayModal.seed_time_str}
                  onChange={(e) => setRelayModal({ ...relayModal, seed_time_str: e.target.value })}
                  placeholder="可选，例如 1:52.30"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
                />
              </div>
              <label className="inline-flex items-center gap-2 text-xs text-amber-900 cursor-pointer">
                <input
                  type="checkbox"
                  checked={relayModal.is_exhibition}
                  onChange={(e) => setRelayModal({ ...relayModal, is_exhibition: e.target.checked })}
                />
                标记为「测试组」（不计名次和分数，排在最后一组高编号边道）
              </label>
              {!relayModal.id && (
                <div className="rounded-xl bg-slate-50 border border-slate-200 px-3 py-2 text-xs text-slate-600">
                  无需在报名时指定具体队员，秩序册仅显示队伍名称；开赛前可随时点击「登记棒次」补充具体人选。
                </div>
              )}
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setRelayModal(null)}
                className="px-4 py-2 rounded-lg border border-slate-300 text-sm cursor-pointer"
              >
                取消
              </button>
              <button
                type="submit"
                className="px-4 py-2 rounded-lg bg-sky-600 text-white text-sm font-semibold hover:bg-sky-700 cursor-pointer"
              >
                {relayModal.id ? '保存修改' : '确认添加'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Optional Relay Lineup Modal */}
      {lineupTarget && (
        <RelayLineupModal
          meetId={meet.id}
          entryId={lineupTarget.id}
          teamLabel={lineupTarget.relay_team_label || lineupTarget.unit_name}
          unitId={lineupTarget.unit_id}
          unitName={lineupTarget.unit_name}
          eventName={lineupTarget.event_name}
          eventGender={lineupTarget.event_gender || '混合'}
          relaySize={lineupTarget.event_relay_size || 4}
          initialMembers={lineupTarget.relay_members || []}
          unitAthletes={athletes.filter((a) => a.unit_id === lineupTarget.unit_id)}
          onClose={() => setLineupTarget(null)}
          onSaved={async () => {
            await loadAll();
            await onMeetUpdated();
          }}
          onToast={onToast}
        />
      )}
    </div>
  );
};
