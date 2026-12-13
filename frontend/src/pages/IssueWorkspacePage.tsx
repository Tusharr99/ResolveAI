import React, { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Code2,
  FlaskConical,
  Loader2,
  Play,
  RotateCcw,
  Terminal,
  Wrench,
} from 'lucide-react';
import { StatusBadge } from '../components/StatusBadge';
import type { RequestBundleResponse, RequestSummary, UserRole } from '../types';

interface Props {
  requests: RequestSummary[];
  selectedId: string | null;
  bundle: RequestBundleResponse | null;
  loading: boolean;
  userRole: UserRole;
  onSelectRequest: (id: string) => void;
  onRunWorkflow: (id: string) => Promise<void>;
  onProposeFix: (id: string, targetFile: string, testTarget: string) => Promise<void>;
  onReproduce: (id: string, modulePath: string, callableName: string) => Promise<Record<string, unknown>>;
  onReopen: (id: string, reason: string) => Promise<void>;
  onDecideApproval: (approvalId: string, decision: 'approved' | 'rejected', notes: string) => Promise<void>;
}

export const IssueWorkspacePage: React.FC<Props> = ({
  requests,
  selectedId,
  bundle,
  loading,
  userRole,
  onSelectRequest,
  onRunWorkflow,
  onProposeFix,
  onReproduce,
  onReopen,
  onDecideApproval,
}) => {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reproOutput, setReproOutput] = useState<Record<string, unknown> | null>(null);
  const [targetFile, setTargetFile] = useState('services/dashboard.py');
  const [testTarget, setTestTarget] = useState('tests/test_dashboard.py');

  const canDevAct = userRole === 'developer' || userRole === 'manager';
  const canManagerAct = userRole === 'manager';

  const run = async (key: string, fn: () => Promise<void>) => {
    setBusy(key);
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Operation failed');
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-50">Issue Workspace</h2>
          <p className="text-sm text-zinc-500 dark:text-zinc-400">
            Classification rationale, evidence, executed sandbox tools, root cause, proposed patches, Pytest output, and escalation.
          </p>
        </div>

        <select
          value={selectedId || ''}
          onChange={(e) => onSelectRequest(e.target.value)}
          className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-2 text-xs text-zinc-900 dark:text-zinc-100"
        >
          {requests.length === 0 && <option value="">No requests available</option>}
          {requests.map((r) => (
            <option key={r.id} value={r.id}>
              {r.id} — {r.title}
            </option>
          ))}
        </select>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 dark:border-rose-500/30 bg-rose-50 dark:bg-rose-500/10 p-3.5 text-xs text-rose-700 dark:text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center h-64 text-sm text-zinc-500 gap-2">
          <Loader2 className="w-4 h-4 animate-spin" /> Loading issue workspace...
        </div>
      ) : !bundle ? (
        <div className="rounded-xl border border-dashed border-zinc-300 dark:border-zinc-700 p-10 text-center text-sm text-zinc-500">
          Select or submit a request to inspect its engineering investigation.
        </div>
      ) : (
        <div className="space-y-5">
          {/* Header & Actions */}
          <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5 space-y-4 shadow-sm">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-mono text-indigo-600 dark:text-indigo-400">{bundle.request.id}</span>
                  <StatusBadge value={bundle.request.current_classification} />
                  <StatusBadge value={bundle.request.status} />
                  <span className="text-xs text-zinc-500">Priority: {bundle.request.priority}</span>
                </div>
                <h3 className="text-lg font-semibold text-zinc-900 dark:text-zinc-50">{bundle.request.title}</h3>
                <p className="text-xs text-zinc-600 dark:text-zinc-300">{bundle.request.description}</p>
              </div>

              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={!canDevAct || busy !== null}
                  title={!canDevAct ? 'Requires developer or manager role' : 'Run Gemini investigation workflow'}
                  onClick={() => run('wf', () => onRunWorkflow(bundle.request.id))}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-xs font-medium text-white"
                >
                  <Play className="w-3.5 h-3.5" /> {busy === 'wf' ? 'Running...' : 'Run Investigation'}
                </button>
                <button
                  type="button"
                  disabled={!canDevAct || busy !== null}
                  onClick={() =>
                    run('repro', async () => {
                      const out = await onReproduce(bundle.request.id, 'sample_app.services.dashboard', 'get_collection_metrics');
                      setReproOutput(out);
                    })
                  }
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 hover:bg-zinc-100 dark:hover:bg-zinc-700 disabled:opacity-40 text-xs text-zinc-800 dark:text-zinc-200"
                >
                  <Terminal className="w-3.5 h-3.5" /> Reproduce Sample Bug
                </button>
                {['resolved', 'closed', 'escalated'].includes(bundle.request.status) && (
                  <button
                    type="button"
                    disabled={busy !== null}
                    onClick={() => run('reopen', () => onReopen(bundle.request.id, 'Reopened from Issue Workspace'))}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-amber-300 dark:border-amber-500/40 bg-amber-50 dark:bg-amber-500/10 text-xs text-amber-800 dark:text-amber-200"
                  >
                    <RotateCcw className="w-3.5 h-3.5" /> Reopen
                  </button>
                )}
              </div>
            </div>

            {bundle.request.escalation_reason && (
              <div className="rounded-lg border border-rose-300 dark:border-rose-500/40 bg-rose-50 dark:bg-rose-500/15 p-3 text-xs text-rose-800 dark:text-rose-200 flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <div>
                  <div className="font-semibold">Escalated to Engineering & Management</div>
                  <p className="mt-0.5">{bundle.request.escalation_reason}</p>
                </div>
              </div>
            )}

            {reproOutput && (
              <div className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-3 text-xs">
                <div className="font-semibold text-zinc-800 dark:text-zinc-200 mb-1">Sandbox Reproduction Output</div>
                <pre className="font-mono text-[11px] text-zinc-700 dark:text-zinc-300 overflow-x-auto">
                  {JSON.stringify(reproOutput, null, 2)}
                </pre>
              </div>
            )}
          </div>

          {/* Classification Rationale & Evidence */}
          <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5 space-y-3 shadow-sm">
            <h4 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">Classification & Supporting Evidence</h4>
            {bundle.classifications.length === 0 ? (
              <p className="text-xs text-zinc-500">Not classified yet.</p>
            ) : (
              <div className="space-y-2.5">
                {bundle.classifications.map((c) => (
                  <div key={c.id} className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-3 text-xs space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-zinc-500">{c.id}</span>
                        <StatusBadge value={c.category} />
                        {c.is_current && <span className="text-[10px] text-emerald-600 dark:text-emerald-400 font-semibold">CURRENT</span>}
                        {c.is_reclassification && <span className="text-[10px] text-amber-600 dark:text-amber-400">Reclassified</span>}
                      </div>
                      <span className="text-zinc-400">{Math.round(c.confidence * 100)}% confidence</span>
                    </div>
                    <p className="text-zinc-700 dark:text-zinc-200">{c.rationale}</p>
                    {c.supporting_evidence.length > 0 && (
                      <div className="flex flex-wrap gap-1.5">
                        {c.supporting_evidence.map((ev, idx) => (
                          <span key={idx} className="px-2 py-0.5 rounded bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-700 text-[11px] text-zinc-600 dark:text-zinc-300">
                            {ev}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Investigation Timeline & Executed Tools */}
          <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5 space-y-4 shadow-sm">
            <h4 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100 flex items-center gap-2">
              <Wrench className="w-4 h-4 text-indigo-500" /> Investigation Timeline, Tools Executed & Root Cause
            </h4>
            {bundle.investigations.length === 0 ? (
              <p className="text-xs text-zinc-500">No investigation executed yet.</p>
            ) : (
              bundle.investigations.map((inv) => (
                <div key={inv.id} className="space-y-3 rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-4 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-indigo-600 dark:text-indigo-400">{inv.id} • {inv.issue_nature}</span>
                    <span className="text-zinc-500">Reproduction: <strong>{inv.reproduction_status}</strong></span>
                  </div>
                  <div>
                    <div className="font-semibold text-zinc-800 dark:text-zinc-200">Root Cause</div>
                    <p className="text-zinc-700 dark:text-zinc-300 mt-0.5">{inv.root_cause}</p>
                  </div>
                  {inv.revisited_hypothesis && (
                    <div className="rounded border border-amber-200 dark:border-amber-500/30 bg-amber-50/70 dark:bg-amber-500/10 p-2.5">
                      <div className="font-semibold text-amber-800 dark:text-amber-200">Revisited Hypothesis After Test Failure</div>
                      <p className="text-amber-800 dark:text-amber-300 mt-0.5">{inv.revisited_hypothesis}</p>
                    </div>
                  )}
                  <div>
                    <div className="font-semibold text-zinc-800 dark:text-zinc-200">Evidence Summary</div>
                    <p className="text-zinc-600 dark:text-zinc-300 mt-0.5">{inv.evidence_summary}</p>
                  </div>
                  {inv.tool_trace.length > 0 && (
                    <div>
                      <div className="font-semibold text-zinc-800 dark:text-zinc-200 mb-1.5">Tools Executed ({inv.tool_trace.length})</div>
                      <div className="space-y-1.5">
                        {inv.tool_trace.map((step, i) => (
                          <div key={i} className="rounded border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-2 font-mono text-[11px]">
                            <span className="text-indigo-600 dark:text-indigo-400">{String(step.tool || '')}</span>{' '}
                            <span className="text-zinc-500">{JSON.stringify(step.args || {})}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>

          {/* Proposed Fixes & Isolated Test Runs */}
          <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5 space-y-4 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h4 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100 flex items-center gap-2">
                <FlaskConical className="w-4 h-4 text-emerald-500" /> Proposed Fixes & Isolated Pytest Results
              </h4>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="text"
                  value={targetFile}
                  onChange={(e) => setTargetFile(e.target.value)}
                  className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-2.5 py-1 text-xs font-mono"
                />
                <input
                  type="text"
                  value={testTarget}
                  onChange={(e) => setTestTarget(e.target.value)}
                  className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-2.5 py-1 text-xs font-mono"
                />
                <button
                  type="button"
                  disabled={!canDevAct || busy !== null}
                  onClick={() => run('fix', () => onProposeFix(bundle.request.id, targetFile, testTarget))}
                  className="px-3 py-1.5 rounded-lg bg-zinc-900 dark:bg-zinc-100 text-white dark:text-zinc-900 text-xs font-medium disabled:opacity-40"
                >
                  {busy === 'fix' ? 'Testing...' : 'Propose & Test Fix'}
                </button>
              </div>
            </div>

            {bundle.patches.map((p) => (
              <div key={p.id} className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-4 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Code2 className="w-4 h-4 text-indigo-500" />
                    <span className="font-mono font-semibold text-zinc-800 dark:text-zinc-200">{p.id}</span>
                    <span className="text-zinc-500">Attempt #{p.attempt_number} • {p.target_file}</span>
                  </div>
                  <StatusBadge value={p.status} />
                </div>
                <p className="text-zinc-600 dark:text-zinc-300">{p.summary}</p>
                <pre className="rounded-lg bg-zinc-900 text-emerald-300 p-3 font-mono text-[11px] overflow-x-auto max-h-60">
                  {p.unified_diff}
                </pre>
              </div>
            ))}

            {bundle.test_runs.map((tr) => (
              <div key={tr.id} className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-4 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-zinc-700 dark:text-zinc-200">
                    {tr.id} (patch: {tr.patch_id || 'baseline'}) — {tr.passed_tests}/{tr.total_tests} passed ({tr.duration_ms}ms)
                  </span>
                  <StatusBadge value={tr.passed ? 'approved' : 'rejected'} label={tr.passed ? 'PASSED' : 'FAILED'} />
                </div>
                <pre className="rounded-lg bg-zinc-900 text-zinc-200 p-3 font-mono text-[11px] overflow-x-auto max-h-52">
                  {tr.stdout || tr.stderr}
                </pre>
              </div>
            ))}

            {bundle.approvals.filter((a) => a.action_type === 'apply_patch' || a.action_type === 'resolve_escalation').map((apr) => (
              <div key={apr.id} className="rounded-lg border border-amber-200 dark:border-amber-500/30 bg-amber-50/60 dark:bg-amber-500/10 p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
                <div>
                  <div className="font-semibold text-zinc-900 dark:text-zinc-100">
                    {apr.id} ({apr.action_type}) — requires {apr.required_role}
                  </div>
                  <p className="text-zinc-600 dark:text-zinc-300">{apr.summary}</p>
                </div>
                {apr.status === 'pending' ? (
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={!canManagerAct || busy !== null}
                      title={!canManagerAct ? 'Only manager role can approve/reject' : ''}
                      onClick={() => run(apr.id, () => onDecideApproval(apr.id, 'rejected', 'Rejected in Issue Workspace'))}
                      className="px-3 py-1.5 rounded-lg border border-rose-300 dark:border-rose-500/40 text-rose-700 dark:text-rose-300 disabled:opacity-40"
                    >
                      Reject
                    </button>
                    <button
                      type="button"
                      disabled={!canManagerAct || busy !== null}
                      title={!canManagerAct ? 'Only manager role can approve/reject' : ''}
                      onClick={() => run(apr.id, () => onDecideApproval(apr.id, 'approved', 'Approved in Issue Workspace'))}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-medium disabled:opacity-40"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> Approve & Apply
                    </button>
                  </div>
                ) : (
                  <StatusBadge value={apr.status} />
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
