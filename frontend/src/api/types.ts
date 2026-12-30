export interface ApiErrorBody {
  code: string;
  message: string;
  request_id?: string;
  details?: Record<string, unknown>;
}

export interface Me {
  id: string;
  email: string;
  display_name: string;
  org_id: string;
  permissions: string[];
  is_super_admin: boolean;
}

export interface StatsOverview {
  kpis: {
    requests: number;
    tokens: number;
    cost_cny: number;
    avg_latency_ms: number;
    agent_tasks: number;
    agent_success_rate: number;
  };
  model_share: Array<{ model_name: string; requests: number; tokens: number; share: number }>;
  app_stats: Array<{ app_id: string; requests: number; tokens: number; avg_latency_ms: number }>;
}

export interface ProviderKey {
  id: string;
  masked_key: string;
  weight: number;
  status: string;
  fail_count: number;
  last_used_at: string | null;
}

export interface ModelCatalogItem {
  id: string;
  provider_id: string;
  model_name: string;
  display_name: string;
  context_length: number;
  max_output_tokens: number;
  context_source?: string;
  output_source?: string;
  input_price_per_1k: number;
  output_price_per_1k: number;
  is_default: boolean;
  enabled: boolean;
}

export interface Provider {
  id: string;
  name: string;
  base_url: string;
  protocol: string;
  status: string;
  keys: ProviderKey[];
  models: ModelCatalogItem[];
}

export interface ChatMessage {
  role: 'system' | 'user' | 'assistant';
  content: string;
}

export interface ChatCompletion {
  id: string;
  model: string;
  choices: Array<{ message: ChatMessage; finish_reason?: string }>;
  usage?: { prompt_tokens: number; completion_tokens: number; total_tokens: number };
  request_id?: string;
  cost_cny?: number;
  latency_ms?: number;
}

export interface CallLog {
  id: string;
  request_id: string;
  model_name: string;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_cny: number;
  latency_ms: number;
  status: string;
  error_code: string | null;
  created_at: string;
}

export interface Agent {
  id: string;
  type: 'general' | 'custom';
  name: string;
  description: string;
  model_name: string;
  system_prompt: string;
  tool_refs: string[];
  config_json: Record<string, unknown>;
  status: string;
}

export interface AgentResource {
  id: string;
  agent_id?: string;
  resource_type: 'file' | 'db';
  name: string;
  uri: string;
  rows?: number;
  columns?: number;
  fields?: string[];
  format?: string;
  sheet?: string;
  numeric_stats?: Record<string, Record<string, number>>;
  preview?: string;
  size?: number;
  created_at?: string;
}

export interface AgentKnowledge {
  id: string;
  agent_id: string;
  title: string;
  source_type: 'pdf' | 'md' | 'manual';
  source_file: string | null;
  content: string;
  chunk_count: number;
  chars: number;
  created_at: string;
  updated_at: string;
}

export interface ShareResult {
  token: string;
  url: string;
  expires_at: string;
}

export interface SharedReport {
  task_id: string;
  agent_name: string;
  input_text: string;
  markdown: string;
  tokens: number;
  created_at: string;
  expires_at: string;
}

export interface AgentStep {
  id: string;
  step_no: number;
  phase: string;
  title?: string;
  status?: string;
  round?: number;
  tool_name?: string;
  thought: string;
  action: string;
  observation: string;
  tokens: number;
  latency_ms: number;
}

export interface AgentTask {
  id: string;
  agent_id: string;
  agent_name: string;
  session_id: string | null;
  status: string;
  input_text: string;
  output_text: string | null;
  tokens: number;
  latency_ms: number;
  error_message: string | null;
  has_report?: boolean;
  report_url?: string | null;
  created_at: string;
  steps?: AgentStep[];
}

export interface AuditPageResult {
  items: AgentTask[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface AgentSession {
  id: string;
  agent_id: string;
  title: string;
  summary_preview: string;
  compressed_task_count: number;
  title_auto_named: boolean;
  task_count: number;
  last_active_at: string;
}

export interface SessionTask {
  id: string;
  agent_id: string;
  session_id: string | null;
  status: string;
  input_text: string;
  output_text: string | null;
  tokens: number;
  latency_ms: number;
  error_message: string | null;
  retry_of_task_id: string | null;
  report_url?: string | null;
  created_at: string;
  steps: AgentStep[];
}

export interface McpServer {
  id: string;
  name: string;
  transport: string;
  endpoint: string;
  status: string;
  tools_json: Array<Record<string, unknown>>;
}

export interface Skill {
  id: string;
  name: string;
  version: string;
  description: string;
  schema_json: Record<string, unknown>;
  status: string;
}

export interface KnowledgeBase {
  id: string;
  name: string;
  description: string;
  status: string;
}

export interface KnowledgeDocument {
  id: string;
  kb_id: string;
  file_name: string;
  file_size: number;
  parse_status: string;
  chunk_count: number;
}

export interface Organization {
  id: string;
  name: string;
  code: string;
  status: string;
  token_quota_daily: number;
}

export interface UserItem {
  id: string;
  email: string;
  display_name: string;
  status: string;
  org_id: string;
  role_code: string;
}

export interface RoleItem {
  id: string;
  code: string;
  name: string;
  permissions: string[];
  builtin: boolean;
}

export interface GrantItem {
  id: string;
  resource_type: string;
  resource_id: string;
  principal_type: 'org' | 'role' | 'user';
  principal_id: string;
  level: 'use' | 'edit' | 'admin';
  org_id: string;
}

export interface ApiKeyItem {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  quota_daily: number;
  status: string;
  expires_at: string | null;
  raw_key?: string | null;
}
