import React, { useState } from 'react';
import {
  Activity,
  AlertOctagon,
  ArrowRight,
  Bug,
  CheckSquare,
  Database,
  FileText,
  Inbox,
  Loader2,
  Plus,
  Sparkles,
} from 'lucide-react';
import { StatusBadge } from '../components/StatusBadge';
import type { HealthState, OverviewResponse, UserRole } from '../types';

export type PageKey =
  | 'overview'
  | 'new-request'
  | 'issue-workspace'
  | 'prd-workspace'
  | 'tickets'
  | 'knowledge'
  | 'audit'
  | 'admin';

interface Props {
  overview: OverviewResponse | null;
  health: HealthState | null;
  loading: boolean;
  error: string | null;
  userRole: UserRole;
  onNavigate: (page: PageKey) => void;
  onOpenRequest: (requestId: string, targetPage?: PageKey) => void;
  onSeedDemo: () => Promise<void>;
}

export const OverviewPage: React.FC<Props> = ({
  overview,
  health,
  loading,
  error,
  userRole,
  onNavigate,
  onOpenRequest,
  onSeedDemo,
}) => {
  const [seeding, setSeeding] = useState(false);
  const [seedMessage, setSeedMessage] = useState<string | null>(null);

  if (loading && !overview) {
    return (
      <div className="flex items-center justify-center h-64 text-sm text-zinc-500 gap-2">
        <Loader2 className="w-4 h-4 animate-spin" /> Loading workspace metrics...
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-xl border border-rose-200 dark:border-rose-500/30 bg-rose-50 dark:bg-rose-500/10 p-5 text-sm text-rose-700 dark:text-rose-300">
        Failed to load overview metrics: {error}
      </div>
    );
  }

  const counts = overview?.counts ?? {
    total_requests: 0,
    open_bugs: 0,
    pending_approvals: 0,
    total_prds: 0,
    open_conflicts: 0,
    escalated_tickets: 0,
  };

  const kpis = [
    { label: 'Total Requests', value: counts.total_requests, icon: <Inbox className="w-4 h-4 text-indigo-500" />, page: 'new-request' as PageKey },
    { label: 'Open Bugs', value: counts.open_bugs, icon: <Bug className="w-4 h-4 text-rose-500" />, page: 'issue-workspace' as PageKey },
    { label: 'Pending Approvals', value: counts.pending_approvals, icon: <CheckSquare className="w-4 h-4 text-amber-500" />, page: 'prd-workspace' as PageKey },
    { label: 'PRDs', value: counts.total_prds, icon: <FileText className="w-4 h-4 text-sky-500" />, page: 'prd-workspace' as PageKey },
    { label: 'Open Conflicts', value: counts.open_conflicts, icon: <AlertOctagon className="w-4 h-4 text-orange-500" />, page: 'prd-workspace' as PageKey },
  ];

  const roleTitle =
    userRole === 'requester'
      ? 'Requester Dashboard'
      : userRole === 'developer'
      ? 'Developer Dashboard'
      : userRole === 'manager'
      ? 'Manager Dashboard'
      : 'Platform Overview';

  const roleSubtitle =
    userRole === 'requester'
      ? 'Submit requests, answer AI clarifications, and track your own active issues.'
      : userRole === 'developer'
      ? 'Investigate bugs with sandbox tools, run isolated Pytest suites, author PRDs, and manage tickets.'
      : userRole === 'manager'
      ? 'Review proposed patches and PRDs, resolve stakeholder conflicts, and approve high-risk changes.'
      : 'Monitor overall platform activity across requests, PRDs, tickets, and audit trails.';

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-50">{roleTitle}</h2>
          <p className="text-sm text-zinc-500 dark:text-zinc-400">
            {roleSubtitle} Model: <span className="font-mono">{health?.gemini_model || 'gemini-3.1-flash-lite'}</span>{' '}
            ({health?.gemini_configured ? 'Gemini connected' : 'GEMINI_API_KEY not set'}).
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {counts.total_requests === 0 && (
            <button
              type="button"
              disabled={seeding || userRole === 'requester'}
              title={userRole === 'requester' ? 'Switch to developer or manager role to load demo data' : 'Populate explicit demo requests'}
              onClick={async () => {
                setSeeding(true);
                setSeedMessage(null);
                try {
                  await onSeedDemo();
                  setSeedMessage('Loaded demo requests into SQLite.');
                } catch (err) {
                  setSeedMessage(err instanceof Error ? err.message : 'Demo seed failed');
                } finally {
                  setSeeding(false);
                }
              }}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 hover:bg-zinc-100 dark:hover:bg-zinc-800 text-xs font-medium text-zinc-700 dark:text-zinc-200 disabled:opacity-50"
            >
              {seeding ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Database className="w-3.5 h-3.5 text-indigo-500" />}
              Load Demo Data
            </button>
          )}
          <button
            type="button"
            onClick={() => onNavigate('new-request')}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white shadow-sm"
          >
            <Plus className="w-3.5 h-3.5" /> New Request
          </button>
        </div>
      </div>

      {seedMessage && (
        <div className="rounded-lg border border-indigo-200 dark:border-indigo-500/30 bg-indigo-50 dark:bg-indigo-500/10 px-4 py-2.5 text-xs text-indigo-700 dark:text-indigo-300">
          {seedMessage}
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        {kpis.map((k) => (
          <button
            key={k.label}
            type="button"
            onClick={() => onNavigate(k.page)}
            className="text-left rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 hover:border-indigo-400 dark:hover:border-indigo-500/50 transition shadow-sm"
          >
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-zinc-500 dark:text-zinc-400">{k.label}</span>
              {k.icon}
            </div>
            <div className="mt-2 text-2xl font-semibold text-zinc-900 dark:text-zinc-50">{k.value}</div>
          </button>
        ))}
      </div>

      {/* Recent Requests & Activity */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5 space-y-4 shadow-sm">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100 flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-indigo-500" /> Recent Requests
            </h3>
            <button
              type="button"
              onClick={() => onNavigate('issue-workspace')}
              className="text-xs text-indigo-600 dark:text-indigo-400 hover:underline inline-flex items-center gap-1"
            >
              Open Workspace <ArrowRight className="w-3 h-3" />
            </button>
          </div>

          {!overview || overview.recent_requests.length === 0 ? (
            <div className="rounded-lg border border-dashed border-zinc-300 dark:border-zinc-700 p-8 text-center space-y-2">
              <p className="text-sm font-medium text-zinc-700 dark:text-zinc-300">No requests yet</p>
              <p className="text-xs text-zinc-500 dark:text-zinc-400">
                Submit a natural-language request in New Request, or use Load Demo Data (developer/manager role).
              </p>
            </div>
          ) : (
            <div className="divide-y divide-zinc-100 dark:divide-zinc-800">
              {overview.recent_requests.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => onOpenRequest(r.id, 'issue-workspace')}
                  className="w-full py-3 flex items-center justify-between gap-3 text-left hover:bg-zinc-50 dark:hover:bg-zinc-800/40 px-2 rounded-lg transition"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono text-indigo-600 dark:text-indigo-400">{r.id}</span>
                      <StatusBadge value={r.current_classification} />
                    </div>
                    <div className="text-sm font-medium text-zinc-900 dark:text-zinc-100 truncate mt-0.5">{r.title}</div>
                  </div>
                  <StatusBadge value={r.status} />
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-5 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5 space-y-4 shadow-sm">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100 flex items-center gap-2">
              <Activity className="w-4 h-4 text-emerald-500" /> Recent Activity
            </h3>
            {userRole !== 'requester' && (
              <button
                type="button"
                onClick={() => onNavigate('audit')}
                className="text-xs text-indigo-600 dark:text-indigo-400 hover:underline inline-flex items-center gap-1"
              >
                All Audit Logs <ArrowRight className="w-3 h-3" />
              </button>
            )}
          </div>

          {userRole === 'requester' ? (
            <p className="text-xs text-zinc-500 dark:text-zinc-400">
              Platform-wide audit activity requires Developer, Manager, or Admin access.
            </p>
          ) : !overview || overview.recent_activity.length === 0 ? (
            <p className="text-xs text-zinc-500 dark:text-zinc-400">No audit events recorded yet.</p>
          ) : (
            <div className="space-y-2.5 max-h-80 overflow-y-auto pr-1">
              {overview.recent_activity.map((ev) => (
                <div key={ev.id} className="rounded-lg border border-zinc-100 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-2.5 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-medium text-indigo-600 dark:text-indigo-400">{ev.action}</span>
                    <span className="text-[10px] text-zinc-400">{new Date(ev.created_at).toLocaleTimeString()}</span>
                  </div>
                  <div className="text-zinc-600 dark:text-zinc-400 mt-0.5">
                    {ev.actor_name} ({ev.event_type}) {ev.request_id ? `• ${ev.request_id}` : ''}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
