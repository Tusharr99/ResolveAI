import React, { useCallback, useEffect, useState } from 'react';
import {
  BookOpen,
  Bot,
  Eye,
  EyeOff,
  FileText,
  History,
  LayoutDashboard,
  Lock,
  LogOut,
  Menu,
  MessageSquarePlus,
  Moon,
  Shield,
  Sun,
  Ticket,
  UserPlus,
  Users,
  Wrench,
  X,
} from 'lucide-react';
import { api, getStoredToken, setStoredToken } from './api/client';
import { AdminDashboardPage } from './pages/AdminDashboardPage';
import { AuditLogsPage } from './pages/AuditLogsPage';
import { IssueWorkspacePage } from './pages/IssueWorkspacePage';
import { KnowledgeBasePage } from './pages/KnowledgeBasePage';
import { NewRequestPage } from './pages/NewRequestPage';
import { OverviewPage, type PageKey } from './pages/OverviewPage';
import { PrdWorkspacePage } from './pages/PrdWorkspacePage';
import { TicketManagementPage } from './pages/TicketManagementPage';
import type {
  AuditLogItem,
  HealthState,
  KnowledgeRecordItem,
  OverviewResponse,
  RequestBundleResponse,
  RequestSummary,
  TicketItem,
  UserAccount,
  UserRole,
} from './types';

const PAGE_STORAGE_KEY = 'resolveai_active_page';

function isPageAllowedForRole(targetPage: PageKey, role: UserRole): boolean {
  if (targetPage === 'admin') return role === 'admin';
  if (targetPage === 'audit') return role !== 'requester';
  return true;
}

function defaultPageForRole(role: UserRole): PageKey {
  return role === 'admin' ? 'admin' : 'overview';
}

export function App() {
  const [page, setPage] = useState<PageKey>(() => {
    const saved = sessionStorage.getItem(PAGE_STORAGE_KEY) as PageKey | null;
    return saved || 'overview';
  });
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [darkMode, setDarkMode] = useState<boolean>(() => localStorage.getItem('resolveai_theme') === 'dark');

  const [currentUser, setCurrentUser] = useState<UserAccount | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [authView, setAuthView] = useState<'login' | 'signup'>('login');

  // Email-based Login state
  const [loginEmail, setLoginEmail] = useState('');
  const [loginPassword, setLoginPassword] = useState('');
  const [showLoginPw, setShowLoginPw] = useState(false);
  const [loginError, setLoginError] = useState<string | null>(null);
  const [loginSuccess, setLoginSuccess] = useState<string | null>(null);
  const [loggingIn, setLoggingIn] = useState(false);

  // Public Requester Sign Up state
  const [regFullName, setRegFullName] = useState('');
  const [regEmail, setRegEmail] = useState('');
  const [regPassword, setRegPassword] = useState('');
  const [regConfirmPassword, setRegConfirmPassword] = useState('');
  const [showRegPw, setShowRegPw] = useState(false);
  const [regError, setRegError] = useState<string | null>(null);
  const [registering, setRegistering] = useState(false);

  const [users, setUsers] = useState<UserAccount[]>([]);
  const [health, setHealth] = useState<HealthState | null>(null);
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [requests, setRequests] = useState<RequestSummary[]>([]);
  const [selectedRequestId, setSelectedRequestId] = useState<string | null>(null);
  const [bundle, setBundle] = useState<RequestBundleResponse | null>(null);
  const [tickets, setTickets] = useState<TicketItem[]>([]);
  const [knowledge, setKnowledge] = useState<KnowledgeRecordItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);

  const [loadingGlobal, setLoadingGlobal] = useState(false);
  const [loadingBundle, setLoadingBundle] = useState(false);
  const [globalError, setGlobalError] = useState<string | null>(null);
  const [auditError, setAuditError] = useState<string | null>(null);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', darkMode);
    localStorage.setItem('resolveai_theme', darkMode ? 'dark' : 'light');
  }, [darkMode]);

  useEffect(() => {
    api.getHealth().then(setHealth).catch(() => null);
    if (!getStoredToken()) {
      setAuthChecked(true);
      return;
    }
    api
      .me()
      .then((u) => {
        setCurrentUser(u);
        const saved = sessionStorage.getItem(PAGE_STORAGE_KEY) as PageKey | null;
        if (saved && isPageAllowedForRole(saved, u.role)) {
          setPage(saved);
        } else {
          setPage(defaultPageForRole(u.role));
        }
      })
      .catch(() => {
        setStoredToken(null);
        setCurrentUser(null);
      })
      .finally(() => setAuthChecked(true));
  }, []);

  useEffect(() => {
    if (currentUser) {
      if (!isPageAllowedForRole(page, currentUser.role)) {
        const fallback = defaultPageForRole(currentUser.role);
        setPage(fallback);
        sessionStorage.setItem(PAGE_STORAGE_KEY, fallback);
      } else {
        sessionStorage.setItem(PAGE_STORAGE_KEY, page);
      }
    }
  }, [currentUser, page]);

  const loadRequestBundle = useCallback(async (id: string) => {
    setLoadingBundle(true);
    try {
      setBundle(await api.getRequest(id));
    } catch {
      setBundle(null);
    } finally {
      setLoadingBundle(false);
    }
  }, []);

  const refreshAll = useCallback(async () => {
    if (!currentUser) return;
    setLoadingGlobal(true);
    setGlobalError(null);
    setAuditError(null);
    try {
      const [h, u, ov, reqs, tkts, kb] = await Promise.all([
        api.getHealth(),
        api.listUsers(),
        api.getOverview(),
        api.listRequests(),
        api.listTickets(),
        api.searchKnowledge('', true),
      ]);
      setHealth(h);
      setUsers(u);
      setOverview(ov);
      setRequests(reqs);
      setTickets(tkts);
      setKnowledge(kb);

      if (currentUser.role === 'requester' && bundle && bundle.request.requester_user_id !== currentUser.id) {
        setBundle(null);
      }
      if (!selectedRequestId && reqs.length > 0) {
        setSelectedRequestId(reqs[0].id);
      } else if (reqs.length === 0) {
        setSelectedRequestId(null);
        setBundle(null);
      } else if (selectedRequestId && reqs.some((r) => r.id === selectedRequestId)) {
        await loadRequestBundle(selectedRequestId);
      } else if (reqs.length > 0) {
        setSelectedRequestId(reqs[0].id);
      }

      if (currentUser.role !== 'requester') {
        try {
          setAuditLogs(await api.getAuditLogs());
        } catch (err) {
          setAuditLogs([]);
          setAuditError(err instanceof Error ? err.message : 'Audit access denied');
        }
      } else {
        setAuditLogs([]);
      }
    } catch (err) {
      setGlobalError(err instanceof Error ? err.message : 'Failed to connect to ResolveAI backend');
    } finally {
      setLoadingGlobal(false);
    }
  }, [bundle, currentUser, loadRequestBundle, selectedRequestId]);

  useEffect(() => {
    if (currentUser) {
      refreshAll();
    }
  }, [currentUser, refreshAll]);

  useEffect(() => {
    if (currentUser && selectedRequestId) {
      loadRequestBundle(selectedRequestId);
    }
  }, [currentUser, selectedRequestId, loadRequestBundle]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoggingIn(true);
    setLoginError(null);
    setLoginSuccess(null);
    try {
      const res = await api.login(loginEmail.trim(), loginPassword);
      setCurrentUser(res.user);
      const target = defaultPageForRole(res.user.role);
      setPage(target);
      sessionStorage.setItem(PAGE_STORAGE_KEY, target);
      setLoginPassword('');
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : 'Authentication failed');
    } finally {
      setLoggingIn(false);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setRegError(null);
    if (regPassword !== regConfirmPassword) {
      setRegError('Password and Confirm Password must match.');
      return;
    }
    setRegistering(true);
    try {
      const res = await api.register({
        full_name: regFullName.trim(),
        email: regEmail.trim(),
        password: regPassword,
        confirm_password: regConfirmPassword,
      });
      setLoginEmail(res.user.email);
      setLoginPassword('');
      setRegFullName('');
      setRegEmail('');
      setRegPassword('');
      setRegConfirmPassword('');
      setLoginSuccess(res.message);
      setAuthView('login');
    } catch (err) {
      setRegError(err instanceof Error ? err.message : 'Registration failed');
    } finally {
      setRegistering(false);
    }
  };

  const handleLogout = () => {
    setStoredToken(null);
    sessionStorage.removeItem(PAGE_STORAGE_KEY);
    setCurrentUser(null);
    setBundle(null);
    setRequests([]);
    setTickets([]);
    setSelectedRequestId(null);
    setAuditLogs([]);
    setAuthView('login');
  };

  if (!authChecked) {
    return (
      <div className="min-h-screen bg-zinc-50 dark:bg-zinc-950 flex items-center justify-center text-sm text-zinc-500">
        Verifying session...
      </div>
    );
  }

  if (!currentUser) {
    return (
      <div className="min-h-screen bg-zinc-50 dark:bg-zinc-950 text-zinc-900 dark:text-zinc-100 flex items-center justify-center p-4">
        <div className="w-full max-w-md rounded-2xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 p-6 shadow-sm space-y-5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-lg bg-indigo-600 flex items-center justify-center">
                <Bot className="w-5 h-5 text-white" />
              </div>
              <div>
                <h1 className="text-base font-bold">
                  {authView === 'login' ? 'ResolveAI Sign In' : 'Create Requester Account'}
                </h1>
                <p className="text-xs text-zinc-500 dark:text-zinc-400">
                  {authView === 'login'
                    ? 'Email & password authentication with RBAC'
                    : 'Public sign-up creates a Requester account'}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setDarkMode((d) => !d)}
              className="p-2 rounded-lg border border-zinc-200 dark:border-zinc-700"
              aria-label="Toggle theme"
            >
              {darkMode ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>
          </div>

          {authView === 'login' ? (
            <form onSubmit={handleLogin} className="space-y-3 text-xs">
              {loginSuccess && (
                <div className="rounded-lg border border-emerald-200 dark:border-emerald-500/30 bg-emerald-50 dark:bg-emerald-500/10 p-2.5 text-emerald-700 dark:text-emerald-300">
                  {loginSuccess}
                </div>
              )}
              <div>
                <label className="block font-medium mb-1">Email Address</label>
                <input
                  type="email"
                  required
                  value={loginEmail}
                  onChange={(e) => setLoginEmail(e.target.value)}
                  placeholder="name@example.com"
                  className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block font-medium mb-1">Password</label>
                <div className="relative">
                  <input
                    type={showLoginPw ? 'text' : 'password'}
                    required
                    value={loginPassword}
                    onChange={(e) => setLoginPassword(e.target.value)}
                    placeholder="Enter your password"
                    className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 pr-9 text-sm"
                  />
                  <button
                    type="button"
                    onClick={() => setShowLoginPw((v) => !v)}
                    className="absolute right-2.5 top-2.5 text-zinc-500"
                    aria-label={showLoginPw ? 'Hide password' : 'Show password'}
                  >
                    {showLoginPw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
              {loginError && (
                <div className="rounded-lg border border-rose-200 dark:border-rose-500/30 bg-rose-50 dark:bg-rose-500/10 p-2.5 text-rose-700 dark:text-rose-300">
                  {loginError}
                </div>
              )}
              <button
                type="submit"
                disabled={loggingIn}
                className="w-full inline-flex items-center justify-center gap-1.5 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-medium text-sm disabled:opacity-50"
              >
                <Lock className="w-4 h-4" /> {loggingIn ? 'Signing in...' : 'Sign In'}
              </button>

              <div className="text-center pt-1">
                <button
                  type="button"
                  onClick={() => {
                    setLoginError(null);
                    setRegError(null);
                    setAuthView('signup');
                  }}
                  className="text-indigo-600 dark:text-indigo-400 hover:underline font-medium"
                >
                  New requester? Create an account (Sign Up)
                </button>
              </div>
            </form>
          ) : (
            <form onSubmit={handleRegister} className="space-y-3 text-xs">
              <div>
                <label className="block font-medium mb-1">Full Name</label>
                <input
                  type="text"
                  required
                  value={regFullName}
                  onChange={(e) => setRegFullName(e.target.value)}
                  placeholder="Enter your full name"
                  className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block font-medium mb-1">Email Address</label>
                <input
                  type="email"
                  required
                  value={regEmail}
                  onChange={(e) => setRegEmail(e.target.value)}
                  placeholder="you@example.com"
                  className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block font-medium mb-1">Password</label>
                <div className="relative">
                  <input
                    type={showRegPw ? 'text' : 'password'}
                    required
                    value={regPassword}
                    onChange={(e) => setRegPassword(e.target.value)}
                    placeholder="Min 8 chars, upper, lower, number, symbol"
                    className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 pr-9 text-sm"
                  />
                  <button
                    type="button"
                    onClick={() => setShowRegPw((v) => !v)}
                    className="absolute right-2.5 top-2.5 text-zinc-500"
                    aria-label={showRegPw ? 'Hide password' : 'Show password'}
                  >
                    {showRegPw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
              <div>
                <label className="block font-medium mb-1">Confirm Password</label>
                <input
                  type={showRegPw ? 'text' : 'password'}
                  required
                  value={regConfirmPassword}
                  onChange={(e) => setRegConfirmPassword(e.target.value)}
                  placeholder="Re-enter password"
                  className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 px-3 py-2 text-sm"
                />
              </div>
              <div className="text-[11px] text-zinc-500">
                Role assigned: <strong>Requester</strong>. Developer, Manager, and Admin accounts are managed exclusively by Administrators.
              </div>
              {regError && (
                <div className="rounded-lg border border-rose-200 dark:border-rose-500/30 bg-rose-50 dark:bg-rose-500/10 p-2.5 text-rose-700 dark:text-rose-300">
                  {regError}
                </div>
              )}
              <button
                type="submit"
                disabled={registering}
                className="w-full inline-flex items-center justify-center gap-1.5 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-medium text-sm disabled:opacity-50"
              >
                <UserPlus className="w-4 h-4" /> {registering ? 'Creating Account...' : 'Sign Up'}
              </button>
              <div className="text-center pt-1">
                <button
                  type="button"
                  onClick={() => {
                    setRegError(null);
                    setAuthView('login');
                  }}
                  className="text-indigo-600 dark:text-indigo-400 hover:underline font-medium"
                >
                  Already have an account? Back to Sign In
                </button>
              </div>
            </form>
          )}

          <div className="pt-3 border-t border-zinc-200 dark:border-zinc-800 text-[11px] text-zinc-500 space-y-1">
            <div>Development / demo accounts (see README.md for passwords):</div>
            <div className="font-mono leading-relaxed">
              requester01@gmail.com • requester02@gmail.com
              <br />
              developer01@gmail.com • manager01@gmail.com • admin01@gmail.com
            </div>
          </div>
        </div>
      </div>
    );
  }

  const userRole: UserRole = currentUser.role;

  const overviewLabel =
    userRole === 'requester'
      ? 'Requester Dashboard'
      : userRole === 'developer'
        ? 'Developer Dashboard'
        : userRole === 'manager'
          ? 'Manager Dashboard'
          : 'Platform Overview';

  const allNavItems: Array<{ key: PageKey; label: string; icon: React.ReactNode }> = [
    ...(userRole === 'admin'
      ? [{ key: 'admin' as PageKey, label: 'Admin Dashboard', icon: <Users className="w-4 h-4" /> }]
      : []),
    { key: 'overview', label: overviewLabel, icon: <LayoutDashboard className="w-4 h-4" /> },
    { key: 'new-request', label: 'New Request', icon: <MessageSquarePlus className="w-4 h-4" /> },
    { key: 'issue-workspace', label: 'Issue Workspace', icon: <Wrench className="w-4 h-4" /> },
    { key: 'prd-workspace', label: 'PRD Workspace', icon: <FileText className="w-4 h-4" /> },
    { key: 'tickets', label: 'Ticket Management', icon: <Ticket className="w-4 h-4" /> },
    { key: 'knowledge', label: 'Knowledge Base', icon: <BookOpen className="w-4 h-4" /> },
    ...(userRole !== 'requester'
      ? [{ key: 'audit' as PageKey, label: 'Audit Logs', icon: <History className="w-4 h-4" /> }]
      : []),
  ];

  const navItems = allNavItems.filter((item) => isPageAllowedForRole(item.key, userRole));

  const openRequestOnPage = (id: string, target: PageKey) => {
    setSelectedRequestId(id);
    setPage(target);
    setMobileNavOpen(false);
  };

  return (
    <div className="min-h-screen bg-zinc-50 dark:bg-zinc-950 text-zinc-900 dark:text-zinc-100 flex">
      {mobileNavOpen && (
        <div className="fixed inset-0 z-40 bg-black/50 lg:hidden" onClick={() => setMobileNavOpen(false)} />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-50 w-64 border-r border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 flex flex-col justify-between transition-transform lg:static lg:translate-x-0 ${
          mobileNavOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div>
          <div className="px-5 py-4 border-b border-zinc-200 dark:border-zinc-800 flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-lg bg-indigo-600 flex items-center justify-center shadow-sm">
                <Bot className="w-4 h-4 text-white" />
              </div>
              <div>
                <div className="text-sm font-bold tracking-tight">ResolveAI</div>
                <div className="text-[11px] text-zinc-500 dark:text-zinc-400">Product & Eng Agent</div>
              </div>
            </div>
            <button type="button" onClick={() => setMobileNavOpen(false)} className="lg:hidden text-zinc-500">
              <X className="w-4 h-4" />
            </button>
          </div>

          <nav className="p-3 space-y-1">
            {navItems.map((item) => {
              const active = page === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => {
                    setPage(item.key);
                    setMobileNavOpen(false);
                  }}
                  className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition ${
                    active
                      ? 'bg-indigo-50 text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-300'
                      : 'text-zinc-600 dark:text-zinc-400 hover:bg-zinc-100 dark:hover:bg-zinc-800/60 hover:text-zinc-900 dark:hover:text-zinc-100'
                  }`}
                >
                  {item.icon}
                  {item.label}
                </button>
              );
            })}
          </nav>
        </div>

        <div className="p-4 border-t border-zinc-200 dark:border-zinc-800 space-y-2 text-[11px] text-zinc-500 dark:text-zinc-400">
          <div className="flex items-center justify-between">
            <span>Gemini API</span>
            <span className={health?.gemini_configured ? 'text-emerald-600 dark:text-emerald-400 font-medium' : 'text-amber-600 dark:text-amber-400 font-medium'}>
              {health?.gemini_configured ? 'Configured' : 'Unconfigured'}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span>Authenticated Role</span>
            <span className="font-mono font-semibold text-zinc-800 dark:text-zinc-200">{userRole}</span>
          </div>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-30 border-b border-zinc-200 dark:border-zinc-800 bg-white/85 dark:bg-zinc-900/85 backdrop-blur px-4 sm:px-6 py-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open navigation"
              className="lg:hidden p-1.5 rounded-lg border border-zinc-200 dark:border-zinc-700"
            >
              <Menu className="w-4 h-4" />
            </button>
            <span className="text-xs font-medium text-zinc-500 dark:text-zinc-400 hidden sm:inline">
              Enterprise Autonomous AI Product & Engineering Workbench
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            <div className="flex items-center gap-1.5 text-xs px-2.5 py-1.5 rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950">
              <Shield className="w-3.5 h-3.5 text-indigo-500" />
              <span className="font-medium">{currentUser.full_name || currentUser.display_name}</span>
              <span className="hidden md:inline text-zinc-400">({currentUser.email})</span>
              <span className="font-mono text-[11px] text-indigo-600 dark:text-indigo-400">[{currentUser.role}]</span>
            </div>

            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-zinc-200 dark:border-zinc-700 hover:bg-zinc-100 dark:hover:bg-zinc-800 text-xs"
            >
              <LogOut className="w-3.5 h-3.5" /> Sign Out
            </button>

            <button
              type="button"
              aria-label="Toggle theme"
              onClick={() => setDarkMode((d) => !d)}
              className="p-2 rounded-lg border border-zinc-200 dark:border-zinc-700 bg-zinc-50 dark:bg-zinc-950 hover:bg-zinc-100 dark:hover:bg-zinc-800 text-zinc-700 dark:text-zinc-200"
            >
              {darkMode ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 max-w-7xl w-full mx-auto">
          {page === 'admin' && userRole === 'admin' && (
            <AdminDashboardPage currentUser={currentUser} onUsersMutated={refreshAll} />
          )}

          {page === 'overview' && (
            <OverviewPage
              overview={overview}
              health={health}
              loading={loadingGlobal}
              error={globalError}
              userRole={userRole}
              onNavigate={setPage}
              onOpenRequest={(id, target) => openRequestOnPage(id, target || 'issue-workspace')}
              onSeedDemo={async () => {
                await api.seedDemoWorkspace();
                await refreshAll();
              }}
            />
          )}

          {page === 'new-request' && (
            <NewRequestPage
              requests={requests}
              selectedId={selectedRequestId}
              bundle={bundle}
              health={health}
              loadingBundle={loadingBundle}
              onSelectRequest={(id) => setSelectedRequestId(id)}
              onCreateRequest={async (payload) => {
                const created = await api.createRequest(payload);
                setSelectedRequestId(created.request.id);
                setBundle(created);
                await refreshAll();
              }}
              onSendMessage={async (requestId, payload) => {
                const updated = await api.addMessage(requestId, payload);
                setBundle(updated);
                await refreshAll();
              }}
            />
          )}

          {page === 'issue-workspace' && (
            <IssueWorkspacePage
              requests={requests}
              selectedId={selectedRequestId}
              bundle={bundle}
              loading={loadingBundle}
              userRole={userRole}
              onSelectRequest={(id) => setSelectedRequestId(id)}
              onRunWorkflow={async (id) => {
                setBundle(await api.runInvestigation(id));
                await refreshAll();
              }}
              onProposeFix={async (id, targetFile, testTarget) => {
                setBundle(await api.proposeFix(id, { target_file: targetFile, test_target: testTarget }));
                await refreshAll();
              }}
              onReproduce={async (id, modulePath, callableName) =>
                api.reproduceIssue(id, { module_path: modulePath, callable_name: callableName })
              }
              onReopen={async (id, reason) => {
                setBundle(await api.reopenRequest(id, { reason, run_agent: false }));
                await refreshAll();
              }}
              onDecideApproval={async (aprId, decision, notes) => {
                await api.decideApproval(aprId, { decision, decision_notes: notes });
                await refreshAll();
              }}
            />
          )}

          {page === 'prd-workspace' && (
            <PrdWorkspacePage
              requests={requests}
              selectedId={selectedRequestId}
              bundle={bundle}
              loading={loadingBundle}
              userRole={userRole}
              onSelectRequest={(id) => setSelectedRequestId(id)}
              onGeneratePrd={async (id) => {
                setBundle(await api.generatePrd(id));
                await refreshAll();
              }}
              onUpdatePrd={async (prdId, payload) => {
                setBundle(await api.updatePrd(prdId, payload));
                await refreshAll();
              }}
              onResolveConflict={async (conflictId, payload) => {
                await api.resolveConflict(conflictId, payload);
                await refreshAll();
              }}
              onDecideApproval={async (aprId, decision, notes) => {
                await api.decideApproval(aprId, { decision, decision_notes: notes });
                await refreshAll();
              }}
            />
          )}

          {page === 'tickets' && (
            <TicketManagementPage
              tickets={tickets}
              users={users}
              loading={loadingGlobal}
              userRole={userRole}
              onOpenRequest={(id) => openRequestOnPage(id, 'issue-workspace')}
              onUpdateTicket={async (ticketId, payload) => {
                await api.updateTicket(ticketId, payload);
                await refreshAll();
              }}
              onEscalateTicket={async (ticketId, reason) => {
                await api.escalateTicket(ticketId, reason);
                await refreshAll();
              }}
            />
          )}

          {page === 'knowledge' && (
            <KnowledgeBasePage
              records={knowledge}
              loading={loadingGlobal}
              error={globalError}
              userRole={userRole}
              onSearch={async (q, inc) => setKnowledge(await api.searchKnowledge(q, inc))}
              onAdd={async (payload) => {
                await api.addKnowledge(payload);
                await refreshAll();
              }}
              onVerify={async (kbId) => {
                await api.verifyKnowledge(kbId);
                await refreshAll();
              }}
            />
          )}

          {page === 'audit' && (
            <AuditLogsPage
              logs={auditLogs}
              loading={loadingGlobal}
              error={auditError}
              userRole={userRole}
              onFilter={async (params) => setAuditLogs(await api.getAuditLogs(params))}
              onOpenRequest={(id) => openRequestOnPage(id, 'issue-workspace')}
            />
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
