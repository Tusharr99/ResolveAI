import type {
  AdminUsersResponse,
  ApprovalItem,
  AuditLogItem,
  HealthState,
  KnowledgeRecordItem,
  LoginResponse,
  OverviewResponse,
  RequestBundleResponse,
  RequestSummary,
  SampleAppOverview,
  TicketItem,
  UserAccount,
} from '../types';

const BASE = '/api/v1';
const TOKEN_STORAGE_KEY = 'resolveai_access_token';

export function getStoredToken(): string | null {
  return sessionStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...((options?.headers as Record<string, string>) || {}),
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const res = await fetch(`${BASE}${path}`, {
    ...options,
    headers,
  });
  if (!res.ok) {
    if (res.status === 401) {
      setStoredToken(null);
    }
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = await res.json();
      const fieldErrors = errBody?.error?.details?.errors;
      if (Array.isArray(fieldErrors) && fieldErrors.length > 0) {
        detail = fieldErrors
          .map((item: { msg?: string }) => String(item?.msg || '').replace(/^Value error,\s*/i, ''))
          .filter(Boolean)
          .join(' ');
      } else if (errBody?.error?.message) {
        detail = errBody.error.message;
      } else if (typeof errBody?.detail === 'string') {
        detail = errBody.detail;
      } else if (Array.isArray(errBody?.detail)) {
        detail = errBody.detail.map((d: { msg?: string }) => d?.msg || JSON.stringify(d)).join('; ');
      } else {
        detail = JSON.stringify(errBody);
      }
    } catch {
      detail = await res.text();
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () => request<HealthState>('/health'),
  login: async (email: string, password: string): Promise<LoginResponse> => {
    const res = await request<LoginResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
    setStoredToken(res.access_token);
    return res;
  },
  register: (payload: { full_name: string; email: string; password: string; confirm_password: string }) =>
    request<{ message: string; user: UserAccount }>('/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  me: () => request<UserAccount>('/auth/me'),
  getOverview: () => request<OverviewResponse>('/overview'),
  seedDemoWorkspace: () => request<{ created_requests: number }>('/demo/seed', { method: 'POST' }),
  listUsers: () => request<UserAccount[]>('/users'),

  // Admin User Management APIs
  adminListUsers: (params?: { q?: string; role?: string; status?: string; page?: number; page_size?: number }) => {
    const sp = new URLSearchParams();
    if (params?.q) sp.set('q', params.q);
    if (params?.role) sp.set('role', params.role);
    if (params?.status) sp.set('status', params.status);
    if (params?.page) sp.set('page', String(params.page));
    if (params?.page_size) sp.set('page_size', String(params.page_size));
    const qs = sp.toString();
    return request<AdminUsersResponse>(qs ? `/admin/users?${qs}` : '/admin/users');
  },
  adminCreateUser: (payload: { full_name: string; email: string; role: 'requester' | 'developer' | 'manager'; temporary_password: string }) =>
    request<{ user: UserAccount }>('/admin/users', { method: 'POST', body: JSON.stringify(payload) }),
  adminUpdateUser: (userId: string, payload: { full_name?: string; email?: string }) =>
    request<{ user: UserAccount }>(`/admin/users/${userId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  adminChangeRole: (userId: string, role: string, confirmAdminElevation = false) =>
    request<{ user: UserAccount }>(`/admin/users/${userId}/role`, {
      method: 'PATCH',
      body: JSON.stringify({ role, confirm_admin_elevation: confirmAdminElevation }),
    }),
  adminChangeStatus: (userId: string, is_active: boolean) =>
    request<{ user: UserAccount }>(`/admin/users/${userId}/status`, { method: 'PATCH', body: JSON.stringify({ is_active }) }),
  adminResetPassword: (userId: string, new_password: string) =>
    request<{ message: string; user: UserAccount }>(`/admin/users/${userId}/reset-password`, {
      method: 'POST',
      body: JSON.stringify({ new_password }),
    }),
  adminDeleteUser: (userId: string) =>
    request<{ message: string; deleted_user_id: string }>(`/admin/users/${userId}`, { method: 'DELETE' }),

  listRequests: () => request<RequestSummary[]>('/requests'),
  createRequest: (payload: { title: string; description: string; priority: string; auto_run?: boolean }) =>
    request<RequestBundleResponse>('/requests', { method: 'POST', body: JSON.stringify(payload) }),
  getRequest: (id: string) => request<RequestBundleResponse>(`/requests/${id}`),

  addMessage: (id: string, payload: { content: string; message_type?: string; run_agent?: boolean }) =>
    request<RequestBundleResponse>(`/requests/${id}/messages`, { method: 'POST', body: JSON.stringify(payload) }),
  addFollowUp: (id: string, payload: { content: string; run_agent?: boolean }) =>
    request<RequestBundleResponse>(`/requests/${id}/follow-up`, { method: 'POST', body: JSON.stringify(payload) }),
  reopenRequest: (id: string, payload: { reason: string; run_agent?: boolean }) =>
    request<RequestBundleResponse>(`/requests/${id}/reopen`, { method: 'POST', body: JSON.stringify(payload) }),
  runInvestigation: (id: string) =>
    request<RequestBundleResponse>(`/requests/${id}/investigate`, { method: 'POST' }),
  generatePrd: (id: string) =>
    request<RequestBundleResponse>(`/requests/${id}/prd`, { method: 'POST' }),
  proposeFix: (id: string, payload: { target_file: string; test_target: string }) =>
    request<RequestBundleResponse>(`/requests/${id}/propose-fix`, { method: 'POST', body: JSON.stringify(payload) }),
  reproduceIssue: (id: string, payload: { module_path: string; callable_name: string; kwargs?: Record<string, unknown> }) =>
    request<Record<string, unknown>>(`/requests/${id}/reproduce`, { method: 'POST', body: JSON.stringify(payload) }),
  updatePrd: (prdId: string, payload: Record<string, unknown>) =>
    request<RequestBundleResponse>(`/prds/${prdId}`, { method: 'PATCH', body: JSON.stringify(payload) }),

  resolveConflict: (
    conflictId: string,
    payload: { chosen_direction: string; resolution_notes: string; replace_approved_decision?: boolean }
  ) => request<Record<string, unknown>>(`/conflicts/${conflictId}/resolve`, { method: 'POST', body: JSON.stringify(payload) }),

  decideApproval: (
    approvalId: string,
    payload: { decision: 'approved' | 'rejected'; decision_notes: string }
  ) => request<ApprovalItem>(`/approvals/${approvalId}/decide`, { method: 'POST', body: JSON.stringify(payload) }),

  listTickets: () => request<TicketItem[]>('/tickets'),
  updateTicket: (
    ticketId: string,
    payload: { status?: string; priority?: string; assignee_user_id?: string; follow_up_note?: string }
  ) => request<TicketItem>(`/tickets/${ticketId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  escalateTicket: (ticketId: string, reason: string) =>
    request<Record<string, unknown>>(`/tickets/${ticketId}/escalate`, { method: 'POST', body: JSON.stringify({ reason }) }),

  searchKnowledge: (q = '', includeStale = true) =>
    request<KnowledgeRecordItem[]>(`/knowledge?q=${encodeURIComponent(q)}&include_stale=${includeStale}`),
  addKnowledge: (payload: {
    record_type: string;
    title: string;
    issue_description: string;
    resolution: string;
    business_rule: string;
    source_reference: string;
    tags: string[];
  }) => request<KnowledgeRecordItem>('/knowledge', { method: 'POST', body: JSON.stringify(payload) }),
  verifyKnowledge: (kbId: string) => request<KnowledgeRecordItem>(`/knowledge/${kbId}/verify`, { method: 'POST' }),

  getAuditLogs: (params?: { request_id?: string; event_type?: string; action?: string }) => {
    const sp = new URLSearchParams();
    if (params?.request_id) sp.set('request_id', params.request_id);
    if (params?.event_type) sp.set('event_type', params.event_type);
    if (params?.action) sp.set('action', params.action);
    const qs = sp.toString();
    return request<AuditLogItem[]>(qs ? `/audit?${qs}` : '/audit');
  },

  getSampleAppOverview: () => request<SampleAppOverview>('/sample-app/overview'),
  resetSampleApp: () => request<{ status: string; overview: SampleAppOverview }>('/sample-app/reset', { method: 'POST' }),
};
