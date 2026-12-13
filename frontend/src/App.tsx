import React, { useEffect, useState } from 'react';
import {
  ClipboardList,
  FileOutput,
  LayoutDashboard,
  Settings,
  Shuffle,
  Timer,
  Trophy,
  Waves,
} from 'lucide-react';
import { api } from './api';
import { Meet } from './types';
import { DashboardPage } from './pages/DashboardPage';
import { SetupPage } from './pages/SetupPage';
import { RegistrationPage } from './pages/RegistrationPage';
import { SeedingPage } from './pages/SeedingPage';
import { ResultsPage } from './pages/ResultsPage';
import { StandingsPage } from './pages/StandingsPage';
import { ExportsPage } from './pages/ExportsPage';
import { PrintMode, PrintView } from './pages/PrintView';

const NAV_ITEMS = [
  { id: 'dashboard', label: '概览与赛事', icon: LayoutDashboard },
  { id: 'setup', label: '赛事与规则', icon: Settings },
  { id: 'registration', label: '报名与审核', icon: ClipboardList },
  { id: 'seeding', label: '分组排道', icon: Shuffle },
  { id: 'results', label: '成绩录入', icon: Timer },
  { id: 'standings', label: '总分与奖牌', icon: Trophy },
  { id: 'exports', label: '文档导出与奖状', icon: FileOutput },
];

export default function App() {
  const [meets, setMeets] = useState<Meet[]>([]);
  const [activeMeetId, setActiveMeetId] = useState<number>(0);
  const [tab, setTab] = useState<string>('dashboard');
  const [toast, setToast] = useState<{ msg: string; type: 'ok' | 'err' } | null>(null);
  const [printState, setPrintState] = useState<{
    mode: PrintMode;
    eventId?: number;
    scope?: string;
    maxRank?: number;
  } | null>(null);

  const showToast = (msg: string, type: 'ok' | 'err' = 'ok') => {
    setToast({ msg, type });
    setTimeout(() => {
      setToast((cur) => (cur?.msg === msg ? null : cur));
    }, 3600);
  };

  const refreshMeets = async (selectId?: number) => {
    try {
      const list = await api.listMeets();
      setMeets(list);
      if (selectId) {
        setActiveMeetId(selectId);
      } else if (list.length > 0 && !list.some((m) => m.id === activeMeetId)) {
        setActiveMeetId(list[0].id);
      } else if (list.length === 0) {
        setActiveMeetId(0);
      }
    } catch (e: any) {
      showToast(e.message, 'err');
    }
  };

  useEffect(() => {
    refreshMeets();
  }, []);

  // Auto-reload if the local SwimMatric server was updated & restarted while this browser tab stayed open
  useEffect(() => {
    let initialBuildId: string | null = null;
    const checkBuild = async () => {
      try {
        const res = await fetch('/api/health', { cache: 'no-store' });
        if (!res.ok) return;
        const data = await res.json();
        const bid = data?.build_id;
        if (!bid) return;
        if (initialBuildId === null) {
          initialBuildId = bid;
        } else if (bid !== initialBuildId) {
          window.location.reload();
        }
      } catch {
        // Ignore transient disconnect while server restarts
      }
    };
    checkBuild();
    const onFocus = () => checkBuild();
    window.addEventListener('focus', onFocus);
    return () => window.removeEventListener('focus', onFocus);
  }, []);

  const activeMeet = meets.find((m) => m.id === activeMeetId) || null;

  if (printState && activeMeet) {
    return (
      <PrintView
        meetId={activeMeet.id}
        mode={printState.mode}
        eventId={printState.eventId}
        scope={printState.scope}
        maxRank={printState.maxRank}
        onClose={() => setPrintState(null)}
      />
    );
  }

  return (
    <div className="min-h-screen flex bg-slate-50 text-slate-900">
      {/* Sidebar */}
      <aside className="w-60 shrink-0 bg-slate-900 text-slate-100 flex flex-col border-r border-slate-800 sticky top-0 h-screen">
        <div className="p-4 border-b border-slate-800 flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-sky-400 to-cyan-600 flex items-center justify-center shadow">
            <Waves className="w-5 h-5 text-white" />
          </div>
          <div>
            <div className="font-bold text-base tracking-tight text-white">SwimMatric</div>
            <div className="text-[11px] text-slate-400">开源游泳编排系统</div>
          </div>
        </div>

        {/* Active Meet Switcher */}
        <div className="px-3 py-3 border-b border-slate-800">
          <div className="text-[10px] uppercase tracking-wider text-slate-400 px-1 mb-1">当前赛事</div>
          <select
            value={activeMeetId}
            onChange={(e) => setActiveMeetId(Number(e.target.value))}
            className="w-full rounded-lg bg-slate-800 border border-slate-700 text-xs text-slate-100 px-2.5 py-2 focus:outline-none focus:border-sky-500"
          >
            {meets.length === 0 && <option value={0}>暂无赛事</option>}
            {meets.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </div>

        {/* Nav */}
        <nav className="flex-1 p-2.5 space-y-1 overflow-y-auto">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const disabled = item.id !== 'dashboard' && !activeMeet;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                disabled={disabled}
                onClick={() => setTab(item.id)}
                className={`w-full flex items-center gap-2.5 px-3 py-2.5 rounded-xl text-sm font-medium transition cursor-pointer disabled:opacity-35 disabled:cursor-not-allowed ${
                  active
                    ? 'bg-sky-600 text-white shadow-sm'
                    : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="p-3 border-t border-slate-800 text-[11px] text-slate-400">
          MIT Open Source · v1.0.1
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 min-w-0 p-6 max-w-[1600px] mx-auto w-full">
        {tab === 'dashboard' && (
          <DashboardPage
            meets={meets}
            activeMeet={activeMeet}
            onSelectMeet={setActiveMeetId}
            onRefreshMeets={refreshMeets}
            onNavigate={setTab}
            onToast={showToast}
          />
        )}
        {tab === 'setup' && activeMeet && (
          <SetupPage meet={activeMeet} onMeetUpdated={() => refreshMeets(activeMeet.id)} onToast={showToast} />
        )}
        {tab === 'registration' && activeMeet && (
          <RegistrationPage meet={activeMeet} onMeetUpdated={() => refreshMeets(activeMeet.id)} onToast={showToast} />
        )}
        {tab === 'seeding' && activeMeet && (
          <SeedingPage
            meet={activeMeet}
            onMeetUpdated={() => refreshMeets(activeMeet.id)}
            onOpenPrint={(mode, eventId) => setPrintState({ mode, eventId })}
            onToast={showToast}
          />
        )}
        {tab === 'results' && activeMeet && (
          <ResultsPage
            meet={activeMeet}
            onMeetUpdated={() => refreshMeets(activeMeet.id)}
            onOpenPrint={(mode, eventId) => setPrintState({ mode, eventId })}
            onToast={showToast}
          />
        )}
        {tab === 'standings' && activeMeet && (
          <StandingsPage
            meet={activeMeet}
            onOpenPrint={(mode) => setPrintState({ mode })}
            onToast={showToast}
          />
        )}
        {tab === 'exports' && activeMeet && (
          <ExportsPage
            meet={activeMeet}
            onMeetUpdated={() => refreshMeets(activeMeet.id)}
            onOpenPrint={(mode, eventId, extra) =>
              setPrintState({ mode, eventId, scope: extra?.scope, maxRank: extra?.maxRank })
            }
            onToast={showToast}
          />
        )}
      </main>

      {/* Toast Notification */}
      {toast && (
        <div
          className={`fixed bottom-5 right-5 z-50 px-4 py-3 rounded-xl shadow-lg text-sm font-semibold border transition ${
            toast.type === 'err'
              ? 'bg-rose-600 text-white border-rose-700'
              : 'bg-slate-900 text-white border-slate-700'
          }`}
        >
          {toast.msg}
        </div>
      )}
    </div>
  );
}
