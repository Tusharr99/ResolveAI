import React, { useState } from 'react';
import { AlertCircle, Bot, Loader2, MessageSquarePlus, Send, User } from 'lucide-react';
import { StatusBadge } from '../components/StatusBadge';
import type { HealthState, RequestBundleResponse, RequestSummary } from '../types';

interface Props {
  requests: RequestSummary[];
  selectedId: string | null;
  bundle: RequestBundleResponse | null;
  health: HealthState | null;
  loadingBundle: boolean;
  onSelectRequest: (id: string) => void;
  onCreateRequest: (payload: { title: string; description: string; priority: string; auto_run: boolean }) => Promise<void>;
  onSendMessage: (requestId: string, payload: { content: string; message_type: string; run_agent: boolean }) => Promise<void>;
}

const STARTER_PROMPTS = [
  {
    label: 'Dashboard Mismatch Bug',
    title: 'Incorrect collection dashboard numbers',
    priority: 'high',
    description: 'Collection dashboard reports 238,500 collected across 8 payments while settled finance ledger shows 145,000.',
  },
  {
    label: 'Agent AI Productivity',
    title: 'Improve agent productivity using AI',
    priority: 'high',
    description: 'We want to use AI to improve collection agent productivity across daily borrower interactions.',
  },
  {
    label: '7 PM Calling Block',
    title: 'Agents cannot call customers after 7 PM',
    priority: 'medium',
    description: 'Agents report outbound calls are blocked after 7 PM. Investigate whether this is a code bug or compliance config.',
  },
];

export const NewRequestPage: React.FC<Props> = ({
  requests,
  selectedId,
  bundle,
  health,
  loadingBundle,
  onSelectRequest,
  onCreateRequest,
  onSendMessage,
}) => {
  const [creatingNew, setCreatingNew] = useState(!selectedId);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [priority, setPriority] = useState('medium');
  const [autoRun, setAutoRun] = useState(true);
  const [replyText, setReplyText] = useState('');
  const [msgType, setMsgType] = useState('clarification_answer');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || !description.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      await onCreateRequest({ title: title.trim(), description: description.trim(), priority, auto_run: autoRun });
      setTitle('');
      setDescription('');
      setCreatingNew(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create request');
    } finally {
      setSubmitting(false);
    }
  };

  const handleReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!bundle || !replyText.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      await onSendMessage(bundle.request.id, { content: replyText.trim(), message_type: msgType, run_agent: autoRun });
      setReplyText('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to send reply');
    } finally {
      setSubmitting(false);
    }
  };

  const clarifyingQs = bundle?.request.requirements?.clarifying_questions || [];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-50">New Request & Intake Chat</h2>
          <p className="text-sm text-zinc-500 dark:text-zinc-400">
            Describe a problem in natural language; ResolveAI dynamically gathers missing requirements and tracks the conversation.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setCreatingNew(true)}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white"
        >
          <MessageSquarePlus className="w-3.5 h-3.5" /> Start New Conversation
        </button>
      </div>

      {!health?.gemini_configured && (
        <div className="rounded-xl border border-amber-200 dark:border-amber-500/30 bg-amber-50 dark:bg-amber-500/10 p-3.5 text-xs text-amber-800 dark:text-amber-200 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>
            <code>GEMINI_API_KEY</code> is not configured in environment variables. Submitting with Auto-run AI enabled will return an explicit HTTP 503 configuration error; uncheck Auto-run to store intake records without calling Gemini.
          </span>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-200 dark:border-rose-500/30 bg-rose-50 dark:bg-rose-500/10 p-3.5 text-xs text-rose-700 dark:text-rose-300">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Conversation list */}
        <div className="lg:col-span-4 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 space-y-3 shadow-sm">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
            Conversations ({requests.length})
          </h3>
          {requests.length === 0 ? (
            <p className="text-xs text-zinc-500 dark:text-zinc-400 py-4 text-center">No active conversations yet.</p>
          ) : (
            <div className="space-y-2 max-h-[540px] overflow-y-auto pr-1">
              {requests.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => {
                    setCreatingNew(false);
                    onSelectRequest(r.id);
                  }}
                  className={`w-full text-left rounded-lg p-3 border transition space-y-1.5 ${
                    !creatingNew && selectedId === r.id
                      ? 'border-indigo-500 bg-indigo-50/70 dark:bg-indigo-500/10'
                      : 'border-zinc-200 dark:border-zinc-800 hover:bg-zinc-50 dark:hover:bg-zinc-800/40'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-mono text-indigo-600 dark:text-indigo-400">{r.id}</span>
                    <StatusBadge value={r.status} />
                  </div>
                  <div className="text-xs font-medium text-zinc-900 dark:text-zinc-100 line-clamp-2">{r.title}</div>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Right pane: either New Request form or Active Chat */}
        <div className="lg:col-span-8 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5 shadow-sm">
          {creatingNew || !bundle ? (
            <form onSubmit={handleCreate} className="space-y-4">
              <div className="flex flex-wrap gap-2">
                <span className="text-xs text-zinc-500 self-center">Templates:</span>
                {STARTER_PROMPTS.map((tpl) => (
                  <button
                    key={tpl.label}
                    type="button"
                    onClick={() => {
                      setTitle(tpl.title);
                      setDescription(tpl.description);
                      setPriority(tpl.priority);
                    }}
                    className="text-xs px-2.5 py-1 rounded-md border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-800 hover:bg-zinc-100 dark:hover:bg-zinc-700 text-zinc-700 dark:text-zinc-200"
                  >
                    {tpl.label}
                  </button>
                ))}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
                <input
                  type="text"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Request summary title..."
                  className="md:col-span-3 rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 text-sm text-zinc-900 dark:text-zinc-100"
                />
                <select
                  value={priority}
                  onChange={(e) => setPriority(e.target.value)}
                  className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 text-sm text-zinc-900 dark:text-zinc-100"
                >
                  <option value="low">Low</option>
                  <option value="medium">Medium</option>
                  <option value="high">High</option>
                  <option value="critical">Critical</option>
                </select>
              </div>

              <textarea
                rows={5}
                required
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Describe the business problem, bug symptoms, operational blocker, or stakeholder requirements..."
                className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 text-sm text-zinc-900 dark:text-zinc-100"
              />

              <div className="flex flex-wrap items-center justify-between gap-3">
                <label className="flex items-center gap-2 text-xs text-zinc-600 dark:text-zinc-400">
                  <input type="checkbox" checked={autoRun} onChange={(e) => setAutoRun(e.target.checked)} />
                  Auto-run Gemini requirement gathering & workflow
                </label>
                <button
                  type="submit"
                  disabled={submitting}
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-medium text-white"
                >
                  {submitting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
                  {submitting ? 'Submitting...' : 'Submit Request'}
                </button>
              </div>
            </form>
          ) : loadingBundle ? (
            <div className="flex items-center justify-center h-64 text-xs text-zinc-500 gap-2">
              <Loader2 className="w-4 h-4 animate-spin" /> Loading conversation...
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-2 pb-3 border-b border-zinc-200 dark:border-zinc-800">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-mono text-indigo-600 dark:text-indigo-400">{bundle.request.id}</span>
                    <StatusBadge value={bundle.request.current_classification} />
                    <StatusBadge value={bundle.request.status} />
                    <span className="text-xs text-zinc-500">
                      Context: {bundle.request.sufficient_context ? 'Sufficient' : 'Gathering'}
                    </span>
                  </div>
                  <h3 className="text-base font-semibold text-zinc-900 dark:text-zinc-50 mt-1">{bundle.request.title}</h3>
                </div>
              </div>

              {clarifyingQs.length > 0 && (
                <div className="rounded-lg border border-sky-200 dark:border-sky-500/30 bg-sky-50 dark:bg-sky-500/10 p-3 text-xs space-y-1">
                  <div className="font-semibold text-sky-800 dark:text-sky-200">Contextual Follow-up Questions</div>
                  <ul className="list-disc list-inside text-sky-700 dark:text-sky-300 space-y-0.5">
                    {clarifyingQs.map((q, idx) => <li key={idx}>{q}</li>)}
                  </ul>
                </div>
              )}

              <div className="space-y-2.5 max-h-[380px] overflow-y-auto pr-1">
                {bundle.messages.map((m) => {
                  const isAgent = m.sender_role === 'agent';
                  return (
                    <div
                      key={m.id}
                      className={`rounded-xl p-3 text-xs border ${
                        isAgent
                          ? 'border-indigo-200 dark:border-indigo-500/30 bg-indigo-50/70 dark:bg-indigo-500/10'
                          : 'border-zinc-200 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950'
                      }`}
                    >
                      <div className="flex items-center justify-between mb-1">
                        <span className="font-semibold text-zinc-900 dark:text-zinc-100 flex items-center gap-1.5">
                          {isAgent ? <Bot className="w-3.5 h-3.5 text-indigo-500" /> : <User className="w-3.5 h-3.5 text-zinc-500" />}
                          {m.sender_name} <span className="font-normal text-zinc-500">({m.message_type})</span>
                        </span>
                        <span className="text-[10px] text-zinc-400">{new Date(m.created_at).toLocaleString()}</span>
                      </div>
                      <pre className="whitespace-pre-wrap font-sans text-zinc-700 dark:text-zinc-200">{m.content}</pre>
                    </div>
                  );
                })}
              </div>

              <form onSubmit={handleReply} className="pt-3 border-t border-zinc-200 dark:border-zinc-800 flex flex-wrap gap-2">
                <select
                  value={msgType}
                  onChange={(e) => setMsgType(e.target.value)}
                  className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-2.5 py-2 text-xs text-zinc-800 dark:text-zinc-200"
                >
                  <option value="clarification_answer">Clarification Answer</option>
                  <option value="follow_up">Follow-up</option>
                  <option value="user_input">Stakeholder Input</option>
                </select>
                <input
                  type="text"
                  value={replyText}
                  onChange={(e) => setReplyText(e.target.value)}
                  placeholder="Provide missing details, follow-up info, or another stakeholder position..."
                  className="flex-1 rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 text-xs text-zinc-900 dark:text-zinc-100"
                />
                <button
                  type="submit"
                  disabled={submitting || !replyText.trim()}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-medium text-white"
                >
                  <Send className="w-3.5 h-3.5" /> Send
                </button>
              </form>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
