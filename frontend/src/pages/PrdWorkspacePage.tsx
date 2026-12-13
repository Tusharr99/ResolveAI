import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Edit3,
  FileText,
  History,
  Loader2,
  Save,
  ShieldCheck,
  Sparkles,
  X,
} from 'lucide-react';
import { StatusBadge } from '../components/StatusBadge';
import type { PRDItem, RequestBundleResponse, RequestSummary, UserRole } from '../types';

interface Props {
  requests: RequestSummary[];
  selectedId: string | null;
  bundle: RequestBundleResponse | null;
  loading: boolean;
  userRole: UserRole;
  onSelectRequest: (id: string) => void;
  onGeneratePrd: (requestId: string) => Promise<void>;
  onUpdatePrd: (prdId: string, payload: Record<string, unknown>) => Promise<void>;
  onResolveConflict: (
    conflictId: string,
    payload: { chosen_direction: string; resolution_notes: string; replace_approved_decision: boolean }
  ) => Promise<void>;
  onDecideApproval: (approvalId: string, decision: 'approved' | 'rejected', notes: string) => Promise<void>;
}

const toLines = (arr: string[]) => arr.join('\n');
const fromLines = (text: string) => text.split('\n').map((s) => s.trim()).filter(Boolean);

export const PrdWorkspacePage: React.FC<Props> = ({
  requests,
  selectedId,
  bundle,
  loading,
  userRole,
  onSelectRequest,
  onGeneratePrd,
  onUpdatePrd,
  onResolveConflict,
  onDecideApproval,
}) => {
  const [selectedPrdId, setSelectedPrdId] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Editable PRD form fields
  const [title, setTitle] = useState('');
  const [problem, setProblem] = useState('');
  const [usersText, setUsersText] = useState('');
  const [objectivesText, setObjectivesText] = useState('');
  const [requirementsText, setRequirementsText] = useState('');
  const [alternativesText, setAlternativesText] = useState('');
  const [edgeCasesText, setEdgeCasesText] = useState('');
  const [dependenciesText, setDependenciesText] = useState('');
  const [acceptanceText, setAcceptanceText] = useState('');
  const [metricsText, setMetricsText] = useState('');
  const [assumptionsText, setAssumptionsText] = useState('');

  // Conflict resolution drafts
  const [conflictDrafts, setConflictDrafts] = useState<Record<string, { direction: string; notes: string }>>({});
  const [approvalNotes, setApprovalNotes] = useState('');

  const prds = bundle?.prds || [];
  const activePrd: PRDItem | null = prds.find((p) => p.id === selectedPrdId) || prds[0] || null;

  useEffect(() => {
    if (prds.length > 0 && !prds.some((p) => p.id === selectedPrdId)) {
      setSelectedPrdId(prds[0].id);
    } else if (prds.length === 0) {
      setSelectedPrdId(null);
    }
  }, [prds, selectedPrdId]);

  useEffect(() => {
    setEditing(false);
  }, [bundle?.request.id]);

  useEffect(() => {
    if (activePrd) {
      setTitle(activePrd.title);
      setProblem(activePrd.problem);
      setUsersText(toLines(activePrd.users));
      setObjectivesText(toLines(activePrd.objectives));
      setRequirementsText(toLines(activePrd.requirements));
      setAlternativesText(toLines(activePrd.alternatives));
      setEdgeCasesText(toLines(activePrd.edge_cases));
      setDependenciesText(toLines(activePrd.dependencies));
      setAcceptanceText(toLines(activePrd.acceptance_criteria));
      setMetricsText(toLines(activePrd.success_metrics));
      setAssumptionsText(toLines(activePrd.unresolved_assumptions || []));
    }
  }, [activePrd]);

  const canAuthor = userRole === 'developer' || userRole === 'manager';
  const canEdit = canAuthor && activePrd && !['approved', 'superseded'].includes(activePrd.status);
  const canApprove = userRole === 'manager';

  const run = async (key: string, fn: () => Promise<void>) => {
    setBusy(key);
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Action failed');
    } finally {
      setBusy(null);
    }
  };

  const prdApprovals = (bundle?.approvals || []).filter((a) =>
    ['approve_prd', 'supersede_approved_prd', 'resolve_conflict_override'].includes(a.action_type)
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-50">PRD Workspace</h2>
          <p className="text-sm text-zinc-500 dark:text-zinc-400">
            Structured editable PRDs, immutable approved version history, stakeholder conflict resolution, and role-gated sign-off.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedId || ''}
            onChange={(e) => onSelectRequest(e.target.value)}
            className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-3 py-2 text-xs text-zinc-900 dark:text-zinc-100"
          >
            {requests.length === 0 && <option value="">No requests</option>}
            {requests.map((r) => (
              <option key={r.id} value={r.id}>
                {r.id} — {r.title}
              </option>
            ))}
          </select>

          {bundle && (
            <button
              type="button"
              disabled={!canAuthor || busy !== null}
              title={!canAuthor ? 'Requires developer or manager role' : 'Generate PRD version via Gemini'}
              onClick={() => run('gen', () => onGeneratePrd(bundle.request.id))}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-xs font-medium text-white"
            >
              <Sparkles className="w-3.5 h-3.5" /> {busy === 'gen' ? 'Generating...' : 'Generate PRD'}
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 dark:border-rose-500/30 bg-rose-50 dark:bg-rose-500/10 p-3.5 text-xs text-rose-700 dark:text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center h-64 text-sm text-zinc-500 gap-2">
          <Loader2 className="w-4 h-4 animate-spin" /> Loading PRD workspace...
        </div>
      ) : !bundle ? (
        <div className="rounded-xl border border-dashed border-zinc-300 dark:border-zinc-700 p-10 text-center text-sm text-zinc-500">
          Select or create a request to view or author its PRD.
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Left column: Version history + Conflicts + Approvals */}
          <div className="lg:col-span-4 space-y-5">
            <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 space-y-3 shadow-sm">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-500 dark:text-zinc-400 flex items-center gap-1.5">
                <History className="w-3.5 h-3.5" /> Version History ({prds.length})
              </h3>
              {prds.length === 0 ? (
                <p className="text-xs text-zinc-500">No PRD versions created yet.</p>
              ) : (
                <div className="space-y-2">
                  {prds.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setSelectedPrdId(p.id)}
                      className={`w-full text-left rounded-lg p-3 border text-xs space-y-1 transition ${
                        activePrd?.id === p.id
                          ? 'border-indigo-500 bg-indigo-50/70 dark:bg-indigo-500/10'
                          : 'border-zinc-200 dark:border-zinc-800 hover:bg-zinc-50 dark:hover:bg-zinc-800/40'
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-semibold text-indigo-600 dark:text-indigo-400">
                          {p.id} (v{p.version})
                        </span>
                        <StatusBadge value={p.status} />
                      </div>
                      <div className="font-medium text-zinc-900 dark:text-zinc-100 truncate">{p.title}</div>
                      {p.supersedes_prd_id && (
                        <div className="text-[10px] text-zinc-500">Supersedes {p.supersedes_prd_id}</div>
                      )}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Conflicts */}
            <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 space-y-3 shadow-sm">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-500 dark:text-zinc-400 flex items-center gap-1.5">
                <AlertTriangle className="w-3.5 h-3.5 text-orange-500" /> Conflicting Requirements ({bundle.conflicts.length})
              </h3>
              {bundle.conflicts.length === 0 ? (
                <p className="text-xs text-zinc-500">No stakeholder conflicts on this request.</p>
              ) : (
                <div className="space-y-3">
                  {bundle.conflicts.map((c) => {
                    const draft = conflictDrafts[c.id] || { direction: c.recommended_resolution || '', notes: '' };
                    return (
                      <div key={c.id} className="rounded-lg border border-orange-200 dark:border-orange-500/30 bg-orange-50/50 dark:bg-orange-500/10 p-3 text-xs space-y-2">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-zinc-900 dark:text-zinc-100">{c.title}</span>
                          <StatusBadge value={c.status} />
                        </div>
                        {c.affects_approved_decision && (
                          <div className="text-[11px] font-medium text-rose-700 dark:text-rose-300">
                            Preserves {c.prior_approved_prd_id || 'Approved Decision'} until Manager approves replacement
                          </div>
                        )}
                        <div className="space-y-1 text-zinc-600 dark:text-zinc-300">
                          <div><strong>{c.party_a_name}:</strong> {c.party_a_position}</div>
                          <div><strong>{c.party_b_name}:</strong> {c.party_b_position}</div>
                        </div>
                        {c.status === 'open' && canAuthor && (
                          <div className="space-y-1.5 pt-2 border-t border-orange-200 dark:border-orange-500/20">
                            <input
                              type="text"
                              placeholder="Chosen direction..."
                              value={draft.direction}
                              onChange={(e) =>
                                setConflictDrafts((p) => ({ ...p, [c.id]: { ...draft, direction: e.target.value } }))
                              }
                              className="w-full rounded border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2 py-1 text-xs"
                            />
                            <input
                              type="text"
                              placeholder="Rationale (min 5 chars)..."
                              value={draft.notes}
                              onChange={(e) =>
                                setConflictDrafts((p) => ({ ...p, [c.id]: { ...draft, notes: e.target.value } }))
                              }
                              className="w-full rounded border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2 py-1 text-xs"
                            />
                            <button
                              type="button"
                              disabled={busy !== null || !draft.direction.trim() || draft.notes.trim().length < 5}
                              onClick={() =>
                                run(c.id, () =>
                                  onResolveConflict(c.id, {
                                    chosen_direction: draft.direction,
                                    resolution_notes: draft.notes,
                                    replace_approved_decision: c.affects_approved_decision,
                                  })
                                )
                              }
                              className="w-full py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-white font-medium disabled:opacity-40"
                            >
                              Resolve Conflict
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Role-aware Approvals */}
            <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 space-y-3 shadow-sm">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-500 dark:text-zinc-400 flex items-center gap-1.5">
                <ShieldCheck className="w-3.5 h-3.5 text-amber-500" /> PRD & Governance Approvals
              </h3>
              {prdApprovals.length === 0 ? (
                <p className="text-xs text-zinc-500">No PRD approvals queued.</p>
              ) : (
                prdApprovals.map((apr) => (
                  <div key={apr.id} className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-3 text-xs space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-zinc-500">{apr.id} • {apr.action_type}</span>
                      <StatusBadge value={apr.status} />
                    </div>
                    <p className="text-zinc-700 dark:text-zinc-200">{apr.summary}</p>
                    {apr.status === 'pending' && (
                      <div className="space-y-2">
                        <input
                          type="text"
                          value={approvalNotes}
                          onChange={(e) => setApprovalNotes(e.target.value)}
                          placeholder="Approval decision notes..."
                          className="w-full rounded border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-2 py-1 text-xs"
                        />
                        <div className="flex gap-2">
                          <button
                            type="button"
                            disabled={!canApprove || busy !== null}
                            title={!canApprove ? `Requires manager role (current: ${userRole})` : ''}
                            onClick={() => run(apr.id, () => onDecideApproval(apr.id, 'rejected', approvalNotes || 'Rejected'))}
                            className="flex-1 py-1.5 rounded border border-rose-300 dark:border-rose-500/40 text-rose-700 dark:text-rose-300 disabled:opacity-40"
                          >
                            Reject
                          </button>
                          <button
                            type="button"
                            disabled={!canApprove || busy !== null}
                            title={!canApprove ? `Requires manager role (current: ${userRole})` : ''}
                            onClick={() => run(apr.id, () => onDecideApproval(apr.id, 'approved', approvalNotes || 'Approved'))}
                            className="flex-1 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-white font-medium disabled:opacity-40"
                          >
                            Approve
                          </button>
                        </div>
                        {!canApprove && (
                          <p className="text-[10px] text-amber-600 dark:text-amber-400">
                            Approval requires <strong>manager</strong> role (current: {userRole}).
                          </p>
                        )}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>

          {/* Right column: Structured Editable PRD */}
          <div className="lg:col-span-8 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-6 shadow-sm">
            {!activePrd ? (
              <div className="py-12 text-center space-y-2">
                <FileText className="w-8 h-8 text-zinc-400 mx-auto" />
                <p className="text-sm font-medium text-zinc-700 dark:text-zinc-300">No PRD generated for this request yet</p>
                <p className="text-xs text-zinc-500">Click Generate PRD (developer/manager) once requirements are gathered.</p>
              </div>
            ) : (
              <div className="space-y-5">
                <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b border-zinc-200 dark:border-zinc-800">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono text-indigo-600 dark:text-indigo-400">
                        {activePrd.id} • v{activePrd.version}
                      </span>
                      <StatusBadge value={activePrd.status} />
                    </div>
                    {editing ? (
                      <input
                        type="text"
                        value={title}
                        onChange={(e) => setTitle(e.target.value)}
                        className="mt-1 w-full rounded-lg border border-zinc-300 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-1.5 text-base font-semibold"
                      />
                    ) : (
                      <h3 className="text-lg font-semibold text-zinc-900 dark:text-zinc-50 mt-1">{activePrd.title}</h3>
                    )}
                  </div>

                  <div className="flex gap-2">
                    {!editing ? (
                      <button
                        type="button"
                        disabled={!canEdit}
                        title={!canEdit ? 'Only editable in draft/pending/blocked state by developer or manager' : 'Edit PRD fields'}
                        onClick={() => setEditing(true)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-zinc-200 dark:border-zinc-700 text-xs font-medium disabled:opacity-40"
                      >
                        <Edit3 className="w-3.5 h-3.5" /> Edit PRD
                      </button>
                    ) : (
                      <>
                        <button
                          type="button"
                          onClick={() => setEditing(false)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-zinc-200 dark:border-zinc-700 text-xs"
                        >
                          <X className="w-3.5 h-3.5" /> Cancel
                        </button>
                        <button
                          type="button"
                          disabled={busy !== null}
                          onClick={() =>
                            run('save-prd', async () => {
                              await onUpdatePrd(activePrd.id, {
                                title,
                                problem,
                                users: fromLines(usersText),
                                objectives: fromLines(objectivesText),
                                requirements: fromLines(requirementsText),
                                alternatives: fromLines(alternativesText),
                                edge_cases: fromLines(edgeCasesText),
                                dependencies: fromLines(dependenciesText),
                                acceptance_criteria: fromLines(acceptanceText),
                                success_metrics: fromLines(metricsText),
                                unresolved_assumptions: fromLines(assumptionsText),
                              });
                              setEditing(false);
                            })
                          }
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-medium text-white"
                        >
                          <Save className="w-3.5 h-3.5" /> Save Changes
                        </button>
                      </>
                    )}
                  </div>
                </div>

                {/* 9 Structured PRD Sections */}
                {editing ? (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                    <div className="md:col-span-2">
                      <label className="font-semibold block mb-1">Problem</label>
                      <textarea rows={2} value={problem} onChange={(e) => setProblem(e.target.value)} className="w-full rounded-lg border border-zinc-300 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 p-2.5" />
                    </div>
                    {[
                      ['Target Users (one per line)', usersText, setUsersText],
                      ['Objectives', objectivesText, setObjectivesText],
                      ['Requirements', requirementsText, setRequirementsText],
                      ['Alternatives Considered', alternativesText, setAlternativesText],
                      ['Edge Cases', edgeCasesText, setEdgeCasesText],
                      ['Dependencies', dependenciesText, setDependenciesText],
                      ['Acceptance Criteria', acceptanceText, setAcceptanceText],
                      ['Success Metrics', metricsText, setMetricsText],
                      ['Unresolved Assumptions', assumptionsText, setAssumptionsText],
                    ].map(([label, val, setter]) => (
                      <div key={String(label)}>
                        <label className="font-semibold block mb-1">{label as string}</label>
                        <textarea
                          rows={3}
                          value={val as string}
                          onChange={(e) => (setter as React.Dispatch<React.SetStateAction<string>>)(e.target.value)}
                          className="w-full rounded-lg border border-zinc-300 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 p-2.5"
                        />
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="space-y-4 text-xs">
                    <div className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-3.5">
                      <div className="font-semibold text-zinc-900 dark:text-zinc-100 mb-1">1. Problem Statement</div>
                      <p className="text-zinc-700 dark:text-zinc-300 leading-relaxed">{activePrd.problem}</p>
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                      {[
                        ['2. Users', activePrd.users],
                        ['3. Objectives', activePrd.objectives],
                        ['4. Requirements', activePrd.requirements],
                        ['5. Alternatives', activePrd.alternatives],
                        ['6. Edge Cases', activePrd.edge_cases],
                        ['7. Dependencies', activePrd.dependencies],
                        ['8. Acceptance Criteria', activePrd.acceptance_criteria],
                        ['9. Success Metrics', activePrd.success_metrics],
                      ].map(([heading, items]) => (
                        <div key={String(heading)} className="rounded-lg border border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950 p-3.5">
                          <div className="font-semibold text-zinc-900 dark:text-zinc-100 mb-1.5">{heading as string}</div>
                          <ul className="list-disc list-inside space-y-1 text-zinc-700 dark:text-zinc-300">
                            {(items as string[]).map((item, i) => (
                              <li key={i}>{item}</li>
                            ))}
                          </ul>
                        </div>
                      ))}
                    </div>
                    {(activePrd.unresolved_assumptions || []).length > 0 && (
                      <div className="rounded-lg border border-amber-200 dark:border-amber-500/30 bg-amber-50/70 dark:bg-amber-500/10 p-3.5">
                        <div className="font-semibold text-amber-800 dark:text-amber-200 mb-1.5">
                          Unresolved Assumptions (Requires Verification)
                        </div>
                        <ul className="list-disc list-inside space-y-1 text-amber-800 dark:text-amber-300">
                          {activePrd.unresolved_assumptions.map((ua, i) => (
                            <li key={i}>{ua}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                    {activePrd.approved_at && (
                      <div className="flex items-center gap-1.5 text-emerald-700 dark:text-emerald-300 text-xs">
                        <CheckCircle2 className="w-4 h-4" /> Approved by {activePrd.approved_by_user_id} on {new Date(activePrd.approved_at).toLocaleString()}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
