import React, { useMemo, useState } from 'react';
import { RotateCcw, Users, X } from 'lucide-react';
import { api } from '../api';
import { AthleteItem } from '../types';

interface Props {
  meetId: number;
  entryId: number;
  teamLabel: string;
  unitId: number;
  unitName: string;
  eventName: string;
  eventGender: string;
  relaySize?: number;
  initialMembers: Array<{ athlete_id?: number; name: string; student_id?: string; leg?: number }>;
  unitAthletes: AthleteItem[];
  onClose: () => void;
  onSaved: () => Promise<void>;
  onToast: (msg: string, type?: 'ok' | 'err') => void;
}

export const RelayLineupModal: React.FC<Props> = ({
  meetId,
  entryId,
  teamLabel,
  unitName,
  eventName,
  eventGender,
  relaySize = 4,
  initialMembers,
  unitAthletes,
  onClose,
  onSaved,
  onToast,
}) => {
  const slotCount = Math.max(2, relaySize || 4);
  const [legs, setLegs] = useState<Array<number | ''>>(() => {
    const arr: Array<number | ''> = Array(slotCount).fill('');
    (initialMembers || []).forEach((m, idx) => {
      const slot = m.leg && m.leg >= 1 && m.leg <= slotCount ? m.leg - 1 : idx;
      if (slot >= 0 && slot < slotCount && m.athlete_id) {
        arr[slot] = m.athlete_id;
      }
    });
    return arr;
  });
  const [saving, setSaving] = useState(false);

  const eligibleAthletes = useMemo(() => {
    return unitAthletes.filter((a) => {
      if (eventGender === '男' || eventGender === '女') {
        return a.gender === eventGender;
      }
      return true;
    });
  }, [unitAthletes, eventGender]);

  const selectedSet = new Set(legs.filter((v): v is number => typeof v === 'number'));

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payloadMembers: Array<{ athlete_id: number; leg: number }> = [];
      legs.forEach((aid, idx) => {
        if (typeof aid === 'number') {
          payloadMembers.push({ athlete_id: aid, leg: idx + 1 });
        }
      });
      await api.updateEntry(meetId, entryId, { relay_members: payloadMembers });
      await onSaved();
      onToast(
        payloadMembers.length > 0
          ? `已保存「${teamLabel}」棒次名单（共 ${payloadMembers.length} 棒）`
          : `已清空「${teamLabel}」棒次名单（成绩表将仅显示队名）`
      );
      onClose();
    } catch (err: any) {
      onToast(err.message, 'err');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4">
      <form
        onSubmit={handleSave}
        className="bg-white rounded-2xl max-w-lg w-full p-6 shadow-xl space-y-4 max-h-[90vh] overflow-y-auto"
      >
        <div className="flex items-start justify-between gap-2">
          <div>
            <h3 className="text-base font-bold text-slate-800 flex items-center gap-2">
              <Users className="w-4 h-4 text-sky-600" />
              <span>登记 / 修改接力棒次名单（可选）</span>
            </h3>
            <p className="text-xs text-slate-500 mt-1">
              {eventName} · <b className="text-slate-700">{teamLabel}</b>（{unitName}）
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="rounded-xl bg-sky-50 border border-sky-200 px-3 py-2 text-xs text-sky-900 leading-relaxed">
          仅可从本单位本次已报名运动员名单中选择
          {eventGender === '男' || eventGender === '女' ? `（已按${eventGender}子项目自动过滤）` : ''}。
          如果不填或全部留空，出成绩时将只显示队伍名称；填写后将在实时预览、成绩公告单、成绩册和奖状中按棒次显示具体队员。
        </div>

        {eligibleAthletes.length === 0 ? (
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
            「{unitName}」暂无符合性别要求（{eventGender}）的已报名运动员。请先在「运动员与报项」页添加该单位运动员。
          </div>
        ) : (
          <div className="space-y-2.5">
            {legs.map((aid, idx) => (
              <div key={idx} className="flex items-center gap-3">
                <span className="w-16 shrink-0 text-xs font-bold text-slate-700 text-right">
                  第 {idx + 1} 棒
                </span>
                <select
                  value={aid}
                  onChange={(e) => {
                    const val = e.target.value ? Number(e.target.value) : '';
                    setLegs((prev) => prev.map((x, i) => (i === idx ? val : x)));
                  }}
                  className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm bg-white"
                >
                  <option value="">— 不指定 / 留空 —</option>
                  {eligibleAthletes.map((a) => {
                    const usedElsewhere = selectedSet.has(a.id) && aid !== a.id;
                    return (
                      <option key={a.id} value={a.id} disabled={usedElsewhere}>
                        {a.name}
                        {eventGender === '混合' ? ` (${a.gender})` : ''}
                        {a.student_id ? ` · ${a.student_id}` : ''}
                        {a.is_exhibition ? ' [测试]' : ''}
                        {usedElsewhere ? ' (已选)' : ''}
                      </option>
                    );
                  })}
                </select>
              </div>
            ))}
          </div>
        )}

        <div className="flex items-center justify-between pt-2 border-t border-slate-100">
          <button
            type="button"
            onClick={() => setLegs(Array(slotCount).fill(''))}
            className="inline-flex items-center gap-1 text-xs text-slate-500 hover:text-rose-600 cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5" /> 清空全部棒次
          </button>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-lg border border-slate-300 text-sm cursor-pointer"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-4 py-2 rounded-lg bg-sky-600 hover:bg-sky-700 text-white text-sm font-semibold cursor-pointer disabled:opacity-50"
            >
              {saving ? '保存中...' : '保存棒次名单'}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
};
