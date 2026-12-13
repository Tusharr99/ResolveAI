export type UserRole = 'requester' | 'developer' | 'manager' | 'admin';

export interface UserAccount {
  id: string;
  full_name: string;
  email: string;
  display_name: string;
  username: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  updated_at?: string;
  last_login_at?: string | null;
}

export interface AdminUserSummary {
  total_users: number;
  total_requesters: number;
  total_developers: number;
  total_managers: number;
  total_admins: number;
  active_users: number;
  inactive_users: number;
}

export interface AdminUsersResponse {
  items: UserAccount[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  summary: AdminUserSummary;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserAccount;
}

export interface RequestSummary {
  id: string;
  title: string;
  description: string;
  requester_user_id: string;
  requester_name: string;
  status: string;
  priority: string;
  current_classification: string | null;
  sufficient_context: boolean;
  reopened_count: number;
  open_conflicts: number;
  pending_approvals: number;
  created_at: string;
  updated_at: string;
}

export interface RequestMessage {
  id: number;
  conversation_id: string;
  request_id: string;
  sender_user_id: string | null;
  sender_role: string;
  sender_name: string;
  message_type: string;
  content: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface ClassificationRecord {
  id: string;
  request_id: string;
  category: string;
  confidence: number;
  rationale: string;
  supporting_evidence: string[];
  duplicate_of_request_id: string | null;
  is_reclassification: boolean;
  is_current: boolean;
  created_by: string;
  created_at: string;
}

export interface InvestigationRecord {
  id: string;
  request_id: string;
  issue_nature: string;
  reproduction_status: string;
  reproduction_summary: string;
  evidence_summary: string;
  root_cause: string;
  revisited_hypothesis: string | null;
  is_intended_configuration: boolean;
  target_file: string | null;
  tool_trace: Array<Record<string, unknown>>;
  created_at: string;
}

export interface PRDItem {
  id: string;
  request_id: string;
  version: number;
  title: string;
  status: string;
  problem: string;
  users: string[];
  objectives: string[];
  requirements: string[];
  alternatives: string[];
  edge_cases: string[];
  dependencies: string[];
  acceptance_criteria: string[];
  success_metrics: string[];
  unresolved_assumptions: string[];
  content_markdown: string;
  supersedes_prd_id: string | null;
  approved_by_user_id: string | null;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConflictItem {
  id: string;
  request_id: string;
  title: string;
  description: string;
  party_a_name: string;
  party_a_position: string;
  party_b_name: string;
  party_b_position: string;
  impact_dimensions: string[];
  ai_tradeoff_analysis: string;
  recommended_resolution: string | null;
  affects_approved_decision: boolean;
  prior_approved_prd_id: string | null;
  status: string;
  resolution_notes: string | null;
  resolved_by_user_id: string | null;
  created_at: string;
  resolved_at: string | null;
}

export interface PatchProposal {
  id: string;
  request_id: string;
  attempt_number: number;
  target_file: string;
  summary: string;
  unified_diff: string;
  status: string;
  created_at: string;
}

export interface TestRun {
  id: string;
  request_id: string;
  patch_id: string | null;
  command: string;
  passed: boolean;
  total_tests: number;
  passed_tests: number;
  failed_tests: number;
  exit_code: number;
  stdout: string;
  stderr: string;
  duration_ms: number;
  created_at: string;
}

export interface ApprovalItem {
  id: string;
  request_id: string;
  ticket_id: string | null;
  action_type: string;
  target_id: string;
  summary: string;
  required_role: string;
  risk_level: string;
  status: string;
  reviewer_user_id: string | null;
  decision_notes: string | null;
  created_at: string;
  decided_at: string | null;
}

export interface TicketItem {
  id: string;
  request_id: string;
  title: string;
  ticket_type: string;
  status: string;
  priority: string;
  assignee_user_id: string | null;
  linked_prd_id: string | null;
  linked_patch_id: string | null;
  escalation_notes: string | null;
  follow_up_notes: Array<{ by: string; role: string; note: string; at: string }>;
  created_at: string;
  updated_at: string;
}

export interface AuditLogItem {
  id: number;
  request_id: string | null;
  actor_user_id: string | null;
  actor_role: string;
  actor_name: string;
  event_type: string;
  action: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface RequestBundleResponse {
  request: RequestSummary & {
    duplicate_of_request_id: string | null;
    requirements: {
      captured?: Record<string, string>;
      missing_information?: string[];
      clarifying_questions?: string[];
    };
    escalation_reason: string | null;
  };
  conversation: { id: string; request_id: string; title: string; status: string } | null;
  messages: RequestMessage[];
  classifications: ClassificationRecord[];
  investigations: InvestigationRecord[];
  prds: PRDItem[];
  conflicts: ConflictItem[];
  patches: PatchProposal[];
  test_runs: TestRun[];
  approvals: ApprovalItem[];
  tickets: TicketItem[];
  audit_logs: AuditLogItem[];
}

export interface KnowledgeRecordItem {
  id: string;
  record_type: string;
  title: string;
  issue_description: string;
  resolution: string;
  business_rule: string;
  source_reference: string;
  tags: string[];
  last_verified_at: string;
  freshness_ttl_days: number;
  age_days: number;
  is_fresh: boolean;
  freshness_status: string;
  relevance_score?: number;
}

export interface HealthState {
  status: string;
  gemini_configured: boolean;
  gemini_model: string;
  db_path: string;
  request_count: number;
}

export interface OverviewResponse {
  counts: {
    total_requests: number;
    open_bugs: number;
    pending_approvals: number;
    total_prds: number;
    open_conflicts: number;
    escalated_tickets: number;
  };
  recent_requests: Array<{
    id: string;
    title: string;
    status: string;
    priority: string;
    current_classification: string | null;
    updated_at: string;
  }>;
  recent_activity: AuditLogItem[];
}

export interface SampleAppOverview {
  files: string[];
  live_dashboard_metrics: {
    active_loans: number;
    total_collected: number;
    payment_count: number;
    by_region: Record<string, number>;
  };
  payment_status_breakdown: Array<{ status: string; count: number; total: number }>;
  dialer_policy: Record<string, unknown>;
  recent_logs: Array<Record<string, unknown>>;
}
