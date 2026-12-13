import React, { useState } from 'react';
import { AlertTriangle, Loader2, MessageSquarePlus, Ticket } from 'lucide-react';
import { StatusBadge } from '../components/StatusBadge';
import type { TicketItem, UserAccount, UserRole } from '../types';

interface Props {
  tickets: TicketItem[];
  users: UserAccount[];
  loading: boolean;
  userRole: UserRole;
  onOpenRequest: (requestId: string) => void;
  onUpdateTicket: (ticketId: string, payload: { status?: string; assignee_user_id?: string; follow_up_note?: string }) => Promise<void>;
  onEscalateTicket: (ticketId: string, reason: string) => Promise<void>;
}

export const TicketManagementPage: React.FC<Props> = ({
  tickets,
  users,
  loading,
  userRole,
  onOpenRequest,
  onUpdateTicket,
  onEscalateTicket,
}) => {
  const [followUpDrafts, setFollowUpDrafts] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const canModify = userRole === 'developer' || userRole === 'manager';

  const run = async (id: string, fn: () => Promise<void>) => {
    setBusyId(id);
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Ticket update failed');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-50">Ticket Management</h2>
        <p className="text-sm text-zinc-500 dark:text-zinc-400">
          Track engineering and product ticket statuses, owners, blockers, linked dependencies, escalations, and follow-ups.
        </p>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 dark:border-rose-500/30 bg-rose-50 dark:bg-rose-500/10 p-3.5 text-xs text-rose-700 dark:text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center h-64 text-sm text-zinc-500 gap-2">
          <Loader2 className="w-4 h-4 animate-spin" /> Loading tickets...
        </div>
      ) : tickets.length === 0 ? (
        <div className="rounded-xl border border-dashed border-zinc-300 dark:border-zinc-700 p-10 text-center space-y-2">
          <Ticket className="w-8 h-8 text-zinc-400 mx-auto" />
          <p className="text-sm font-medium text-zinc-700 dark:text-zinc-300">No tickets created yet</p>
          <p className="text-xs text-zinc-500">Tickets are automatically created when requests are triaged.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {tickets.map((t) => {
            const blocker =
              t.status === 'blocked'
                ? 'Blocked by open stakeholder/policy conflict'
                : t.status === 'escalated'
                ? t.escalation_notes || 'Escalated to management'
                : null;
            const deps = [t.linked_prd_id, t.linked_patch_id].filter(Boolean);

            return (
              <div
                key={t.id}
                className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 space-y-3 shadow-sm text-xs"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono font-semibold text-indigo-600 dark:text-indigo-400">{t.id}</span>
                      <button
                        type="button"
                        onClick={() => onOpenRequest(t.request_id)}
                        className="font-mono text-sky-600 dark:text-sky-400 hover:underline"
                      >
                        {t.request_id}
                      </button>
                      <StatusBadge value={t.ticket_type} />
                      <StatusBadge value={t.status} />
                      <span className="text-zinc-500">Priority: {t.priority}</span>
                    </div>
                    <h3 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">{t.title}</h3>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      disabled={!canModify || busyId === t.id}
                      value={t.assignee_user_id || ''}
                      onChange={(e) => run(t.id, () => onUpdateTicket(t.id, { assignee_user_id: e.target.value }))}
                      className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-2.5 py-1.5 text-xs disabled:opacity-50"
                    >
                      <option value="">Unassigned</option>
                      {users.map((u) => (
                        <option key={u.id} value={u.id}>
                          {u.display_name}
                        </option>
                      ))}
                    </select>

                    <select
                      disabled={!canModify || busyId === t.id}
                      value={t.status}
                      onChange={(e) => run(t.id, () => onUpdateTicket(t.id, { status: e.target.value }))}
                      className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-2.5 py-1.5 text-xs disabled:opacity-50"
                    >
                      <option value="open">open</option>
                      <option value="in_progress">in_progress</option>
                      <option value="blocked">blocked</option>
                      <option value="awaiting_approval">awaiting_approval</option>
                      <option value="escalated">escalated</option>
                      <option value="resolved">resolved</option>
                      <option value="reopened">reopened</option>
                      <option value="closed" disabled={userRole !== 'manager'}>
                        closed (manager)
                      </option>
                    </select>

                    {t.status !== 'escalated' && (
                      <button
                        type="button"
                        disabled={!canModify || busyId === t.id}
                        onClick={() => run(t.id, () => onEscalateTicket(t.id, 'Escalated from Ticket Management'))}
                        className="px-2.5 py-1.5 rounded-lg border border-rose-300 dark:border-rose-500/40 text-rose-700 dark:text-rose-300 hover:bg-rose-50 dark:hover:bg-rose-500/10 disabled:opacity-40"
                      >
                        Escalate
                      </button>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap gap-4 text-zinc-600 dark:text-zinc-400">
                  <div>
                    <strong>Dependencies:</strong>{' '}
                    {deps.length > 0 ? <span className="font-mono">{deps.join(', ')}</span> : 'None'}
                  </div>
                  {blocker && (
                    <div className="text-orange-600 dark:text-orange-300 flex items-center gap-1">
                      <AlertTriangle className="w-3.5 h-3.5" />
                      <span><strong>Blocker:</strong> {blocker}</span>
                    </div>
                  )}
                </div>

                {t.follow_up_notes.length > 0 && (
                  <div className="rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 p-2.5 space-y-1">
                    <div className="font-semibold text-zinc-700 dark:text-zinc-300">Follow-ups</div>
                    {t.follow_up_notes.map((n, i) => (
                      <div key={i} className="text-zinc-600 dark:text-zinc-400">
                        <span className="font-medium text-zinc-800 dark:text-zinc-200">{n.by}:</span> {n.note}
                      </div>
                    ))}
                  </div>
                )}

                {canModify && (
                  <div className="flex gap-2 pt-1">
                    <input
                      type="text"
                      value={followUpDrafts[t.id] || ''}
                      onChange={(e) => setFollowUpDrafts((p) => ({ ...p, [t.id]: e.target.value }))}
                      placeholder="Add follow-up note..."
                      className="flex-1 rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-1.5 text-xs"
                    />
                    <button
                      type="button"
                      disabled={busyId === t.id || !(followUpDrafts[t.id] || '').trim()}
                      onClick={() =>
                        run(t.id, async () => {
                          await onUpdateTicket(t.id, { follow_up_note: followUpDrafts[t.id].trim() });
                          setFollowUpDrafts((p) => ({ ...p, [t.id]: '' }));
                        })
                      }
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-zinc-900 dark:bg-zinc-100 text-white dark:text-zinc-900 font-medium disabled:opacity-40"
                    >
                      <MessageSquarePlus className="w-3.5 h-3.5" /> Add Follow-up
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
