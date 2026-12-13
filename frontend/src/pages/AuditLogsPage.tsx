import React, { useState } from 'react';
import { History, Loader2, ShieldAlert } from 'lucide-react';
import type { AuditLogItem, UserRole } from '../types';

interface Props {
  logs: AuditLogItem[];
  loading: boolean;
  error: string | null;
  userRole: UserRole;
  onFilter: (params: { request_id?: string; event_type?: string }) => Promise<void>;
  onOpenRequest: (requestId: string) => void;
}

export const AuditLogsPage: React.FC<Props> = ({
  logs,
  loading,
  error,
  userRole,
  onFilter,
  onOpenRequest,
}) => {
  const [reqFilter, setReqFilter] = useState('');
  const [typeFilter, setTypeFilter] = useState('');

  if (userRole === 'requester') {
    return (
      <div className="rounded-xl border border-amber-200 dark:border-amber-500/30 bg-amber-50 dark:bg-amber-500/10 p-8 text-center space-y-2">
        <ShieldAlert className="w-8 h-8 text-amber-500 mx-auto" />
        <h3 className="text-base font-semibold text-zinc-900 dark:text-zinc-100">Audit Logs Restricted by RBAC</h3>
        <p className="text-xs text-zinc-600 dark:text-zinc-300">
          Viewing persistent AI decision and tool execution audit logs requires <strong>developer</strong>,{' '}
          <strong>manager</strong>, or <strong>admin</strong> role.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-50">Audit Logs</h2>
        <p className="text-sm text-zinc-500 dark:text-zinc-400">
          Timestamped AI decisions, tool executions, RBAC checks, conflict events, and human approvals.
        </p>
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          onFilter({
            request_id: reqFilter.trim() || undefined,
            event_type: typeFilter || undefined,
          });
        }}
        className="flex flex-wrap items-center gap-3 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 shadow-sm text-xs"
      >
        <input
          type="text"
          value={reqFilter}
          onChange={(e) => setReqFilter(e.target.value)}
          placeholder="Filter by Request ID (e.g. REQ-1001)..."
          className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 min-w-[220px]"
        />
        <select
          value={typeFilter}
          onChange={(e) => {
            setTypeFilter(e.target.value);
            onFilter({
              request_id: reqFilter.trim() || undefined,
              event_type: e.target.value || undefined,
            });
          }}
          className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2"
        >
          <option value="">All event types</option>
          <option value="ai_decision">ai_decision</option>
          <option value="tool_execution">tool_execution</option>
          <option value="approval">approval</option>
          <option value="conflict">conflict</option>
          <option value="state_transition">state_transition</option>
          <option value="rbac_denial">rbac_denial</option>
          <option value="system">system</option>
        </select>
        <button type="submit" className="px-4 py-2 rounded-lg bg-zinc-900 dark:bg-zinc-100 text-white dark:text-zinc-900 font-medium">
          Apply Filter
        </button>
      </form>

      {error && (
        <div className="rounded-xl border border-rose-200 dark:border-rose-500/30 bg-rose-50 dark:bg-rose-500/10 p-3.5 text-xs text-rose-700 dark:text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center h-48 text-sm text-zinc-500 gap-2">
          <Loader2 className="w-4 h-4 animate-spin" /> Loading audit events...
        </div>
      ) : logs.length === 0 ? (
        <div className="rounded-xl border border-dashed border-zinc-300 dark:border-zinc-700 p-10 text-center space-y-2">
          <History className="w-8 h-8 text-zinc-400 mx-auto" />
          <p className="text-sm font-medium text-zinc-700 dark:text-zinc-300">No matching audit events</p>
        </div>
      ) : (
        <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 overflow-hidden shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-zinc-50 dark:bg-zinc-950 border-b border-zinc-200 dark:border-zinc-800 text-zinc-500">
                <tr>
                  <th className="py-2.5 px-4">Timestamp</th>
                  <th className="py-2.5 px-4">Type</th>
                  <th className="py-2.5 px-4">Action</th>
                  <th className="py-2.5 px-4">Actor</th>
                  <th className="py-2.5 px-4">Request</th>
                  <th className="py-2.5 px-4">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
                {logs.map((ev) => (
                  <tr key={ev.id} className="hover:bg-zinc-50 dark:hover:bg-zinc-800/40 align-top">
                    <td className="py-2.5 px-4 whitespace-nowrap text-zinc-500">{new Date(ev.created_at).toLocaleString()}</td>
                    <td className="py-2.5 px-4 whitespace-nowrap">
                      <span className="px-2 py-0.5 rounded bg-zinc-100 dark:bg-zinc-800 text-zinc-700 dark:text-zinc-300 font-mono text-[11px]">
                        {ev.event_type}
                      </span>
                    </td>
                    <td className="py-2.5 px-4 whitespace-nowrap font-mono font-medium text-indigo-600 dark:text-indigo-400">
                      {ev.action}
                    </td>
                    <td className="py-2.5 px-4 whitespace-nowrap text-zinc-700 dark:text-zinc-300">
                      {ev.actor_name} <span className="text-zinc-400">({ev.actor_role})</span>
                    </td>
                    <td className="py-2.5 px-4 whitespace-nowrap">
                      {ev.request_id ? (
                        <button
                          type="button"
                          onClick={() => onOpenRequest(ev.request_id!)}
                          className="font-mono text-sky-600 dark:text-sky-400 hover:underline"
                        >
                          {ev.request_id}
                        </button>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-[11px] text-zinc-600 dark:text-zinc-400 max-w-md break-all">
                      {JSON.stringify(ev.details)}
                    </td>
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
