import React, { useState } from 'react';
import { BookOpen, CheckCircle2, Loader2, Plus, Search } from 'lucide-react';
import type { KnowledgeRecordItem, UserRole } from '../types';

interface Props {
  records: KnowledgeRecordItem[];
  loading: boolean;
  error: string | null;
  userRole: UserRole;
  onSearch: (query: string, includeStale: boolean) => Promise<void>;
  onAdd: (payload: {
    record_type: string;
    title: string;
    issue_description: string;
    resolution: string;
    business_rule: string;
    source_reference: string;
    tags: string[];
  }) => Promise<void>;
  onVerify: (kbId: string) => Promise<void>;
}

export const KnowledgeBasePage: React.FC<Props> = ({
  records,
  loading,
  error,
  userRole,
  onSearch,
  onAdd,
  onVerify,
}) => {
  const [query, setQuery] = useState('');
  const [includeStale, setIncludeStale] = useState(true);
  const [showAdd, setShowAdd] = useState(false);
  const [title, setTitle] = useState('');
  const [recordType, setRecordType] = useState('historical_issue');
  const [issueDesc, setIssueDesc] = useState('');
  const [resolution, setResolution] = useState('');
  const [rule, setRule] = useState('');
  const [sourceRef, setSourceRef] = useState('');
  const [tags, setTags] = useState('');
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const canWrite = userRole === 'developer' || userRole === 'manager';

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-50">Knowledge Base</h2>
          <p className="text-sm text-zinc-500 dark:text-zinc-400">
            Search historical issues, resolutions, and compliance rules with source references and freshness verification.
          </p>
        </div>

        <button
          type="button"
          disabled={!canWrite}
          title={!canWrite ? 'Requires developer or manager role' : 'Add knowledge record'}
          onClick={() => setShowAdd(!showAdd)}
          className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-xs font-medium text-white"
        >
          <Plus className="w-3.5 h-3.5" /> Add Record
        </button>
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSearch(query, includeStale);
        }}
        className="flex flex-wrap items-center gap-3 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 shadow-sm"
      >
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search historical issues, resolutions, tags, or business rules..."
            className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 pl-9 pr-3 py-2 text-xs"
          />
        </div>
        <label className="flex items-center gap-2 text-xs text-zinc-600 dark:text-zinc-300">
          <input
            type="checkbox"
            checked={includeStale}
            onChange={(e) => {
              const next = e.target.checked;
              setIncludeStale(next);
              onSearch(query, next);
            }}
          />
          Include stale records
        </label>
        <button type="submit" className="px-4 py-2 rounded-lg bg-zinc-900 dark:bg-zinc-100 text-white dark:text-zinc-900 text-xs font-medium">
          Search
        </button>
      </form>

      {(error || actionError) && (
        <div className="rounded-xl border border-rose-200 dark:border-rose-500/30 bg-rose-50 dark:bg-rose-500/10 p-3.5 text-xs text-rose-700 dark:text-rose-300">
          {actionError || error}
        </div>
      )}

      {showAdd && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setActionError(null);
            try {
              await onAdd({
                record_type: recordType,
                title,
                issue_description: issueDesc,
                resolution,
                business_rule: rule,
                source_reference: sourceRef,
                tags: tags.split(',').map((s) => s.trim()).filter(Boolean),
              });
              setTitle('');
              setIssueDesc('');
              setResolution('');
              setRule('');
              setSourceRef('');
              setTags('');
              setShowAdd(false);
            } catch (err) {
              setActionError(err instanceof Error ? err.message : 'Failed to save knowledge record');
            } finally {
              setBusy(false);
            }
          }}
          className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 space-y-3 text-xs shadow-sm"
        >
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <input required placeholder="Title" value={title} onChange={(e) => setTitle(e.target.value)} className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2" />
            <select value={recordType} onChange={(e) => setRecordType(e.target.value)} className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2">
              <option value="historical_issue">historical_issue</option>
              <option value="resolution">resolution</option>
              <option value="business_rule">business_rule</option>
              <option value="postmortem">postmortem</option>
            </select>
          </div>
          <input required placeholder="Historical issue description" value={issueDesc} onChange={(e) => setIssueDesc(e.target.value)} className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2" />
          <input required placeholder="Resolution" value={resolution} onChange={(e) => setResolution(e.target.value)} className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2" />
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <input placeholder="Business rule" value={rule} onChange={(e) => setRule(e.target.value)} className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2" />
            <input required placeholder="Source reference (e.g. docs/rule.md)" value={sourceRef} onChange={(e) => setSourceRef(e.target.value)} className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2" />
            <input placeholder="Comma tags" value={tags} onChange={(e) => setTags(e.target.value)} className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2" />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setShowAdd(false)} className="px-3 py-1.5 rounded-lg border border-zinc-200 dark:border-zinc-700">
              Cancel
            </button>
            <button type="submit" disabled={busy} className="px-4 py-1.5 rounded-lg bg-emerald-600 text-white font-medium">
              Save Record
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <div className="flex items-center justify-center h-48 text-sm text-zinc-500 gap-2">
          <Loader2 className="w-4 h-4 animate-spin" /> Searching knowledge base...
        </div>
      ) : records.length === 0 ? (
        <div className="rounded-xl border border-dashed border-zinc-300 dark:border-zinc-700 p-10 text-center space-y-2">
          <BookOpen className="w-8 h-8 text-zinc-400 mx-auto" />
          <p className="text-sm font-medium text-zinc-700 dark:text-zinc-300">No matching knowledge records</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {records.map((kb) => (
            <div key={kb.id} className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 space-y-2 text-xs shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-indigo-600 dark:text-indigo-400">{kb.id} • {kb.record_type}</span>
                <span
                  className={`px-2 py-0.5 rounded-md border text-[11px] font-medium ${
                    kb.is_fresh
                      ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-500/30'
                      : 'bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/30'
                  }`}
                >
                  {kb.freshness_status}
                </span>
              </div>
              <h3 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">{kb.title}</h3>
              <p className="text-zinc-600 dark:text-zinc-300"><strong>Issue:</strong> {kb.issue_description}</p>
              <p className="text-zinc-600 dark:text-zinc-300"><strong>Resolution:</strong> {kb.resolution}</p>
              {kb.business_rule && <p className="text-indigo-700 dark:text-indigo-300"><strong>Rule:</strong> {kb.business_rule}</p>}
              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-zinc-100 dark:border-zinc-800">
                <span className="font-mono text-[11px] text-zinc-500">Source: {kb.source_reference}</span>
                {!kb.is_fresh && canWrite && (
                  <button
                    type="button"
                    onClick={async () => {
                      setActionError(null);
                      try {
                        await onVerify(kb.id);
                      } catch (err) {
                        setActionError(err instanceof Error ? err.message : 'Failed to verify knowledge record');
                      }
                    }}
                    className="inline-flex items-center gap-1 text-emerald-600 dark:text-emerald-400 hover:underline font-medium"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" /> Re-verify Freshness
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
