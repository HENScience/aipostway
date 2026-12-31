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

export interface TableFieldMeta {
  name: string;
  data_type: string;
  nullable: boolean;
  primary_key: boolean;
  source_comment: string;
  label_zh: string;
  description: string;
  status: 'source' | 'custom' | 'missing';
}

export interface AgentResource {
  id: string;
  agent_id?: string;
  data_source_id?: string | null;
  source_name?: string;
  resource_type: 'file' | 'db';
  name: string;
  display_name?: string;
  uri: string;
  rows?: number | null;
  columns?: number;
  fields?: string[];
  field_meta?: TableFieldMeta[];
  format?: string;
  sheet?: string;
  schema_name?: string;
  table_name?: string;
  source_comment?: string;
  description?: string;
  numeric_stats?: Record<string, Record<string, number>>;
  preview?: string;
  sample?: string;
  enabled?: boolean;
  size?: number;
  created_at?: string;
  updated_at?: string;
}

export interface QueryCondition {
  field: string;
  op: 'eq' | 'neq' | 'gt' | 'gte' | 'lt' | 'lte' | 'like';
  value: string;
}

export interface ResourcePreview {
  columns: string[];
  field_labels: Record<string, string>;
  rows: Array<Record<string, unknown>>;
  total: number;
  raw_total: number;
  page: number;
  page_size: number;
  total_pages: number;
  max_rows: number;
  truncated: boolean;
}

export type DbType = 'clickhouse' | 'postgresql' | 'mysql' | 'oracle' | 'hana' | 'hive' | 'sqlserver' | 'sqlite' | 'file';

export interface AgentDataSource {
  id: string;
  agent_id: string;
  name: string;
  db_type: DbType;
  kind?: 'file' | 'db';
  host: string | null;
  port: number | null;
  database: string | null;
  username: string | null;
  masked_password: string;
  file_path: string | null;
  description?: string;
  meta_json?: Record<string, unknown>;
  status: string;
  last_error: string | null;
  last_checked_at: string | null;
  table_count: number;
  imported_table_count?: number | null;
  access_mode?: 'direct' | 'import';
  loaded_table_count?: number;
  virtual?: boolean;
  created_at: string;
  updated_at: string;
}

export interface SourceTable {
  schema: string;
  name: string;
  full_name: string;
  comment: string;
  columns: number;
  estimated_rows: number | null;
  loaded?: boolean;
  model_id?: string | null;
  hive_table?: string;
  imported?: boolean;
  ch_table?: string | null;
  imported_rows?: number;
  imported_partitions?: number;
  imported_at?: string | null;
}

export interface DataSourceForm {
  name: string;
  db_type: DbType;
  host: string;
  port: string;
  database: string;
  username: string;
  password: string;
  auth?: string;
  file_path: string;
  description?: string;
}

export interface HivePartitionInfo {
  partition_columns: string[];
  partitions: Array<{ spec: string; value: string; values: Record<string, string> }>;
  total: number;
}

export interface HiveImportJobTable {
  schema: string;
  name: string;
  partition_column: string;
  partition_from: string;
  partition_to: string;
  partition_values: string[];
}

export interface HiveImportJob {
  id: string;
  agent_id: string;
  source_id: string;
  source_name: string;
  job_type: string;
  status: 'queued' | 'running' | 'succeeded' | 'failed';
  progress: number;
  total_rows: number;
  imported_rows: number;
  config: {
    tables: HiveImportJobTable[];
    retention_count: number;
    retention_from: string;
    retention_to: string;
  };
  summary: {
    tables?: Array<{
      schema: string; name: string; ch_database: string; ch_table: string;
      rows: number; ch_rows: number; partitions: number; partition_column: string;
      imported_partitions: string[] | null; dropped_partitions: string[];
      full_refresh: boolean; duration_ms: number;
    }>;
    retention?: { count: number; from: string; to: string };
    duration_ms?: number;
  };
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface AgentKnowledge {
  id: string;
  agent_id: string;
  title: string;
  source_type: 'pdf' | 'docx' | 'md' | 'manual';
  knowledge_type: 'template' | 'business';
  source_file: string | null;
  file_name?: string;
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
  mcp_server_ids?: string[];
  mcp_servers?: string[];
  attachments?: ChatAttachment[];
  skill_ids?: string[];
  skills?: Array<{ id: string; name: string; version?: string }>;
  report_url?: string | null;
  created_at: string;
  steps: AgentStep[];
}

export interface ChatAttachment {
  id: string;
  name: string;
  size: number;
  ext?: string;
  kind: string;
  summary: string;
  rows?: number | null;
  columns?: number | null;
}

export interface SkillOption {
  id: string;
  name: string;
  version: string;
  description: string;
}

export interface McpOption {
  id: string;
  name: string;
  transport: string;
  status: string;
  tool_count: number;
  tools: string[];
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
