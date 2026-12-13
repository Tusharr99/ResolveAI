import React, { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  Edit3,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Power,
  Search,
  ShieldAlert,
  Trash2,
  UserCog,
  UserPlus,
  Users,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import type { AdminUsersResponse, UserAccount } from '../types';

interface Props {
  currentUser: UserAccount;
  onUsersMutated?: () => Promise<void> | void;
}

type ConfirmModalState =
  | { kind: 'status'; user: UserAccount; nextActive: boolean }
  | { kind: 'delete'; user: UserAccount }
  | { kind: 'role'; user: UserAccount; nextRole: 'requester' | 'developer' | 'manager' }
  | null;

const ROLE_BADGE_MAP: Record<string, string> = {
  requester: 'bg-sky-50 text-sky-700 border-sky-200 dark:bg-sky-500/15 dark:text-sky-300 dark:border-sky-500/30',
  developer: 'bg-indigo-50 text-indigo-700 border-indigo-200 dark:bg-indigo-500/15 dark:text-indigo-300 dark:border-indigo-500/30',
  manager: 'bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/30',
  admin: 'bg-purple-50 text-purple-700 border-purple-200 dark:bg-purple-500/15 dark:text-purple-300 dark:border-purple-500/30',
};

export const AdminDashboardPage: React.FC<Props> = ({ currentUser, onUsersMutated }) => {
  const [data, setData] = useState<AdminUsersResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [page, setPage] = useState(1);
  const pageSize = 8;

  // Create User modal
  const [showCreate, setShowCreate] = useState(false);
  const [createName, setCreateName] = useState('');
  const [createEmail, setCreateEmail] = useState('');
  const [createRole, setCreateRole] = useState<'requester' | 'developer' | 'manager'>('developer');
  const [createPassword, setCreatePassword] = useState('');
  const [showCreatePw, setShowCreatePw] = useState(false);

  // Edit User modal
  const [editingUser, setEditingUser] = useState<UserAccount | null>(null);
  const [editName, setEditName] = useState('');
  const [editEmail, setEditEmail] = useState('');

  // Reset Password modal
  const [resetTarget, setResetTarget] = useState<UserAccount | null>(null);
  const [resetPw, setResetPw] = useState('');
  const [showResetPw, setShowResetPw] = useState(false);

  // Sensitive action confirmation modal
  const [confirmModal, setConfirmModal] = useState<ConfirmModalState>(null);
  const [busy, setBusy] = useState(false);

  const loadUsers = useCallback(async () => {
    if (currentUser.role !== 'admin') return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.adminListUsers({
        q: search.trim(),
        role: roleFilter,
        status: statusFilter,
        page,
        page_size: pageSize,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load user directory');
    } finally {
      setLoading(false);
    }
  }, [currentUser.role, search, roleFilter, statusFilter, page]);

  useEffect(() => {
    loadUsers();
  }, [loadUsers]);

  if (currentUser.role !== 'admin') {
    return (
      <div className="rounded-xl border border-amber-200 dark:border-amber-500/30 bg-amber-50 dark:bg-amber-500/10 p-8 text-center space-y-2">
        <ShieldAlert className="w-8 h-8 text-amber-500 mx-auto" />
        <h3 className="text-base font-semibold text-zinc-900 dark:text-zinc-100">Admin Dashboard Restricted</h3>
        <p className="text-xs text-zinc-600 dark:text-zinc-300">
          Platform user management requires the <strong>admin</strong> role. Server RBAC blocks non-admin access.
        </p>
      </div>
    );
  }

  const runAction = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      await fn();
      await loadUsers();
      await onUsersMutated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Operation failed');
    } finally {
      setBusy(false);
    }
  };

  const summary = data?.summary ?? {
    total_users: 0,
    total_requesters: 0,
    total_developers: 0,
    total_managers: 0,
    total_admins: 0,
    active_users: 0,
    inactive_users: 0,
  };

  const cards = [
    { label: 'Total Users', value: summary.total_users },
    { label: 'Requesters', value: summary.total_requesters },
    { label: 'Developers', value: summary.total_developers },
    { label: 'Managers', value: summary.total_managers },
    { label: 'Admins', value: summary.total_admins },
    { label: 'Active Users', value: summary.active_users },
    { label: 'Inactive Users', value: summary.inactive_users },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-zinc-900 dark:text-zinc-50 flex items-center gap-2">
            <Users className="w-5 h-5 text-indigo-500" /> Admin Dashboard & User Management
          </h2>
          <p className="text-sm text-zinc-500 dark:text-zinc-400">
            Manage platform accounts, roles, account activation, password resets, and platform access safely.
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            setShowCreate(true);
            setError(null);
            setFeedback(null);
          }}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white shadow-sm"
        >
          <UserPlus className="w-3.5 h-3.5" /> Create User
        </button>
      </div>

      {/* 7 Overview Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3">
        {cards.map((c) => (
          <div
            key={c.label}
            className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-3.5 shadow-sm"
          >
            <div className="text-[11px] font-medium text-zinc-500 dark:text-zinc-400">{c.label}</div>
            <div className="mt-1.5 text-xl font-semibold text-zinc-900 dark:text-zinc-50">{c.value}</div>
          </div>
        ))}
      </div>

      {feedback && (
        <div className="rounded-xl border border-emerald-200 dark:border-emerald-500/30 bg-emerald-50 dark:bg-emerald-500/10 p-3 text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" /> {feedback}
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-200 dark:border-rose-500/30 bg-rose-50 dark:bg-rose-500/10 p-3 text-xs text-rose-700 dark:text-rose-300">
          {error}
        </div>
      )}

      {/* Search & Filters */}
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-4 shadow-sm text-xs">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search by full name or email..."
            className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 pl-9 pr-3 py-2"
          />
        </div>

        <select
          aria-label="Filter by role"
          value={roleFilter}
          onChange={(e) => {
            setRoleFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2"
        >
          <option value="">All roles</option>
          <option value="requester">Requester</option>
          <option value="developer">Developer</option>
          <option value="manager">Manager</option>
          <option value="admin">Admin</option>
        </select>

        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2"
        >
          <option value="all">All statuses</option>
          <option value="active">Active only</option>
          <option value="inactive">Inactive only</option>
        </select>
      </div>

      {/* User Management Table */}
      <div className="rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 overflow-hidden shadow-sm">
        {loading && !data ? (
          <div className="flex items-center justify-center h-48 text-sm text-zinc-500 gap-2">
            <Loader2 className="w-4 h-4 animate-spin" /> Loading user directory...
          </div>
        ) : !data || data.items.length === 0 ? (
          <div className="p-10 text-center text-sm text-zinc-500">No users match the selected filters.</div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-zinc-50 dark:bg-zinc-950 border-b border-zinc-200 dark:border-zinc-800 text-zinc-500">
                  <tr>
                    <th className="py-2.5 px-4">Full Name</th>
                    <th className="py-2.5 px-4">Email</th>
                    <th className="py-2.5 px-4">Role</th>
                    <th className="py-2.5 px-4">Account Status</th>
                    <th className="py-2.5 px-4">Created Date</th>
                    <th className="py-2.5 px-4">Last Login</th>
                    <th className="py-2.5 px-4 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-100 dark:divide-zinc-800">
                  {data.items.map((u) => {
                    const isSelf = u.id === currentUser.id;
                    const isLastAdmin = u.role === 'admin' && u.is_active && summary.total_admins <= 1;
                    return (
                      <tr key={u.id} className="hover:bg-zinc-50 dark:hover:bg-zinc-800/40">
                        <td className="py-3 px-4 font-medium text-zinc-900 dark:text-zinc-100">
                          {u.full_name} {isSelf && <span className="text-[10px] text-indigo-500">(You)</span>}
                        </td>
                        <td className="py-3 px-4 font-mono text-zinc-600 dark:text-zinc-300">{u.email}</td>
                        <td className="py-3 px-4">
                          <span className={`px-2 py-0.5 rounded-md border text-[11px] font-medium ${ROLE_BADGE_MAP[u.role] || ''}`}>
                            {u.role}
                          </span>
                        </td>
                        <td className="py-3 px-4">
                          <span
                            className={`px-2 py-0.5 rounded-md border text-[11px] font-medium ${
                              u.is_active
                                ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-500/30'
                                : 'bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-500/15 dark:text-rose-300 dark:border-rose-500/30'
                            }`}
                          >
                            {u.is_active ? 'Active' : 'Inactive'}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-zinc-500 whitespace-nowrap">
                          {new Date(u.created_at).toLocaleDateString()}
                        </td>
                        <td className="py-3 px-4 text-zinc-500 whitespace-nowrap">
                          {u.last_login_at ? new Date(u.last_login_at).toLocaleString() : 'Never'}
                        </td>
                        <td className="py-3 px-4 text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => {
                                setEditingUser(u);
                                setEditName(u.full_name);
                                setEditEmail(u.email);
                              }}
                              title="Edit User"
                              className="px-2 py-1 rounded border border-zinc-200 dark:border-zinc-700 hover:bg-zinc-100 dark:hover:bg-zinc-800 inline-flex items-center gap-1"
                            >
                              <Edit3 className="w-3 h-3" /> Edit
                            </button>

                            <button
                              type="button"
                              disabled={isSelf}
                              title={isSelf ? 'Cannot change your own Admin role' : 'Change Role'}
                              onClick={() =>
                                setConfirmModal({
                                  kind: 'role',
                                  user: u,
                                  nextRole: u.role === 'requester' ? 'developer' : u.role === 'developer' ? 'manager' : 'requester',
                                })
                              }
                              className="px-2 py-1 rounded border border-zinc-200 dark:border-zinc-700 hover:bg-zinc-100 dark:hover:bg-zinc-800 disabled:opacity-40 inline-flex items-center gap-1"
                            >
                              <UserCog className="w-3 h-3" /> Role
                            </button>

                            <button
                              type="button"
                              disabled={u.is_active && (isSelf || isLastAdmin)}
                              title={
                                u.is_active && (isSelf || isLastAdmin)
                                  ? 'Cannot deactivate self or last active Admin'
                                  : u.is_active
                                  ? 'Deactivate User'
                                  : 'Activate User'
                              }
                              onClick={() => setConfirmModal({ kind: 'status', user: u, nextActive: !u.is_active })}
                              className="px-2 py-1 rounded border border-zinc-200 dark:border-zinc-700 hover:bg-zinc-100 dark:hover:bg-zinc-800 disabled:opacity-40 inline-flex items-center gap-1"
                            >
                              <Power className="w-3 h-3" /> {u.is_active ? 'Deactivate' : 'Activate'}
                            </button>

                            <button
                              type="button"
                              onClick={() => {
                                setResetTarget(u);
                                setResetPw('');
                                setShowResetPw(false);
                              }}
                              title="Reset Password"
                              className="px-2 py-1 rounded border border-zinc-200 dark:border-zinc-700 hover:bg-zinc-100 dark:hover:bg-zinc-800 inline-flex items-center gap-1"
                            >
                              <KeyRound className="w-3 h-3" /> Reset PW
                            </button>

                            <button
                              type="button"
                              disabled={isSelf || isLastAdmin}
                              title={isSelf || isLastAdmin ? 'Cannot remove self or last active Admin' : 'Remove User'}
                              onClick={() => setConfirmModal({ kind: 'delete', user: u })}
                              className="px-2 py-1 rounded border border-rose-200 dark:border-rose-500/40 text-rose-700 dark:text-rose-300 hover:bg-rose-50 dark:hover:bg-rose-500/10 disabled:opacity-40 inline-flex items-center gap-1"
                            >
                              <Trash2 className="w-3 h-3" /> Remove
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            <div className="flex items-center justify-between px-4 py-3 border-t border-zinc-200 dark:border-zinc-800 text-xs text-zinc-500">
              <span>
                Showing page {data.page} of {data.total_pages} ({data.total} user{data.total === 1 ? '' : 's'})
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={data.page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="px-3 py-1 rounded border border-zinc-200 dark:border-zinc-700 disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={data.page >= data.total_pages}
                  onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
                  className="px-3 py-1 rounded border border-zinc-200 dark:border-zinc-700 disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
          </>
        )}
      </div>

      {/* Create User Modal */}
      {showCreate && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-2xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5 space-y-4 shadow-xl text-xs">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold">Create User Account</h3>
              <button type="button" onClick={() => setShowCreate(false)} className="text-zinc-500">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                runAction(async () => {
                  const res = await api.adminCreateUser({
                    full_name: createName.trim(),
                    email: createEmail.trim(),
                    role: createRole,
                    temporary_password: createPassword,
                  });
                  setFeedback(`Created ${res.user.role} account for ${res.user.email}.`);
                  setShowCreate(false);
                  setCreateName('');
                  setCreateEmail('');
                  setCreatePassword('');
                });
              }}
              className="space-y-3"
            >
              <div>
                <label className="block font-medium mb-1">Full Name</label>
                <input
                  required
                  type="text"
                  value={createName}
                  onChange={(e) => setCreateName(e.target.value)}
                  placeholder="e.g. Developer 02"
                  className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block font-medium mb-1">Email Address</label>
                <input
                  required
                  type="email"
                  value={createEmail}
                  onChange={(e) => setCreateEmail(e.target.value)}
                  placeholder="e.g. developer02@gmail.com"
                  className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block font-medium mb-1">Role (Requester / Developer / Manager)</label>
                <select
                  value={createRole}
                  onChange={(e) => setCreateRole(e.target.value as 'requester' | 'developer' | 'manager')}
                  className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 text-sm"
                >
                  <option value="requester">Requester</option>
                  <option value="developer">Developer</option>
                  <option value="manager">Manager</option>
                </select>
                <p className="text-[11px] text-zinc-500 mt-1">
                  Admin accounts are restricted and cannot be created from this ordinary form.
                </p>
              </div>
              <div>
                <label className="block font-medium mb-1">Temporary Password</label>
                <div className="relative">
                  <input
                    required
                    type={showCreatePw ? 'text' : 'password'}
                    value={createPassword}
                    onChange={(e) => setCreatePassword(e.target.value)}
                    placeholder="Min 8 chars, upper/lower/number/symbol"
                    className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 pr-9 text-sm"
                  />
                  <button
                    type="button"
                    onClick={() => setShowCreatePw((v) => !v)}
                    className="absolute right-2.5 top-2.5 text-zinc-500"
                    aria-label="Toggle password visibility"
                  >
                    {showCreatePw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
              {error && (
                <div className="rounded-lg border border-rose-200 dark:border-rose-500/30 bg-rose-50 dark:bg-rose-500/10 p-2.5 text-rose-700 dark:text-rose-300">
                  {error}
                </div>
              )}
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setShowCreate(false)} className="px-3 py-1.5 rounded-lg border border-zinc-200 dark:border-zinc-700">
                  Cancel
                </button>
                <button type="submit" disabled={busy} className="px-4 py-1.5 rounded-lg bg-indigo-600 text-white font-medium disabled:opacity-50">
                  {busy ? 'Creating...' : 'Create Account'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Edit User Modal */}
      {editingUser && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-2xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5 space-y-4 shadow-xl text-xs">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold">Edit User — {editingUser.email}</h3>
              <button type="button" onClick={() => setEditingUser(null)} className="text-zinc-500">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                runAction(async () => {
                  const res = await api.adminUpdateUser(editingUser.id, {
                    full_name: editName.trim(),
                    email: editEmail.trim(),
                  });
                  setFeedback(`Updated user profile for ${res.user.email}.`);
                  setEditingUser(null);
                });
              }}
              className="space-y-3"
            >
              <div>
                <label className="block font-medium mb-1">Full Name</label>
                <input
                  required
                  type="text"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block font-medium mb-1">Email Address</label>
                <input
                  required
                  type="email"
                  value={editEmail}
                  onChange={(e) => setEditEmail(e.target.value)}
                  className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 text-sm"
                />
              </div>
              {error && (
                <div className="rounded-lg border border-rose-200 dark:border-rose-500/30 bg-rose-50 dark:bg-rose-500/10 p-2.5 text-rose-700 dark:text-rose-300">
                  {error}
                </div>
              )}
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setEditingUser(null)} className="px-3 py-1.5 rounded-lg border border-zinc-200 dark:border-zinc-700">
                  Cancel
                </button>
                <button type="submit" disabled={busy} className="px-4 py-1.5 rounded-lg bg-indigo-600 text-white font-medium disabled:opacity-50">
                  Save Changes
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Reset Password Modal */}
      {resetTarget && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-2xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5 space-y-4 shadow-xl text-xs">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold">Reset Password — {resetTarget.email}</h3>
              <button type="button" onClick={() => setResetTarget(null)} className="text-zinc-500">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                runAction(async () => {
                  const res = await api.adminResetPassword(resetTarget.id, resetPw);
                  setFeedback(res.message);
                  setResetTarget(null);
                  setResetPw('');
                });
              }}
              className="space-y-3"
            >
              <div>
                <label className="block font-medium mb-1">New Password</label>
                <div className="relative">
                  <input
                    required
                    type={showResetPw ? 'text' : 'password'}
                    value={resetPw}
                    onChange={(e) => setResetPw(e.target.value)}
                    placeholder="Min 8 chars, upper/lower/number/symbol"
                    className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 pr-9 text-sm"
                  />
                  <button
                    type="button"
                    onClick={() => setShowResetPw((v) => !v)}
                    className="absolute right-2.5 top-2.5 text-zinc-500"
                    aria-label="Toggle reset password visibility"
                  >
                    {showResetPw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
              {error && (
                <div className="rounded-lg border border-rose-200 dark:border-rose-500/30 bg-rose-50 dark:bg-rose-500/10 p-2.5 text-rose-700 dark:text-rose-300">
                  {error}
                </div>
              )}
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setResetTarget(null)} className="px-3 py-1.5 rounded-lg border border-zinc-200 dark:border-zinc-700">
                  Cancel
                </button>
                <button type="submit" disabled={busy} className="px-4 py-1.5 rounded-lg bg-amber-600 text-white font-medium disabled:opacity-50">
                  Confirm Password Reset
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Confirmation Dialog for Role Change / Activate-Deactivate / Remove User */}
      {confirmModal && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-2xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-5 space-y-4 shadow-xl text-xs">
            <h3 className="text-sm font-semibold">
              {confirmModal.kind === 'delete'
                ? 'Confirm User Removal'
                : confirmModal.kind === 'status'
                ? `Confirm Account ${confirmModal.nextActive ? 'Activation' : 'Deactivation'}`
                : 'Change User Role'}
            </h3>

            {confirmModal.kind === 'role' && (
              <div className="space-y-2">
                <p className="text-zinc-600 dark:text-zinc-300">
                  Select new role for <strong>{confirmModal.user.full_name}</strong> ({confirmModal.user.email}):
                </p>
                <select
                  value={confirmModal.nextRole}
                  onChange={(e) =>
                    setConfirmModal({
                      ...confirmModal,
                      nextRole: e.target.value as 'requester' | 'developer' | 'manager',
                    })
                  }
                  className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 text-sm"
                >
                  <option value="requester">Requester</option>
                  <option value="developer">Developer</option>
                  <option value="manager">Manager</option>
                </select>
              </div>
            )}

            {confirmModal.kind === 'status' && (
              <p className="text-zinc-600 dark:text-zinc-300">
                Are you sure you want to {confirmModal.nextActive ? 'activate' : 'deactivate'}{' '}
                <strong>{confirmModal.user.email}</strong>? Inactive users cannot log in.
              </p>
            )}

            {confirmModal.kind === 'delete' && (
              <p className="text-rose-700 dark:text-rose-300">
                Remove <strong>{confirmModal.user.full_name}</strong> ({confirmModal.user.email})? The account will be
                soft-deleted and deactivated while preserving historical requests and audit logs.
              </p>
            )}

            {error && (
              <div className="rounded-lg border border-rose-200 dark:border-rose-500/30 bg-rose-50 dark:bg-rose-500/10 p-2.5 text-rose-700 dark:text-rose-300">
                {error}
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setConfirmModal(null)}
                className="px-3 py-1.5 rounded-lg border border-zinc-200 dark:border-zinc-700"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  const modal = confirmModal;
                  runAction(async () => {
                    if (modal.kind === 'status') {
                      await api.adminChangeStatus(modal.user.id, modal.nextActive);
                      setFeedback(`Account ${modal.user.email} ${modal.nextActive ? 'activated' : 'deactivated'}.`);
                    } else if (modal.kind === 'role') {
                      await api.adminChangeRole(modal.user.id, modal.nextRole, false);
                      setFeedback(`Updated role for ${modal.user.email} to ${modal.nextRole}.`);
                    } else if (modal.kind === 'delete') {
                      const res = await api.adminDeleteUser(modal.user.id);
                      setFeedback(res.message);
                    }
                    setConfirmModal(null);
                  });
                }}
                className={`px-4 py-1.5 rounded-lg text-white font-medium disabled:opacity-50 ${
                  confirmModal.kind === 'delete' ? 'bg-rose-600 hover:bg-rose-500' : 'bg-indigo-600 hover:bg-indigo-500'
                }`}
              >
                {busy ? 'Applying...' : 'Confirm'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
