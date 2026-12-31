import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle, ArrowLeft, BookOpen, Check, ChevronLeft, ChevronRight, Database,
  Download, Eye, FileSpreadsheet, FileText, Filter, History, Link2, Loader2, Pencil, Play, PlugZap, Plus, RefreshCw, Save,
  Search, Settings2, Share2, ShieldCheck, Sparkles, Table2, Trash2, Upload, X,
} from 'lucide-react';
import { apiText, del, get, patch, post, withInline } from '../api/client';
import type {
  Agent, AgentDataSource, AgentKnowledge, AgentResource, AgentTask, AuditPageResult,
  DataSourceForm, HiveImportJob, HivePartitionInfo, Provider, QueryCondition, ResourcePreview,
  ShareResult, SourceTable,
} from '../api/types';
import { ReportMarkdown } from '../components/ReportMarkdown';
import { Badge, Card, Modal, StateView, formatNumber, formatTime, useToast } from '../components/ui';
import { StageTrace } from '../components/StageTrace';

type Section = 'basic' | 'data' | 'knowledge' | 'audit';
type AuditFilters = {
  keyword: string;
  status: string;
  session_id: string;
  created_from: string;
  created_to: string;
};

const EMPTY_FILTERS: AuditFilters = {
  keyword: '', status: '', session_id: '', created_from: '', created_to: '',
};

const SECTIONS: Array<{ key: Section; label: string; icon: typeof Settings2; desc: string }> = [
  { key: 'basic', label: '基础配置', icon: Settings2, desc: '名称、描述、系统提示词与绑定模型' },
  { key: 'data', label: '数据接入', icon: Database, desc: '接入文件或外部数据源，加载表模型并维护字段中文词典' },
  { key: 'knowledge', label: '知识库', icon: BookOpen, desc: '上传报告模板、导入或维护业务知识，自动建立语义相似索引' },
  { key: 'audit', label: '审计', icon: ShieldCheck, desc: '历史任务筛选、推理过程与报告分享' },
];

export function AgentSettingsPage() {
  const { agentId = '' } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const [section, setSection] = useState<Section>('basic');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [deletingTask, setDeletingTask] = useState<AgentTask | null>(null);
  const [reportTask, setReportTask] = useState<AgentTask | null>(null);
  const [reportMd, setReportMd] = useState('');
  const [reportLoading, setReportLoading] = useState(false);
  const [shareUrl, setShareUrl] = useState('');
  const [shareExp, setShareExp] = useState('');
  const [sourceModal, setSourceModal] = useState<'create' | 'edit' | null>(null);
  const [sourceKind, setSourceKind] = useState<'file' | 'db'>('db');
  const [editingSourceId, setEditingSourceId] = useState<string | null>(null);
  const [sourceForm, setSourceForm] = useState<DataSourceForm>({
    name: '', db_type: 'postgresql', host: '', port: '5432', database: '', username: '', password: '',
    auth: 'NONE', file_path: '',
  });
  const [sourceFile, setSourceFile] = useState<File | null>(null);
  const [testResult, setTestResult] = useState<string | null>(null);
  const [testingSource, setTestingSource] = useState(false);
  const [savingSource, setSavingSource] = useState(false);
  const [uploadingData, setUploadingData] = useState(false);
  const [datasetModal, setDatasetModal] = useState(false);
  const [datasetSourceId, setDatasetSourceId] = useState<string | null>(null);
  const [tableKeyword, setTableKeyword] = useState('');
  const [browseKeyword, setBrowseKeyword] = useState('');
  const [browseTables, setBrowseTables] = useState<SourceTable[]>([]);
  const [browseTotal, setBrowseTotal] = useState(0);
  const [browsePage, setBrowsePage] = useState(1);
  const [browsePageSize, setBrowsePageSize] = useState(10);
  const [browsing, setBrowsing] = useState(false);
  const [checkedTables, setCheckedTables] = useState<Set<string>>(new Set());
  const [checkedTableRefs, setCheckedTableRefs] = useState<Record<string, { schema: string; name: string }>>({});
  const [loadingTables, setLoadingTables] = useState(false);
  const [editingModel, setEditingModel] = useState<AgentResource | null>(null);
  const [modelForm, setModelForm] = useState({ display_name: '', description: '' });
  const [fieldModel, setFieldModel] = useState<AgentResource | null>(null);
  const [fieldDrafts, setFieldDrafts] = useState<Record<string, { label_zh: string; description: string }>>({});
  const [onlyMissing, setOnlyMissing] = useState(false);
  const [savingFields, setSavingFields] = useState(false);
  const [previewModel, setPreviewModel] = useState<AgentResource | null>(null);
  const [previewConditions, setPreviewConditions] = useState<QueryCondition[]>([]);
  const [previewDraftConditions, setPreviewDraftConditions] = useState<QueryCondition[]>([]);
  const [previewPage, setPreviewPage] = useState(1);
  const [hiveModal, setHiveModal] = useState<AgentDataSource | null>(null);
  const [hiveSchema, setHiveSchema] = useState('default');
  const [hiveDatabases, setHiveDatabases] = useState<string[]>([]);
  const [hiveKeywordInput, setHiveKeywordInput] = useState('');
  const [hiveKeyword, setHiveKeyword] = useState('');
  const [hiveTables, setHiveTables] = useState<SourceTable[]>([]);
  const [hiveTotal, setHiveTotal] = useState(0);
  const [hivePage, setHivePage] = useState(1);
  const [hivePageSize, setHivePageSize] = useState(10);
  const [hiveLoading, setHiveLoading] = useState(false);
  const [hiveSelected, setHiveSelected] = useState<SourceTable | null>(null);
  const [hivePartInfo, setHivePartInfo] = useState<HivePartitionInfo | null>(null);
  const [hivePartLoading, setHivePartLoading] = useState(false);
  const [hivePartColumn, setHivePartColumn] = useState('');
  const [hivePartFrom, setHivePartFrom] = useState('');
  const [hivePartTo, setHivePartTo] = useState('');
  const [retentionCount, setRetentionCount] = useState('0');
  const [retentionFrom, setRetentionFrom] = useState('');
  const [retentionTo, setRetentionTo] = useState('');
  const [startingImport, setStartingImport] = useState(false);
  const [uploadingKbKind, setUploadingKbKind] = useState<'template' | 'business' | null>(null);
  const [manualTitle, setManualTitle] = useState('');
  const [manualContent, setManualContent] = useState('');
  const [manualOpen, setManualOpen] = useState(false);
  const [editingKb, setEditingKb] = useState<AgentKnowledge | null>(null);
  const [viewingKb, setViewingKb] = useState<AgentKnowledge | null>(null);
  const [kbFilter, setKbFilter] = useState<'all' | 'template' | 'business'>('all');
  const [kbKeyword, setKbKeyword] = useState('');
  const [editTitle, setEditTitle] = useState('');
  const [editContent, setEditContent] = useState('');
  const [filters, setFilters] = useState<AuditFilters>(EMPTY_FILTERS);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [draft, setDraft] = useState({
    name: '', description: '', system_prompt: '', model_name: '', max_steps: 8,
  });
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);

  const agents = useQuery({ queryKey: ['agents'], queryFn: () => get<Agent[]>('/api/v1/agents') });
  const providers = useQuery({ queryKey: ['providers'], queryFn: () => get<Provider[]>('/api/v1/providers') });
  const previewData = useQuery({
    queryKey: ['resource-preview', agentId, previewModel?.id, previewPage, JSON.stringify(previewConditions)],
    enabled: !!previewModel,
    queryFn: () => post<ResourcePreview>(
      `/api/v1/agents/${agentId}/resources/${previewModel!.id}/preview`,
      { conditions: previewConditions, page: previewPage, page_size: 50 },
    ),
  });
  const models = (providers.data || []).flatMap((p) => p.models.filter((m) => m.enabled).map((m) => ({ ...m, provider_name: p.name })));
  const agent = (agents.data || []).find((a) => a.id === agentId);

  useEffect(() => {
    if (agent && !dirty) {
      setDraft({
        name: agent.name,
        description: agent.description || '',
        system_prompt: agent.system_prompt || '',
        model_name: agent.model_name || '',
        max_steps: Number(agent.config_json?.max_steps ?? 8),
      });
    }
  }, [agent, dirty]);

  useEffect(() => {
    setDirty(false);
    setSelectedId(null);
    setReportTask(null);
    setDeletingTask(null);
    setFilters(EMPTY_FILTERS);
    setPage(1);
  }, [agentId]);

  useEffect(() => {
    if (!selectedId && !reportTask && !previewModel) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        setSelectedId(null);
        setReportTask(null);
        setPreviewModel(null);
      }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [selectedId, reportTask, previewModel]);

  async function saveSettings() {
    if (!agent || !draft.name.trim()) {
      toast('请填写 Agent 名称', 'error');
      return;
    }
    if (!Number.isInteger(draft.max_steps) || draft.max_steps < 1 || draft.max_steps > 64) {
      toast('最大执行步骤数须为 1~64 之间的整数', 'error');
      return;
    }
    setSaving(true);
    try {
      await patch(`/api/v1/agents/${agentId}`, {
        name: draft.name.trim(),
        description: draft.description,
        system_prompt: draft.system_prompt,
        model_name: draft.model_name,
        config_json: { max_steps: draft.max_steps },
      });
      await qc.invalidateQueries({ queryKey: ['agents'] });
      setDirty(false);
      toast('Agent 配置已保存', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setSaving(false);
    }
  }

  const resources = useQuery({
    queryKey: ['agent-resources', agentId],
    queryFn: () => get<AgentResource[]>(`/api/v1/agents/${agentId}/resources`),
    enabled: Boolean(agentId),
  });
  const dataSources = useQuery({
    queryKey: ['agent-data-sources', agentId],
    queryFn: () => get<AgentDataSource[]>(`/api/v1/agents/${agentId}/data-sources`),
    enabled: Boolean(agentId),
  });
  const knowledge = useQuery({
    queryKey: ['agent-knowledge', agentId],
    queryFn: () => get<AgentKnowledge[]>(`/api/v1/agents/${agentId}/knowledge`),
    enabled: Boolean(agentId),
  });

  const auditParams = new URLSearchParams({
    agent_id: agentId, page: String(page), page_size: String(pageSize),
  });
  if (filters.keyword.trim()) auditParams.set('keyword', filters.keyword.trim());
  if (filters.status) auditParams.set('status', filters.status);
  if (filters.session_id.trim()) auditParams.set('session_id', filters.session_id.trim());
  if (filters.created_from) auditParams.set('created_from', filters.created_from);
  if (filters.created_to) auditParams.set('created_to', filters.created_to);
  const tasks = useQuery({
    queryKey: ['agent-audit', agentId, filters, page, pageSize],
    queryFn: () => get<AuditPageResult>(`/api/v1/audit/tasks/paged?${auditParams.toString()}`),
    enabled: Boolean(agentId),
  });
  const detail = useQuery({
    queryKey: ['audit-task', selectedId],
    queryFn: () => get<AgentTask>(`/api/v1/audit/tasks/${selectedId}`),
    enabled: Boolean(selectedId),
  });
  const hiveJobsQuery = useQuery({
    queryKey: ['hive-import-jobs', agentId, hiveModal?.id],
    queryFn: () => get<HiveImportJob[]>(
      `/api/v1/agents/${agentId}/data-sources/${hiveModal!.id}/hive/imports?limit=20`,
    ),
    enabled: Boolean(hiveModal && agentId),
    refetchInterval: (query) => {
      const list = query.state.data as HiveImportJob[] | undefined;
      return list?.some((j) => j.status === 'queued' || j.status === 'running') ? 2000 : false;
    },
  });
  const hiveJobs = hiveJobsQuery.data || [];
  const hiveJobFingerprint = hiveJobs.map((j) => `${j.id}:${j.status}`).join(',');
  useEffect(() => {
    if (!hiveModal || !hiveJobs.some((j) => j.status === 'succeeded')) return;
    void qc.invalidateQueries({ queryKey: ['agent-data-sources', agentId] });
    void qc.invalidateQueries({ queryKey: ['agent-resources', agentId] });
    void fetchHiveTables(hiveModal.id, hiveSchema, hiveKeyword, hivePage, hivePageSize);
    // 仅在导入任务状态变化时刷新
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hiveJobFingerprint]);
  useEffect(() => {
    if (!hiveModal) return;
    void fetchHiveTables(hiveModal.id, hiveSchema, hiveKeyword, hivePage, hivePageSize);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hiveModal?.id, hiveSchema, hivePage, hivePageSize]);

  function updateFilters(next: Partial<AuditFilters>) {
    setFilters((prev) => ({ ...prev, ...next }));
    setPage(1);
  }

  function updateDraft<K extends keyof typeof draft>(key: K, value: (typeof draft)[K]) {
    setDraft((prev) => ({ ...prev, [key]: value }));
    setDirty(true);
  }

  const dataRows = resources.data || [];
  const sources = dataSources.data || [];
  const datasetSource = sources.find((s) => s.id === datasetSourceId && !s.virtual) || null;
  const browseTotalPages = Math.max(1, Math.ceil(browseTotal / Math.max(1, browsePageSize)));
  const sourceTypeLabel: Record<string, string> = {
    clickhouse: 'ClickHouse', postgresql: 'PostgreSQL', mysql: 'MySQL', oracle: 'Oracle 直连',
    hana: 'SAP HANA 直连', hive: 'Hive（离线导入）', sqlserver: 'SQL Server', sqlite: 'SQLite', file: '本地文件',
  };
  const isFileLikeSource = (s: AgentDataSource | null) =>
    Boolean(s && (s.db_type === 'file' || (s.db_type === 'clickhouse' && s.meta_json?.storage_backend === 'clickhouse')));
  const hiveTotalPages = Math.max(1, Math.ceil(hiveTotal / Math.max(1, hivePageSize)));
  const hiveHasActiveJob = hiveJobs.some((j) => j.status === 'queued' || j.status === 'running');

  useEffect(() => {
    if (!fieldModel) { setFieldDrafts({}); return; }
    const drafts: Record<string, { label_zh: string; description: string }> = {};
    for (const f of fieldModel.field_meta || []) {
      drafts[f.name] = { label_zh: f.label_zh || '', description: f.description || '' };
    }
    setFieldDrafts(drafts);
    setOnlyMissing(false);
  }, [fieldModel?.id, fieldModel?.updated_at]);

  async function fetchBrowseTables(srcId: string, keyword: string, page: number, pageSize: number) {
    setBrowsing(true);
    try {
      const qs = new URLSearchParams({
        keyword, page: String(page), page_size: String(pageSize),
      });
      const res = await get<{
        source: AgentDataSource; tables: SourceTable[]; total: number; page: number; page_size: number;
      }>(`/api/v1/agents/${agentId}/data-sources/${srcId}/tables?${qs.toString()}`);
      setBrowseTables(res.tables || []);
      setBrowseTotal(res.total ?? (res.tables || []).length);
      setBrowsePage(res.page || page);
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setBrowsing(false);
    }
  }

  function browseSourceTables(srcId: string, keyword = tableKeyword) {
    const kw = keyword.trim();
    setBrowseKeyword(kw);
    void fetchBrowseTables(srcId, kw, 1, browsePageSize);
  }

  useEffect(() => {
    if (!datasetModal || !datasetSource) { setBrowseTables([]); setBrowseTotal(0); return; }
    setTableKeyword('');
    setBrowseKeyword('');
    setBrowsePage(1);
    void fetchBrowseTables(datasetSource.id, '', 1, browsePageSize);
  }, [datasetModal, datasetSource?.id]);

  async function uploadDataFile(file: File, name?: string) {
    setUploadingData(true);
    try {
      const form = new FormData();
      form.append('file', file);
      if (name?.trim()) form.append('name', name.trim());
      const res = await post<AgentDataSource>(`/api/v1/agents/${agentId}/data-sources/upload`, form);
      await qc.invalidateQueries({ queryKey: ['agent-data-sources', agentId] });
      toast(`已导入 ClickHouse「${res.meta_json?.ch_table || res.name}」，可在下方「创建数据集」中选择；同名文件再次上传将覆盖式更新该表`, 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setUploadingData(false);
    }
  }

  async function removeResource(r: AgentResource) {
    if (!window.confirm(`删除数据表「${r.display_name || r.name}」？`)) return;
    try {
      await del(`/api/v1/agents/${agentId}/resources/${r.id}`);
      await qc.invalidateQueries({ queryKey: ['agent-resources', agentId] });
      if (fieldModel?.id === r.id) setFieldModel(null);
      toast('数据表已删除', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  function sourcePayload() {
    return {
      name: sourceForm.name.trim(),
      db_type: sourceForm.db_type,
      host: sourceForm.db_type === 'sqlite' ? null : sourceForm.host.trim() || null,
      port: sourceForm.db_type === 'sqlite' ? null : Number(sourceForm.port) || null,
      database: sourceForm.db_type === 'sqlite' ? null : sourceForm.database.trim() || null,
      username: sourceForm.db_type === 'sqlite' ? null : sourceForm.username.trim() || null,
      password: sourceForm.password || null,
      auth: sourceForm.db_type === 'hive' ? (sourceForm.auth || 'NONE') : null,
      file_path: sourceForm.db_type === 'sqlite' ? sourceForm.file_path.trim() || null : null,
      source_id: editingSourceId || undefined,
    };
  }

  function openSourceModal(mode: 'create' | 'edit', src?: AgentDataSource) {
    setSourceModal(mode);
    setEditingSourceId(src?.id || null);
    setSourceFile(null);
    setTestResult(null);
    const isFile = src ? src.db_type === 'file' : false;
    setSourceKind(isFile ? 'file' : 'db');
    setSourceForm(src ? {
      name: src.name,
      db_type: src.db_type,
      host: src.host || '',
      port: String(src.port || ''),
      database: src.database || '',
      username: src.username || '',
      password: '',
      auth: String(src.meta_json?.auth || 'NONE'),
      file_path: src.file_path || '',
      description: src.description || '',
    } : {
      name: '', db_type: 'postgresql', host: '', port: '5432',
      database: '', username: '', password: '', auth: 'NONE', file_path: '', description: '',
    });
  }

  function switchSourceKind(kind: 'file' | 'db') {
    setSourceKind(kind);
    setTestResult(null);
    if (kind === 'file' && sourceForm.db_type === 'file') {
      setSourceForm({ ...sourceForm, db_type: 'postgresql', port: '5432' });
    }
  }

  function switchDbType(t: DataSourceForm['db_type']) {
    const port = t === 'clickhouse' ? '8123'
      : t === 'mysql' ? '3306'
        : t === 'oracle' ? '1521'
          : t === 'hana' ? '30015'
            : t === 'hive' ? '10000'
              : t === 'sqlserver' ? '1433'
                : t === 'postgresql' ? '5432' : '';
    setSourceForm({
      ...sourceForm,
      db_type: t,
      port,
      auth: t === 'hive' ? (sourceForm.auth || 'NONE') : sourceForm.auth,
    });
    setTestResult(null);
  }

  async function testSourceConfig() {
    setTestingSource(true);
    setTestResult(null);
    try {
      const res = await post<{ ok: boolean; latency_ms: number; table_count: number; message?: string; mode?: string }>(
        `/api/v1/agents/${agentId}/data-sources/test`, sourcePayload(),
      );
      const prefix = res.mode === 'import'
        ? (res.message || '连接成功（仅支持离线迁移导入 ClickHouse）')
        : '连接成功';
      setTestResult(`${prefix} · 耗时 ${res.latency_ms}ms · 发现 ${res.table_count} 张表`);
      await qc.invalidateQueries({ queryKey: ['agent-data-sources', agentId] });
    } catch (e) {
      setTestResult((e as Error).message);
    } finally {
      setTestingSource(false);
    }
  }

  async function saveSourceConfig() {
    setSavingSource(true);
    try {
      if (sourceKind === 'file' && sourceModal === 'create') {
        if (!sourceFile) { toast('请选择要上传的数据文件', 'error'); return; }
        await uploadDataFile(sourceFile, sourceForm.name);
        setSourceModal(null);
        return;
      }
      if (!sourceForm.name.trim()) { toast('请填写数据源名称', 'error'); return; }
      const res = await (sourceModal === 'edit' && editingSourceId
        ? patch<AgentDataSource>(`/api/v1/agents/${agentId}/data-sources/${editingSourceId}`, sourcePayload())
        : post<AgentDataSource>(`/api/v1/agents/${agentId}/data-sources`, sourcePayload()));
      await qc.invalidateQueries({ queryKey: ['agent-data-sources', agentId] });
      setSourceModal(null);
      toast(
        res.db_type === 'hive'
          ? `Hive 数据源已保存（共 ${res.table_count} 张表），请点击该行「导入」将表/分区离线迁移至 ClickHouse`
          : `数据源已保存（发现 ${res.table_count} 张只读数据表），可在下方「创建数据集」中选择`,
        'success',
      );
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setSavingSource(false);
    }
  }

  async function removeSource(src: AgentDataSource) {
    if (src.virtual) {
      const res = dataRows.find((r) => src.id === `legacy:${r.id}`);
      if (res) await removeResource(res);
      return;
    }
    if (!window.confirm(
      `删除数据源「${src.name}」及平台中已加载的 ${src.loaded_table_count ?? 0} 张表模型？仅清理平台配置，不会修改或删除源数据库中的数据。`,
    )) return;
    try {
      await del(`/api/v1/agents/${agentId}/data-sources/${src.id}`);
      await qc.invalidateQueries({ queryKey: ['agent-data-sources', agentId] });
      await qc.invalidateQueries({ queryKey: ['agent-resources', agentId] });
      toast('数据源及平台内已加载的表模型已删除，源库数据未受影响', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  function openHiveModal(src: AgentDataSource) {
    setHiveModal(src);
    setHiveSchema(src.database || 'default');
    setHiveDatabases([src.database || 'default']);
    setHiveKeywordInput('');
    setHiveKeyword('');
    setHiveTables([]);
    setHiveTotal(0);
    setHivePage(1);
    setHivePageSize(10);
    setHiveSelected(null);
    setHivePartInfo(null);
    setHivePartColumn('');
    setHivePartFrom('');
    setHivePartTo('');
    setRetentionCount('0');
    setRetentionFrom('');
    setRetentionTo('');
  }

  async function fetchHiveTables(srcId: string, schema: string, keyword: string, page: number, pageSize: number) {
    setHiveLoading(true);
    try {
      const qs = new URLSearchParams({
        schema, keyword, page: String(page), page_size: String(pageSize),
      });
      const res = await get<{
        tables: SourceTable[]; total: number; page: number; databases?: string[];
      }>(`/api/v1/agents/${agentId}/data-sources/${srcId}/hive/tables?${qs.toString()}`);
      setHiveTables(res.tables || []);
      setHiveTotal(res.total ?? 0);
      setHivePage(res.page || page);
      if (res.databases?.length) setHiveDatabases(res.databases);
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setHiveLoading(false);
    }
  }

  function searchHiveTables() {
    if (!hiveModal) return;
    const kw = hiveKeywordInput.trim();
    setHiveKeyword(kw);
    setHivePage(1);
    void fetchHiveTables(hiveModal.id, hiveSchema, kw, 1, hivePageSize);
  }

  async function selectHiveTable(t: SourceTable) {
    if (!hiveModal) return;
    setHiveSelected(t);
    setHivePartInfo(null);
    setHivePartColumn('');
    setHivePartFrom('');
    setHivePartTo('');
    setHivePartLoading(true);
    try {
      const qs = new URLSearchParams({ schema: hiveSchema, table: t.name });
      const res = await get<HivePartitionInfo>(
        `/api/v1/agents/${agentId}/data-sources/${hiveModal.id}/hive/partitions?${qs.toString()}`,
      );
      setHivePartInfo(res);
      setHivePartColumn(res.partition_columns?.[0] || '');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setHivePartLoading(false);
    }
  }

  async function startHiveImport() {
    if (!hiveModal || !hiveSelected) {
      toast('请先选择需要迁移的 Hive 数据表', 'error');
      return;
    }
    setStartingImport(true);
    try {
      await post<HiveImportJob>(
        `/api/v1/agents/${agentId}/data-sources/${hiveModal.id}/hive/import`,
        {
          tables: [{
            schema: hiveSchema,
            name: hiveSelected.name,
            partition_column: hivePartColumn || undefined,
            partition_from: hivePartFrom.trim() || undefined,
            partition_to: hivePartTo.trim() || undefined,
          }],
          retention_count: Math.max(0, Number(retentionCount) || 0),
          retention_from: retentionFrom.trim() || undefined,
          retention_to: retentionTo.trim() || undefined,
        },
      );
      toast('离线导入任务已提交，后台将分批写入 ClickHouse，可在下方查看进度', 'success');
      setHiveSelected(null);
      setHivePartInfo(null);
      await qc.invalidateQueries({ queryKey: ['hive-import-jobs', agentId, hiveModal.id] });
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setStartingImport(false);
    }
  }

  function openDatasetModal() {
    setDatasetSourceId(sources.find((s) => !s.virtual)?.id || null);
    setCheckedTables(new Set());
    setCheckedTableRefs({});
    setTableKeyword('');
    setBrowseKeyword('');
    setBrowsePage(1);
    setBrowseTotal(0);
    setDatasetModal(true);
  }

  async function loadSelectedTables() {
    if (!datasetSource) return;
    if (!isFileLikeSource(datasetSource) && !Object.keys(checkedTableRefs).length) return;
    setLoadingTables(true);
    try {
      const tables = isFileLikeSource(datasetSource) ? [] : Object.values(checkedTableRefs);
      const loaded = await post<AgentResource[]>(
        `/api/v1/agents/${agentId}/data-sources/${datasetSource.id}/tables/load`, { tables },
      );
      await qc.invalidateQueries({ queryKey: ['agent-resources', agentId] });
      await qc.invalidateQueries({ queryKey: ['agent-data-sources', agentId] });
      setDatasetModal(false);
      toast(`已创建数据集：${loaded.length} 张数据表，可维护数据描述与字段中文`, 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setLoadingTables(false);
    }
  }

  function openModelEdit(m: AgentResource) {
    setEditingModel(m);
    setModelForm({ display_name: m.display_name || m.name, description: m.description || '' });
  }

  function openPreviewModal(m: AgentResource) {
    setPreviewModel(m);
    setPreviewConditions([]);
    setPreviewDraftConditions([]);
    setPreviewPage(1);
  }

  function previewSourceTable(t: SourceTable) {
    const model = dataRows.find((r) => r.id === t.model_id);
    if (model) {
      openPreviewModal(model);
    } else {
      toast('请先勾选并创建数据集，即可在当前页弹窗预览只读数据', 'info');
    }
  }

  async function saveModelSettings() {
    if (!editingModel) return;
    try {
      await patch(`/api/v1/agents/${agentId}/resources/${editingModel.id}`, modelForm);
      setEditingModel(null);
      await qc.invalidateQueries({ queryKey: ['agent-resources', agentId] });
      toast('数据表信息已保存，模型将依据数据描述判断是否采用', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function saveFieldLabels() {
    if (!fieldModel) return;
    setSavingFields(true);
    try {
      const fields = (fieldModel.field_meta || []).map((f) => ({
        name: f.name,
        label_zh: fieldDrafts[f.name]?.label_zh ?? f.label_zh ?? '',
        description: fieldDrafts[f.name]?.description ?? f.description ?? '',
      }));
      await patch(`/api/v1/agents/${agentId}/resources/${fieldModel.id}/fields`, { fields });
      await qc.invalidateQueries({ queryKey: ['agent-resources', agentId] });
      setFieldModel(null);
      toast('字段中文词典已保存，Agent 将按此理解字段含义', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setSavingFields(false);
    }
  }

  async function toggleModelEnabled(m: AgentResource) {
    try {
      await patch(`/api/v1/agents/${agentId}/resources/${m.id}`, { enabled: m.enabled === false });
      await qc.invalidateQueries({ queryKey: ['agent-resources', agentId] });
      toast(m.enabled === false ? '数据表已启用' : '数据表已停用，Agent 不再读取', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function uploadKnowledgeFile(file: File, kind: 'template' | 'business') {
    setUploadingKbKind(kind);
    try {
      const form = new FormData();
      form.append('file', file);
      form.append('knowledge_type', kind);
      const res = await post<AgentKnowledge>(`/api/v1/agents/${agentId}/knowledge/upload`, form);
      await qc.invalidateQueries({ queryKey: ['agent-knowledge', agentId] });
      toast(
        kind === 'template'
          ? `已上传报告模板「${res.title}」：Agent 生成报告时将严格遵循该模板结构`
          : `已上传业务知识「${res.title}」，已建立语义相似索引（${res.chunk_count} 段）`,
        'success',
      );
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setUploadingKbKind(null);
    }
  }

  async function addManualKnowledge() {
    if (!manualTitle.trim() || !manualContent.trim()) {
      toast('请填写知识标题与内容', 'error');
      return;
    }
    try {
      await post(`/api/v1/agents/${agentId}/knowledge`, {
        title: manualTitle.trim(), content: manualContent.trim(),
      });
      setManualTitle('');
      setManualContent('');
      setManualOpen(false);
      await qc.invalidateQueries({ queryKey: ['agent-knowledge', agentId] });
      toast('业务知识已添加并建立语义索引，Agent 将按问题相关性采用', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function saveKnowledgeEdit() {
    if (!editingKb) return;
    try {
      await patch(`/api/v1/agents/${agentId}/knowledge/${editingKb.id}`, {
        title: editTitle.trim(), content: editContent.trim(),
      });
      setEditingKb(null);
      await qc.invalidateQueries({ queryKey: ['agent-knowledge', agentId] });
      toast('知识内容已更新', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function removeKnowledge(k: AgentKnowledge) {
    if (!window.confirm(`删除${k.knowledge_type === 'template' ? '报告模板' : '业务知识'}「${k.title}」？`)) return;
    try {
      await del(`/api/v1/agents/${agentId}/knowledge/${k.id}`);
      if (viewingKb?.id === k.id) setViewingKb(null);
      if (editingKb?.id === k.id) setEditingKb(null);
      await qc.invalidateQueries({ queryKey: ['agent-knowledge', agentId] });
      toast('知识条目已删除', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function openReport(t: AgentTask) {
    setReportTask(t);
    setReportMd('');
    setShareUrl('');
    setShareExp('');
    setReportLoading(true);
    try {
      const [md, share] = await Promise.all([
        apiText(withInline(reportFileUrl(t))),
        post<ShareResult>(`/api/v1/audit/tasks/${t.id}/share`),
      ]);
      setReportMd(md);
      setShareUrl(share.url);
      setShareExp(share.expires_at);
    } catch (e) {
      toast((e as Error).message, 'error');
      setReportTask(null);
    } finally {
      setReportLoading(false);
    }
  }

  async function copyText(text: string, label = '已复制到剪贴板') {
    try {
      await navigator.clipboard.writeText(text);
      toast(label, 'success');
    } catch {
      toast('复制失败，请手动选中复制', 'error');
    }
  }

  async function revokeShare() {
    if (!reportTask) return;
    try {
      await del(`/api/v1/audit/tasks/${reportTask.id}/share`);
      setShareUrl('');
      toast('分享链接已撤销', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  function reportFileUrl(t: AgentTask) {
    return t.report_url || `/api/v1/audit/tasks/${t.id}/report`;
  }

  async function confirmDeleteTask() {
    if (!deletingTask) return;
    const target = deletingTask;
    try {
      await del(`/api/v1/audit/tasks/${target.id}`);
      setDeletingTask(null);
      if (selectedId === target.id) setSelectedId(null);
      if (reportTask?.id === target.id) setReportTask(null);
      if (items.length === 1 && page > 1) setPage((p) => p - 1);
      else await tasks.refetch();
      toast('任务及其推理轨迹、报告已删除', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  const audit = tasks.data;
  const active = detail.data;
  const items = audit?.items || [];
  const kbRows = knowledge.data || [];
  const kbTemplates = kbRows.filter((k) => k.knowledge_type === 'template');
  const kbBusinessRows = kbRows.filter((k) => k.knowledge_type !== 'template');
  const kbTotalChunks = kbRows.reduce((sum, k) => sum + (k.chunk_count || 0), 0);
  const kbKw = kbKeyword.trim().toLowerCase();
  const kbVisibleRows = kbRows.filter((k) => {
    if (kbFilter === 'template' && k.knowledge_type !== 'template') return false;
    if (kbFilter === 'business' && k.knowledge_type === 'template') return false;
    if (kbKw && !`${k.title} ${k.content}`.toLowerCase().includes(kbKw)) return false;
    return true;
  });
  const totalPages = audit?.total_pages || 1;
  const pageNumbers = Array.from(
    { length: Math.min(5, totalPages) },
    (_, i) => Math.min(Math.max(1, page - 2), Math.max(1, totalPages - 4)) + i,
  ).filter((n) => n <= totalPages);

  function renderFieldContent(model: AgentResource) {
    const fields = model.field_meta || [];
    const visible = onlyMissing ? fields.filter((f) => !(fieldDrafts[f.name]?.label_zh || '').trim()) : fields;
    const filled = fields.filter((f) => (fieldDrafts[f.name]?.label_zh || '').trim()).length;
    const updateDraft = (name: string, key: 'label_zh' | 'description', value: string) => {
      setFieldDrafts((prev) => ({ ...prev, [name]: { ...(prev[name] || { label_zh: '', description: '' }), [key]: value } }));
    };
    return (
      <>
        <div className="da-note" style={{ marginBottom: 14 }}>
          <Table2 size={14} /> {model.source_name || '本地文件'} · {model.rows ?? '—'} 行 × {fields.length} 列 · 已维护中文 {filled}/{fields.length}
        </div>
        {model.description && <div className="da-note" style={{ marginBottom: 14 }}>数据描述：{model.description}</div>}
        <button className={`btn sm ${onlyMissing ? 'primary' : 'ghost'}`} style={{ marginBottom: 12 }} onClick={() => setOnlyMissing((v) => !v)}>仅看缺中文</button>
        {!fields.length && <div className="da-empty-mini">该数据表暂无字段信息</div>}
        {fields.length > 0 && (
          <div className="table-wrap"><table className="da-fields-table">
            <thead><tr>
              <th style={{ width: 150 }}>字段名</th><th style={{ width: 110 }}>类型</th>
              <th style={{ width: 150 }}>源库注释</th><th style={{ width: 155 }}>中文名称</th>
              <th>业务口径说明</th><th style={{ width: 78 }}>状态</th>
            </tr></thead>
            <tbody>{visible.map((f) => (
              <tr key={f.name}>
                <td className="mono" title={f.name}>{f.name}{f.primary_key && <span className="badge brand" style={{ marginLeft: 6 }}>PK</span>}</td>
                <td className="mono" style={{ color: 'var(--text-secondary)' }}>{f.data_type || '—'}</td>
                <td style={{ maxWidth: 150, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', color: 'var(--text-secondary)' }} title={f.source_comment}>
                  {f.source_comment || <span className="da-muted">无</span>}
                </td>
                <td><input className="input da-input" value={fieldDrafts[f.name]?.label_zh || ''}
                  placeholder={f.source_comment || '如：订单金额'} onChange={(e) => updateDraft(f.name, 'label_zh', e.target.value)} /></td>
                <td><input className="input da-input" value={fieldDrafts[f.name]?.description || ''}
                  placeholder="选填：单位、统计口径、枚举含义" onChange={(e) => updateDraft(f.name, 'description', e.target.value)} /></td>
                <td><span className={`badge ${f.status === 'missing' ? 'warning' : 'success'}`}>
                  {f.status === 'missing' ? '待补充' : f.status === 'source' ? '源注释' : '已维护'}
                </span></td>
              </tr>
            ))}</tbody>
          </table></div>
        )}
        {(() => {
          let sampleRows: Array<Record<string, unknown>> | null = null;
          try {
            const parsed = JSON.parse(model.sample || model.preview || '');
            if (Array.isArray(parsed) && parsed.length) sampleRows = parsed;
          } catch { /* 非 JSON 样本不展示 */ }
          if (!sampleRows) return null;
          const cols = Array.from(new Set(sampleRows.flatMap((r) => Object.keys(r || {})))).slice(0, 30);
          return (
            <div className="da-sample-table">
              <div className="da-sample-head">样本数据（前 {sampleRows.length} 行 · 只读）</div>
              <div className="table-wrap"><table>
                <thead><tr>{cols.map((c) => (
                  <th key={c} title={c}>{(fieldDrafts[c]?.label_zh || '').trim() || c}</th>
                ))}</tr></thead>
                <tbody>{sampleRows.map((row, idx) => (
                  <tr key={idx}>{cols.map((c) => {
                    const val = row?.[c];
                    const text = val === null || val === undefined ? '' : typeof val === 'object' ? JSON.stringify(val) : String(val);
                    return <td key={c} title={text}>{text}</td>;
                  })}</tr>
                ))}</tbody>
              </table></div>
            </div>
          );
        })()}
      </>
    );
  }

  return (
    <div className="agent-settings-layout">
      <aside className="settings-nav" aria-label="Agent 设置导航">
        <Link to={`/agents/${agentId}`} className="settings-back" title="返回 Agent 对话" aria-label="返回 Agent 对话"><ArrowLeft size={16} /></Link>
        <div className="settings-nav-title">Agent 设置</div>
        {SECTIONS.map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            type="button"
            className={`settings-nav-item ${section === key ? 'active' : ''}`}
            onClick={() => setSection(key)}
          >
            <Icon size={16} /> <span>{label}</span>
          </button>
        ))}
        <div className="settings-nav-note">
          <div className="settings-nav-note-title">数据与知识独立管理</div>
          <div className="settings-nav-note-body">
            上传的 Excel / CSV 自动解析表头与统计，供 Agent 工具直接读取；PDF / MD 模板与手动知识供推理检索。
          </div>
        </div>
      </aside>

      <div className="settings-main">
        <div className="settings-topbar">
          <div>
            <div className="settings-topbar-title">{agent?.name || 'Agent'} · 设置</div>
            <div className="settings-topbar-sub">{SECTIONS.find((s) => s.key === section)?.desc}</div>
          </div>
        </div>

        <div className="settings-body">
          {section === 'basic' && (
            <Card title="基础配置" sub={agent ? `${agent.type === 'general' ? '通用 Agent' : '自定义 Agent'} · ${agent.model_name || '未绑定模型'}` : ''}
              actions={agent && <Badge status={agent.status} />}>
              {agent ? (
                <>
                  <div className="form-row">
                    <div className="form-field"><label>Agent 名称</label>
                      <input className="input" value={draft.name} onChange={(e) => updateDraft('name', e.target.value)} placeholder="请输入 Agent 名称" />
                    </div>
                    <div className="form-field">
                      <label>绑定模型</label>
                      <select className="select" value={draft.model_name} onChange={(e) => updateDraft('model_name', e.target.value)}>
                        <option value="">请选择模型</option>
                        {models.map((m) => <option key={m.id} value={m.model_name}>{m.model_name} · {m.provider_name}</option>)}
                      </select>
                    </div>
                  </div>
                  <div className="form-field"><label>Agent 描述</label>
                    <textarea className="textarea" value={draft.description} onChange={(e) => updateDraft('description', e.target.value)} placeholder="描述该 Agent 的用途与适用场景" />
                  </div>
                  <div className="form-field"><label>System Prompt</label>
                    <textarea className="textarea" style={{ minHeight: 140 }} value={draft.system_prompt} onChange={(e) => updateDraft('system_prompt', e.target.value)} placeholder="定义角色、输出风格与约束条件" />
                  </div>
                  <div className="form-row">
                    <div className="form-field" style={{ maxWidth: 240 }}>
                      <label>最大执行步骤数（1~64）</label>
                      <input className="input" type="number" min={1} max={64} value={draft.max_steps}
                        onChange={(e) => updateDraft('max_steps', Number(e.target.value))} />
                    </div>
                    <div className="form-field" style={{ justifyContent: 'flex-end' }}>
                      <button className="btn primary" disabled={saving || !dirty}
                        onClick={() => void saveSettings()}><Save /> {saving ? '保存中…' : '保存配置'}</button>
                    </div>
                  </div>
                  {!dirty && (
                    <div className="inline-controls" style={{ marginTop: 4 }}>
                      {(agent.tool_refs || []).map((t) => <span className="badge brand" key={t}>{t}</span>)}
                    </div>
                  )}
                </>
              ) : <StateView loading={agents.isLoading} error={agents.error} empty emptyText="Agent 不存在" />}
            </Card>
          )}

          {section === 'data' && (
            <>
              <div className="settings-section-head">
                <h2>数据接入</h2>
                <p>先建立数据源（本地文件 / 数据库），再选择数据源创建数据集；数据表描述将帮助模型判断是否需要采用该表数据</p>
              </div>
              <div className="da-note"><ShieldCheck size={14} />
                只读保护：数据源中的表仅支持查询（SELECT），不支持修改、删除等危险操作；平台仅读取表结构与数据，任何写入 SQL 均会被拦截。
              </div>
              <div className="da-steps">
                <span className="da-step"><b>1</b> 新建数据源（本地文件 / 数据库直连 / Hive 离线导入）</span>
                <span className="da-step-arrow">→</span>
                <span className="da-step"><b>2</b> 选择数据源创建数据集</span>
                <span className="da-step-arrow">→</span>
                <span className="da-step"><b>3</b> 维护数据描述与字段中文</span>
              </div>

              <Card
                title="数据源"
                sub={`共 ${sources.length} 个 · 支持文件导入 ClickHouse、ClickHouse / PostgreSQL / MySQL / Oracle / SAP HANA 直连查询、Hive 离线分区迁移 · 仅只读`}
                className="da-section-card"
                actions={<button className="btn primary sm" onClick={() => openSourceModal('create')}><Plus /> 新建数据源</button>}
              >
                <StateView loading={dataSources.isLoading} error={dataSources.error} empty={!sources.length}
                  emptyText="暂无数据源，点击右上「新建数据源」添加本地文件或数据库连接">
                  <div className="table-wrap"><table>
                    <thead><tr>
                      <th>数据源名称</th><th>类型</th><th>连接 / 文件信息</th>
                      <th style={{ width: 135 }}>数据表</th><th style={{ width: 90 }}>状态</th><th style={{ width: 120 }}>操作</th>
                    </tr></thead>
                    <tbody>{sources.map((s) => {
                      const info = s.meta_json?.storage_backend === 'clickhouse' && s.db_type === 'clickhouse'
                        ? `${s.database}.${String(s.meta_json?.ch_table || '')}（${String(s.meta_json?.original_filename || s.name)}）`
                        : (s.db_type === 'file' || s.db_type === 'sqlite')
                          ? (s.file_path || '').split('/').pop()
                          : `${s.host}:${s.port}/${s.database}`;
                      return (
                        <tr key={s.id}>
                          <td><strong>{s.name}</strong></td>
                          <td><Badge text={sourceTypeLabel[s.db_type] || s.db_type} /></td>
                          <td className="mono" style={{ color: 'var(--text-secondary)', maxWidth: 300, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={info}>{info}</td>
                          <td title={s.db_type === 'hive' ? `Hive 源表共 ${s.table_count} 张，已离线迁移 ${s.imported_table_count ?? 0} 张至 ClickHouse` : '检测连接或保存数据源时探测到的源库/源文件只读表数量'}>
                            {s.db_type === 'hive' ? (
                              <span><strong>{s.imported_table_count ?? 0}</strong> 已导入 / {s.table_count} 张</span>
                            ) : `${s.table_count} 张`}
                          </td>
                          <td><Badge status={s.status} /></td>
                          <td><div className="inline-controls">
                            {s.db_type === 'hive' && !s.virtual && (
                              <button className="btn sm ghost" title="离线导入 Hive 表 / 分区至 ClickHouse" onClick={() => openHiveModal(s)}>
                                <History size={13} /> 导入
                              </button>
                            )}
                            <button className="btn sm ghost" disabled={s.virtual} title="编辑数据源" onClick={() => openSourceModal('edit', s)}><Pencil size={13} /></button>
                            <button className="btn sm ghost" title="删除数据源" onClick={() => void removeSource(s)}><Trash2 size={13} /></button>
                          </div></td>
                        </tr>
                      );
                    })}</tbody>
                  </table></div>
                </StateView>
              </Card>

              <Card
                title="数据表"
                sub={`共 ${dataRows.length} 张 · 只读查询 · 数据描述用于模型判断是否需要采用该表数据`}
                className="da-section-card"
                actions={<button className="btn primary sm" onClick={openDatasetModal}><Plus /> 创建数据集</button>}
              >
                <StateView loading={resources.isLoading} error={resources.error} empty={!dataRows.length}
                  emptyText="暂无数据表，请点击右上「创建数据集」选择数据源">
                  <div className="table-wrap"><table>
                    <thead><tr>
                      <th>数据表名称</th><th>数据描述</th><th style={{ width: 110 }}>数据数量</th>
                      <th style={{ width: 150 }}>来源数据源</th><th style={{ width: 110 }}>字段中文</th>
                      <th style={{ width: 90 }}>状态</th><th style={{ width: 220 }}>操作</th>
                    </tr></thead>
                    <tbody>{dataRows.map((m) => {
                      const total = (m.field_meta || []).length;
                      const labelled = (m.field_meta || []).filter((f) => f.label_zh).length;
                      return (
                        <tr key={m.id} className="da-table-row" onClick={() => openPreviewModal(m)}>
                          <td>
                            <button type="button" className="da-table-link" title="点击在当前页面弹窗只读查看数据表内容（最多 1000 行，支持筛选与翻页）"
                              onClick={(e) => { e.stopPropagation(); openPreviewModal(m); }}>{m.display_name || m.name}</button>
                            <div className="mono" style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{m.name}</div>
                          </td>
                          <td style={{ maxWidth: 340, color: 'var(--text-secondary)' }}>
                            {m.description || <span className="da-muted">未填写描述，模型可能无法判断该表用途</span>}
                          </td>
                          <td>{formatNumber(m.rows ?? 0)} 行</td>
                          <td>{m.source_name || '本地上传'}</td>
                          <td><span className={`badge ${labelled < total ? 'warning' : 'success'}`}>{labelled}/{total}</span></td>
                          <td><Badge status={m.enabled === false ? 'disabled' : 'enabled'} text={m.enabled === false ? '已停用' : '启用中'} /></td>
                          <td><div className="inline-controls" onClick={(e) => e.stopPropagation()}>
                            <button className="btn sm ghost" onClick={() => setFieldModel(m)}><Pencil size={13} />字段</button>
                            <button className="btn sm ghost" onClick={() => openModelEdit(m)}><Settings2 size={13} />编辑</button>
                            <button className="btn sm ghost" onClick={() => void toggleModelEnabled(m)}>{m.enabled === false ? '启用' : '停用'}</button>
                            <button className="btn sm ghost" title="删除数据表" onClick={() => void removeResource(m)}><Trash2 size={13} /></button>
                          </div></td>
                        </tr>
                      );
                    })}</tbody>
                  </table></div>
                </StateView>
              </Card>
            </>
          )}

          {section === 'knowledge' && (
            <>
              <div className="kb-hero">
                <div className="kb-hero-copy">
                  <h2><BookOpen size={19} /> 知识库</h2>
                  <p>报告模板决定 Agent 最终报告的结构与格式；业务知识自动建立语义相似索引，回答时仅注入与用户问题相关的条目。</p>
                </div>
                <div className="kb-hero-actions">
                  <label className={`btn primary kb-file-btn ${uploadingKbKind === 'template' ? 'is-busy' : ''}`}>
                    {uploadingKbKind === 'template' ? <Loader2 className="spin" /> : <FileText />}
                    {uploadingKbKind === 'template' ? '正在解析…' : '上传报告模板'}
                    <input type="file" accept=".pdf,.docx,.md,.markdown,.txt" hidden disabled={Boolean(uploadingKbKind)}
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) void uploadKnowledgeFile(f, 'template');
                        e.target.value = '';
                      }} />
                  </label>
                  <label className={`btn kb-file-btn ${uploadingKbKind === 'business' ? 'is-busy' : ''}`}>
                    {uploadingKbKind === 'business' ? <Loader2 className="spin" /> : <Upload />}
                    {uploadingKbKind === 'business' ? '正在解析…' : '上传业务知识'}
                    <input type="file" accept=".pdf,.docx,.md,.markdown,.txt" hidden disabled={Boolean(uploadingKbKind)}
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) void uploadKnowledgeFile(f, 'business');
                        e.target.value = '';
                      }} />
                  </label>
                  <button className="btn" onClick={() => {
                    setManualTitle(''); setManualContent(''); setManualOpen(true);
                  }}><Plus /> 新增业务知识</button>
                </div>
              </div>

              <div className="kb-stats">
                <div className="kb-stat">
                  <span className="kb-stat-icon template"><FileText size={16} /></span>
                  <div><strong>{kbTemplates.length}</strong><span>报告模板</span></div>
                </div>
                <div className="kb-stat">
                  <span className="kb-stat-icon business"><BookOpen size={16} /></span>
                  <div><strong>{kbBusinessRows.length}</strong><span>业务知识</span></div>
                </div>
                <div className="kb-stat">
                  <span className="kb-stat-icon index"><Sparkles size={16} /></span>
                  <div><strong>{formatNumber(kbTotalChunks)}</strong><span>语义索引分块</span></div>
                </div>
                <div className="kb-stat kb-stat-hint">
                  <ShieldCheck size={15} />
                  <span>业务知识按问题语义相似度检索注入；未达到相关性阈值时不会强行使用</span>
                </div>
              </div>

              <Card className="kb-table-card">
                <div className="kb-toolbar">
                  <div className="kb-filter-tabs">
                    <button className={`kb-tab ${kbFilter === 'all' ? 'active' : ''}`} onClick={() => setKbFilter('all')}>全部 <em>{kbRows.length}</em></button>
                    <button className={`kb-tab ${kbFilter === 'template' ? 'active' : ''}`} onClick={() => setKbFilter('template')}>报告模板 <em>{kbTemplates.length}</em></button>
                    <button className={`kb-tab ${kbFilter === 'business' ? 'active' : ''}`} onClick={() => setKbFilter('business')}>业务知识 <em>{kbBusinessRows.length}</em></button>
                  </div>
                  <div className="audit-search kb-search">
                    <Search size={14} />
                    <input className="input" value={kbKeyword} placeholder="搜索标题或内容"
                      onChange={(e) => setKbKeyword(e.target.value)} />
                  </div>
                </div>
                <StateView loading={knowledge.isLoading} error={knowledge.error} empty={!kbVisibleRows.length}
                  emptyText={kbRows.length ? '没有符合筛选条件的知识条目' : '暂无知识条目，请上传报告模板、上传业务知识文件或手动新增'}>
                  <div className="table-wrap kb-table-wrap">
                    <table className="kb-table">
                      <thead><tr>
                        <th style={{ width: 112 }}>类型</th>
                        <th style={{ width: '22%' }}>标题</th>
                        <th style={{ width: 160 }}>来源</th>
                        <th>内容摘要</th>
                        <th style={{ width: 74 }}>索引</th>
                        <th style={{ width: 150 }}>更新时间</th>
                        <th style={{ width: 168 }}>操作</th>
                      </tr></thead>
                      <tbody>
                        {kbVisibleRows.map((k) => (
                          <tr key={k.id}>
                            <td>
                              {k.knowledge_type === 'template'
                                ? <span className="kb-type-pill template"><FileText size={12} /> 报告模板</span>
                                : <span className="kb-type-pill business"><BookOpen size={12} /> 业务知识</span>}
                            </td>
                            <td>
                              <button type="button" className="kb-title-link" title="点击查看完整内容"
                                onClick={() => setViewingKb(k)}>{k.title}</button>
                            </td>
                            <td className="kb-source">
                              {k.source_type === 'manual' ? (
                                <span className="kb-manual-tag">手动录入</span>
                              ) : (
                                <span className="kb-file-cell">
                                  <span className="kb-ext">{k.source_type.toUpperCase()}</span>
                                  <span className="kb-file-name" title={k.file_name || k.title}>{k.file_name || '已上传文件'}</span>
                                </span>
                              )}
                            </td>
                            <td className="kb-summary">{k.content.replace(/\s+/g, ' ').slice(0, 96)}{k.content.length > 96 ? '…' : ''}</td>
                            <td><span className="kb-chunks">{k.chunk_count} 段</span></td>
                            <td className="kb-time">{formatTime(k.updated_at)}</td>
                            <td>
                              <div className="inline-controls kb-row-actions">
                                <button className="btn sm ghost" onClick={() => setViewingKb(k)}><Eye size={13} /> 查看</button>
                                {k.knowledge_type !== 'template' && (
                                  <button className="btn sm ghost" onClick={() => {
                                    setEditingKb(k); setEditTitle(k.title); setEditContent(k.content);
                                  }}><Pencil size={13} /> 编辑</button>
                                )}
                                <button className="btn sm ghost kb-del" title="删除" onClick={() => void removeKnowledge(k)}>
                                  <Trash2 size={13} />
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </StateView>
                <div className="kb-foot">
                  <span><FileText size={13} /> 报告模板：支持 PDF / Word / Markdown / TXT，Agent 生成报告时严格遵循其章节结构</span>
                  <span><Sparkles size={13} /> 业务知识：自动分块建立语义相似索引，按问题相关性注入，也支持 search_agent_knowledge 检索</span>
                </div>
              </Card>
            </>
          )}

          {section === 'audit' && (
            <Card title="审计" sub="按日期倒序展示历史任务，支持关键词、日期、会话 ID 与状态筛选，可查看推理过程与分享报告">
              <div className="audit-filters">
                <div className="form-field" style={{ flex: '2 1 220px' }}><label>关键词</label>
                  <div className="audit-search">
                    <Search size={14} />
                    <input className="input" value={filters.keyword} placeholder="搜索任务 ID、输入内容或会话 ID"
                      onChange={(e) => updateFilters({ keyword: e.target.value })} />
                  </div>
                </div>
                <div className="form-field"><label>开始日期</label>
                  <input className="input" type="date" value={filters.created_from}
                    onChange={(e) => updateFilters({ created_from: e.target.value })} />
                </div>
                <div className="form-field"><label>结束日期</label>
                  <input className="input" type="date" value={filters.created_to}
                    onChange={(e) => updateFilters({ created_to: e.target.value })} />
                </div>
                <div className="form-field"><label>会话 ID / Session ID</label>
                  <input className="input" value={filters.session_id} placeholder="输入完整或部分会话 ID"
                    onChange={(e) => updateFilters({ session_id: e.target.value })} />
                </div>
                <div className="form-field" style={{ flex: '0 1 140px' }}><label>状态</label>
                  <select className="select" value={filters.status} onChange={(e) => updateFilters({ status: e.target.value })}>
                    <option value="">全部状态</option>
                    <option value="queued">排队中</option>
                    <option value="running">运行中</option>
                    <option value="succeeded">成功</option>
                    <option value="failed">失败</option>
                  </select>
                </div>
                <button className="btn sm ghost" onClick={() => { setFilters(EMPTY_FILTERS); setPage(1); }}>重置筛选</button>
              </div>

              <StateView loading={tasks.isLoading} error={tasks.error} empty={!items.length} emptyText="没有符合条件的任务">
                <div className="table-wrap"><table>
                  <thead><tr><th>任务 ID</th><th>会话 ID</th><th>状态</th><th>输入摘要</th><th>Token</th><th>耗时</th><th>创建时间</th><th>操作</th></tr></thead>
                  <tbody>{items.map((t) => (
                    <tr key={t.id}>
                      <td className="mono">{t.id.slice(0, 8)}</td>
                      <td className="mono" title={t.session_id || ''}>{t.session_id ? t.session_id.slice(0, 12) : '—'}</td>
                      <td><Badge status={t.status} /></td>
                      <td style={{ maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={t.input_text}>{t.input_text}</td>
                      <td>{formatNumber(t.tokens)}</td>
                      <td>{t.latency_ms} ms</td>
                      <td>{formatTime(t.created_at)}</td>
                      <td>
                        <div className="audit-actions">
                          <button className="btn sm" onClick={() => setSelectedId(t.id)}>
                            <Sparkles /> 推理过程
                          </button>
                          <button className="btn sm" disabled={!t.has_report}
                            title={t.has_report ? '在线查看报告并分享' : '该任务暂无报告文件'}
                            onClick={() => void openReport(t)}>
                            <FileText /> 查看报告
                          </button>
                          <button className="btn sm danger" title="删除任务、推理轨迹与报告"
                            onClick={() => setDeletingTask(t)}>
                            <Trash2 /> 删除
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}</tbody>
                </table></div>
              </StateView>

              <div className="audit-pagination">
                <div className="audit-pagination-info">
                  共 <strong>{formatNumber(audit?.total || 0)}</strong> 条 · 按创建日期倒序 · 第 {page} / {totalPages} 页
                </div>
                <div className="audit-pagination-controls">
                  <label className="audit-page-size">每页
                    <select className="select" value={pageSize} onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1); }}>
                      <option value={10}>10 条</option>
                      <option value={20}>20 条</option>
                      <option value={50}>50 条</option>
                    </select>
                  </label>
                  <button className="btn sm ghost" disabled={page <= 1} onClick={() => setPage(1)} title="首页">«</button>
                  <button className="btn sm ghost" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} title="上一页"><ChevronLeft /></button>
                  {pageNumbers.map((n) => (
                    <button key={n} className={`btn sm ${n === page ? 'primary' : 'ghost'}`} onClick={() => setPage(n)}>{n}</button>
                  ))}
                  <button className="btn sm ghost" disabled={page >= totalPages} onClick={() => setPage((p) => Math.min(totalPages, p + 1))} title="下一页"><ChevronRight /></button>
                  <button className="btn sm ghost" disabled={page >= totalPages} onClick={() => setPage(totalPages)} title="末页">»</button>
                </div>
              </div>
            </Card>
          )}
        </div>
      </div>

      {active && (
        <div className="audit-modal-backdrop" onClick={(e) => { if (e.target === e.currentTarget) setSelectedId(null); }}>
          <div className="audit-modal" role="dialog" aria-modal="true" aria-label="任务推理过程">
            <div className="audit-modal-head">
              <div>
                <h3 className="card-title">推理过程 · 任务 {active.id.slice(0, 8)}</h3>
                <p className="card-sub">{active.input_text}</p>
              </div>
              <button className="btn sm ghost" onClick={() => setSelectedId(null)} aria-label="关闭"><X /></button>
            </div>
            <div className="audit-modal-meta">
              <Badge status={active.status} />
              <span>{formatNumber(active.tokens)} tok · {active.latency_ms} ms</span>
              <span>{formatTime(active.created_at)}</span>
              {active.session_id && <span className="mono">session: {active.session_id}</span>}
              {active.error_message && <span className="badge danger">{active.error_message}</span>}
            </div>
            <div className="audit-modal-body">
              <StateView loading={detail.isLoading} error={detail.error} empty={!active.steps?.length} emptyText="该任务暂无推理步骤记录">
                <StageTrace steps={active.steps || []} allOpenInitial finished={active.status === 'succeeded' || active.status === 'failed'} />
              </StateView>
              {active.output_text && (
                <div className="report-md" style={{ marginTop: 14 }}><ReportMarkdown>{active.output_text}</ReportMarkdown></div>
              )}
            </div>
            <div className="audit-modal-foot">
              {active.has_report ? (
                <a className="btn sm" href={reportFileUrl(active)} download><Download /> 下载报告</a>
              ) : (
                <button className="btn sm" disabled><Download /> 下载报告</button>
              )}
              <button className="btn sm primary" onClick={() => setSelectedId(null)}>关闭</button>
            </div>
          </div>
        </div>
      )}

      {reportTask && (
        <div className="audit-modal-backdrop" onClick={(e) => { if (e.target === e.currentTarget) setReportTask(null); }}>
          <div className="audit-modal" role="dialog" aria-modal="true" aria-label="查看报告">
            <div className="audit-modal-head">
              <div>
                <h3 className="card-title">查看报告 · {reportTask.id.slice(0, 8)}</h3>
                <p className="card-sub">{reportTask.input_text}</p>
              </div>
              <div className="audit-actions">
                <button className="btn sm" disabled={!shareUrl}
                  onClick={() => void copyText(`${window.location.origin}${shareUrl}`, '公开链接已复制')}>
                  <Link2 /> 复制链接
                </button>
                <button className="btn sm primary" disabled={!shareUrl}
                  onClick={() => void copyText(`${window.location.origin}${shareUrl}`, '分享链接已复制，可发给同事查看')}>
                  <Share2 /> 分享报告
                </button>
                <a className="btn sm" href={reportFileUrl(reportTask)} download>
                  <Download /> 下载 .md
                </a>
                <button className="btn sm ghost" onClick={() => setReportTask(null)} aria-label="关闭"><X /></button>
              </div>
            </div>
            <div className="audit-modal-meta">
              <Badge status={reportTask.status} />
              <span>{formatNumber(reportTask.tokens)} tok · {reportTask.latency_ms} ms</span>
              <span>{formatTime(reportTask.created_at)}</span>
              <a className="badge brand" href={withInline(reportFileUrl(reportTask))} target="_blank" rel="noreferrer">报告文件链接</a>
            </div>
            {shareUrl && (
              <div className="report-share-bar">
                <Share2 size={14} />
                <span className="mono" style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  公开只读链接：{`${window.location.origin}${shareUrl}`} · 有效期至 {formatTime(shareExp)}
                </span>
                <button className="btn sm ghost" onClick={() => void revokeShare()}>撤销分享</button>
              </div>
            )}
            <div className="audit-modal-body">
              <StateView loading={reportLoading} empty={!reportMd} emptyText="报告内容为空">
                <div className="report-md"><ReportMarkdown>{reportMd}</ReportMarkdown></div>
              </StateView>
            </div>
            <div className="audit-modal-foot">
              <button className="btn sm primary" onClick={() => setReportTask(null)}>关闭</button>
            </div>
          </div>
        </div>
      )}

      {viewingKb && (
        <Modal title={viewingKb.knowledge_type === 'template' ? `报告模板 · ${viewingKb.title}` : `业务知识 · ${viewingKb.title}`} wide
          onClose={() => setViewingKb(null)}
          footer={<div className="kb-view-foot">
            <div className="kb-view-meta-inline">
              <span>{viewingKb.knowledge_type === 'template' ? '报告模板' : '业务知识'}</span>
              <span>{viewingKb.source_type === 'manual' ? '手动录入' : (viewingKb.file_name || viewingKb.source_type.toUpperCase())}</span>
              <span>{viewingKb.chunk_count} 段 · {formatNumber(viewingKb.chars)} 字</span>
              <span>更新于 {formatTime(viewingKb.updated_at)}</span>
            </div>
            <div className="inline-controls">
              {viewingKb.knowledge_type !== 'template' && (
                <button className="btn primary" onClick={() => {
                  const k = viewingKb;
                  setViewingKb(null);
                  setEditingKb(k); setEditTitle(k.title); setEditContent(k.content);
                }}><Pencil size={13} /> 编辑内容</button>
              )}
              <button className="btn" onClick={() => setViewingKb(null)}>关闭</button>
            </div>
          </div>}>
          {viewingKb.knowledge_type === 'template' && (
            <div className="da-note" style={{ marginBottom: 12 }}>
              <FileText size={14} /> 该模板会在 Agent 执行任务时作为报告写作规范注入，最终报告必须遵循其章节结构与格式。
            </div>
          )}
          <div className="kb-view-content">{viewingKb.content}</div>
        </Modal>
      )}

      {(editingKb || manualOpen) && (
        <Modal title={manualOpen ? '新增业务知识' : `编辑业务知识 · ${editingKb?.title || ''}`}
          onClose={() => { setEditingKb(null); setManualOpen(false); }}
          footer={<>
            <button className="btn" onClick={() => { setEditingKb(null); setManualOpen(false); }}>取消</button>
            <button className="btn primary" onClick={() => void (manualOpen ? addManualKnowledge() : saveKnowledgeEdit())}>
              <Check size={14} /> {manualOpen ? '保存业务知识' : '保存修改'}
            </button>
          </>}>
          <div className="form-field"><label>标题</label>
            <input className="input" value={manualOpen ? manualTitle : editTitle}
              onChange={(e) => (manualOpen ? setManualTitle(e.target.value) : setEditTitle(e.target.value))}
              placeholder="如：Q2 销售口径说明" />
          </div>
          <div className="form-field"><label>业务知识内容（支持 Markdown）</label>
            <textarea className="textarea" style={{ minHeight: 240 }} value={manualOpen ? manualContent : editContent}
              onChange={(e) => (manualOpen ? setManualContent(e.target.value) : setEditContent(e.target.value))}
              placeholder="输入指标口径、业务规则、常见问答等；保存后自动分块并更新语义相似索引" />
          </div>
          <div className="da-note">
            <Sparkles size={13} /> 保存后系统会自动分块并更新语义相似索引；Agent 回答问题时仅在相关时采用该知识。
          </div>
        </Modal>
      )}

      {deletingTask && (
        <Modal title="删除审计任务" onClose={() => setDeletingTask(null)}
          footer={<>
            <button className="btn" onClick={() => setDeletingTask(null)}>取消</button>
            <button className="btn danger" onClick={() => void confirmDeleteTask()}>确认删除</button>
          </>}>
          <div style={{ fontSize: 13, lineHeight: 1.7 }}>
            确认删除任务 <strong className="mono">{deletingTask.id.slice(0, 8)}</strong>（{formatTime(deletingTask.created_at)}）？
            <p style={{ color: 'var(--text-secondary)', marginTop: 10 }}>
              将一并删除该任务的推理轨迹、审计记录与报告文件，操作不可恢复。
            </p>
          </div>
        </Modal>
      )}

      {sourceModal && (
        <Modal title={sourceModal === 'edit' ? '编辑数据源' : '新建数据源'}
          onClose={() => setSourceModal(null)}
          footer={<>
            <button className="btn" onClick={() => setSourceModal(null)}>取消</button>
            {sourceKind === 'db' && (
              <button className="btn" disabled={testingSource} onClick={() => void testSourceConfig()}>
                <PlugZap /> {testingSource ? '测试中…' : '测试连接'}
              </button>
            )}
            <button className="btn primary" disabled={savingSource || uploadingData}
              onClick={() => void saveSourceConfig()}>
              {savingSource || uploadingData ? '保存中…' : '保存'}
            </button>
          </>}>
          {sourceModal === 'create' && (
            <div className="da-kind-switch">
              <button className={sourceKind === 'file' ? 'active' : ''} onClick={() => switchSourceKind('file')}>
                <FileSpreadsheet size={16} /> 本地文件
              </button>
              <button className={sourceKind === 'db' ? 'active' : ''} onClick={() => switchSourceKind('db')}>
                <Database size={16} /> 数据库
              </button>
            </div>
          )}
          {sourceKind === 'file' && sourceModal === 'create' ? (
            <>
              <div className="form-field"><label>数据源名称（选填，默认取文件名）</label>
                <input className="input" value={sourceForm.name} onChange={(e) => setSourceForm({ ...sourceForm, name: e.target.value })}
                  placeholder="如：2026 Q1 销售明细" />
              </div>
              <label className={`upload-drop ${uploadingData ? 'busy' : ''}`}>
                <Upload size={26} />
                <strong>{uploadingData ? '正在解析文件…' : '点击选择 Excel / CSV / JSON 数据文件'}</strong>
                <span>支持 .xlsx / .xls / .csv / .tsv / .json / .txt，单文件最大 20MB</span>
                <input type="file" accept=".xlsx,.xls,.csv,.tsv,.json,.txt" hidden disabled={uploadingData}
                  onChange={(e) => { const f = e.target.files?.[0]; if (f) setSourceFile(f); e.target.value = ''; }} />
              </label>
              {sourceFile && <div className="da-test-result ok"><Check size={14} /> 已选择：{sourceFile.name}</div>}
              <div className="alert" style={{ marginTop: 12 }}>
                文件将解析并导入平台 ClickHouse 库，后续统一以只读 SQL 查询；上传同名文件将直接覆盖式更新 ClickHouse 表。在下方「创建数据集」中生成数据表后，可维护数据描述与字段中文。
              </div>
            </>
          ) : (
            <>
              <div className="form-field"><label>数据源名称</label>
                <input className="input" value={sourceForm.name} onChange={(e) => setSourceForm({ ...sourceForm, name: e.target.value })}
                  placeholder="如：ERP 销售只读库" />
              </div>
              <div className="form-row">
                <div className="form-field"><label>数据库类型</label>
                  <select className="select" value={sourceForm.db_type} disabled={sourceModal === 'edit'}
                    onChange={(e) => switchDbType(e.target.value as DataSourceForm['db_type'])}>
                    <option value="clickhouse">ClickHouse</option>
                    <option value="postgresql">PostgreSQL</option>
                    <option value="mysql">MySQL</option>
                    <option value="oracle">Oracle（直连）</option>
                    <option value="hana">SAP HANA（直连）</option>
                    <option value="hive">Hive 数仓（离线迁移至 ClickHouse）</option>
                    <option value="sqlserver">SQL Server</option>
                    <option value="sqlite">SQLite（平台存储目录内文件）</option>
                  </select>
                </div>
                {sourceForm.db_type === 'sqlite' ? (
                  <div className="form-field"><label>数据库文件路径</label>
                    <input className="input" value={sourceForm.file_path}
                      onChange={(e) => setSourceForm({ ...sourceForm, file_path: e.target.value })}
                      placeholder="/app/storage/sample.db" />
                  </div>
                ) : (
                  <div className="form-field"><label>主机地址</label>
                    <input className="input" value={sourceForm.host}
                      onChange={(e) => setSourceForm({ ...sourceForm, host: e.target.value })}
                      placeholder="如：db.corp.local 或 10.0.0.12" />
                  </div>
                )}
              </div>
              {sourceForm.db_type !== 'sqlite' && (
                <>
                  <div className="form-row">
                    <div className="form-field" style={{ maxWidth: 140 }}><label>端口</label>
                      <input className="input" type="number" value={sourceForm.port}
                        onChange={(e) => setSourceForm({ ...sourceForm, port: e.target.value })} />
                    </div>
                    <div className="form-field">
                      <label>
                        {sourceForm.db_type === 'oracle' ? 'Service Name / PDB'
                          : sourceForm.db_type === 'hana' ? '默认 Schema（选填）'
                            : sourceForm.db_type === 'hive' ? '默认数据库'
                              : '数据库名'}
                      </label>
                      <input className="input" value={sourceForm.database}
                        onChange={(e) => setSourceForm({ ...sourceForm, database: e.target.value })}
                        placeholder={
                          sourceForm.db_type === 'oracle' ? 'ORCLPDB1'
                            : sourceForm.db_type === 'hana' ? '留空默认取用户名大写 Schema'
                              : sourceForm.db_type === 'hive' ? 'default'
                                : 'sales_db'
                        } />
                    </div>
                  </div>
                  <div className="form-row">
                    <div className="form-field"><label>用户名</label>
                      <input className="input" value={sourceForm.username}
                        onChange={(e) => setSourceForm({ ...sourceForm, username: e.target.value })}
                        placeholder={sourceForm.db_type === 'hive' ? 'hive' : sourceForm.db_type === 'hana' ? 'HANA 只读用户' : 'readonly_user'} />
                    </div>
                    <div className="form-field"><label>密码{sourceModal === 'edit' ? '（留空沿用原密码）' : ''}</label>
                      <input className="input" type="password" value={sourceForm.password}
                        onChange={(e) => setSourceForm({ ...sourceForm, password: e.target.value })}
                        placeholder={sourceForm.db_type === 'hive' ? 'NOSASL 认证可留空' : '建议使用只读账号'} />
                    </div>
                  </div>
                  {sourceForm.db_type === 'hive' && (
                    <div className="form-field" style={{ maxWidth: 260 }}>
                      <label>HiveServer2 认证方式</label>
                      <select className="select" value={sourceForm.auth || 'NONE'}
                        onChange={(e) => setSourceForm({ ...sourceForm, auth: e.target.value })}>
                        <option value="NONE">NONE（SASL 明文，常用）</option>
                        <option value="LDAP">LDAP（用户名 + 密码）</option>
                        <option value="NOSASL">NOSASL（无认证）</option>
                        <option value="CUSTOM">CUSTOM（自定义明文）</option>
                      </select>
                    </div>
                  )}
                </>
              )}
              <div className="alert" style={{ marginTop: 4 }}>
                {sourceForm.db_type === 'hive'
                  ? 'Hive 数仓仅支持离线迁移导入 ClickHouse，不支持直连查询：保存后在数据源列表点击「导入」，选择表/分区与数据保留范围，由后台任务分批迁移；Agent 后续只读查询 ClickHouse 中的数据。'
                  : '凭据加密存储；检测连接或保存时会真实探测连通性并获取源库表数量。创建数据集时仅读取表结构与最多 5 行样本，Agent 查询仅允许受控只读查询（SELECT），禁止任何修改、删除等危险操作。'
                }
                {sourceForm.db_type === 'oracle' && ' Oracle 采用 thin 直连模式，无需安装 Oracle Client。'}
                {sourceForm.db_type === 'hana' && ' SAP HANA 通过 hdbcli 直连，优先 TLS 加密，内网未开启 TLS 时自动回退明文连接。'}
              </div>
              {testResult && (
                <div className={`da-test-result ${testResult.includes('连接成功') ? 'ok' : 'err'}`}>
                  <AlertCircle size={14} /> {testResult}
                </div>
              )}
            </>
          )}
        </Modal>
      )}

      {hiveModal && (
        <Modal title={`Hive 离线导入 · ${hiveModal.name}`} wide className="hive-modal"
          onClose={() => setHiveModal(null)}
          footer={<>
            <span className="hive-hint" style={{ flex: 1 }}>任务由后台 Worker 异步执行，关闭弹窗不会中断导入</span>
            <button className="btn primary" onClick={() => setHiveModal(null)}>关闭</button>
          </>}>
          <div className="da-note" style={{ marginBottom: 14 }}>
            <History size={14} /> Hive 数仓仅支持离线迁移导入 ClickHouse：选择表与分区范围后由后台任务分批抽取写入，数据保留策略会自动清理 ClickHouse 中的历史分区；导入完成后在「创建数据集」中选择已迁移的表。
          </div>

          <div className="hive-section">
            <div className="da-dataset-head">
              <strong>1. 选择 Hive 数据表</strong>
              <div className="inline-controls">
                <select className="select hive-db-select" value={hiveSchema}
                  onChange={(e) => {
                    setHiveSchema(e.target.value);
                    setHivePage(1);
                    setHiveSelected(null);
                    setHivePartInfo(null);
                    setHiveKeywordInput('');
                    setHiveKeyword('');
                  }}>
                  {Array.from(new Set([hiveSchema, ...hiveDatabases])).filter(Boolean).map((db) => (
                    <option key={db} value={db}>{db}</option>
                  ))}
                </select>
                <div className="audit-search"><Search size={14} />
                  <input className="input" value={hiveKeywordInput} placeholder="搜索表名，回车查询"
                    onChange={(e) => setHiveKeywordInput(e.target.value)}
                    onKeyDown={(e) => { if (e.key === 'Enter') searchHiveTables(); }} />
                </div>
                <button className="btn sm ghost" disabled={hiveLoading} onClick={() => searchHiveTables()}>
                  <RefreshCw /> 查询
                </button>
              </div>
            </div>
            <StateView loading={hiveLoading} empty={!hiveTables.length} emptyText="当前库未找到可迁移的 Hive 表">
              <div className="table-wrap hive-table-list"><table>
                <thead><tr>
                  <th>表名</th><th>导入状态</th><th style={{ width: 100 }}>操作</th>
                </tr></thead>
                <tbody>{hiveTables.map((t) => (
                  <tr key={t.full_name} className={hiveSelected?.name === t.name ? 'da-row-loaded' : ''}>
                    <td className="mono">{t.name}</td>
                    <td>{t.imported
                      ? <span className="badge success">已导入 · {formatNumber(t.imported_rows || 0)} 行 · {t.imported_partitions || 0} 分区</span>
                      : <span className="badge">未导入</span>}</td>
                    <td>
                      <button className="btn sm ghost" onClick={() => void selectHiveTable(t)}>
                        {hiveSelected?.name === t.name ? '已选择' : t.imported ? '重新导入' : '选择'}
                      </button>
                    </td>
                  </tr>
                ))}</tbody>
              </table></div>
            </StateView>
            <div className="da-browse-foot">
              <span>共 <strong>{hiveTotal}</strong> 张 Hive 表 · 当前第 {hivePage} / {hiveTotalPages} 页</span>
              <div className="audit-pagination-controls da-browse-pager">
                <label className="audit-page-size">每页
                  <select className="select" value={hivePageSize} onChange={(e) => { setHivePageSize(Number(e.target.value)); setHivePage(1); }}>
                    <option value={10}>10 张</option>
                    <option value={20}>20 张</option>
                    <option value={50}>50 张</option>
                  </select>
                </label>
                <button className="btn sm ghost" disabled={hivePage <= 1} onClick={() => setHivePage(1)}>«</button>
                <button className="btn sm ghost" disabled={hivePage <= 1} onClick={() => setHivePage((p) => Math.max(1, p - 1))}><ChevronLeft /></button>
                <span className="da-browse-page-indicator">第 {hivePage} / {hiveTotalPages} 页</span>
                <button className="btn sm ghost" disabled={hivePage >= hiveTotalPages} onClick={() => setHivePage((p) => Math.min(hiveTotalPages, p + 1))}><ChevronRight /></button>
                <button className="btn sm ghost" disabled={hivePage >= hiveTotalPages} onClick={() => setHivePage(hiveTotalPages)}>»</button>
              </div>
            </div>
          </div>

          {hiveSelected && (
            <div className="hive-section hive-config">
              <div className="da-dataset-head">
                <strong>2. 分区与保留配置 · {hiveSchema}.{hiveSelected.name}</strong>
                <button className="btn sm ghost" onClick={() => { setHiveSelected(null); setHivePartInfo(null); }}>重新选择</button>
              </div>
              {hivePartLoading ? (
                <div className="da-muted hive-loading"><Loader2 className="spin" size={14} /> 正在读取分区信息…</div>
              ) : hivePartInfo && hivePartInfo.partition_columns.length > 0 ? (
                <>
                  <div className="form-row">
                    <div className="form-field" style={{ maxWidth: 190 }}><label>分区字段</label>
                      <select className="select" value={hivePartColumn} onChange={(e) => { setHivePartColumn(e.target.value); setHivePartFrom(''); setHivePartTo(''); }}>
                        {hivePartInfo.partition_columns.map((c) => <option key={c} value={c}>{c}</option>)}
                      </select>
                    </div>
                    <div className="form-field"><label>起始分区（含）</label>
                      <input className="input" list="hive-partition-values" value={hivePartFrom}
                        onChange={(e) => setHivePartFrom(e.target.value)} placeholder="如 2026-01-01，留空表示最早" />
                    </div>
                    <div className="form-field"><label>结束分区（含）</label>
                      <input className="input" list="hive-partition-values" value={hivePartTo}
                        onChange={(e) => setHivePartTo(e.target.value)} placeholder="如 2026-03-31，留空表示最新" />
                    </div>
                  </div>
                  <datalist id="hive-partition-values">
                    {Array.from(new Set((hivePartInfo.partitions || [])
                      .map((p) => p.values?.[hivePartColumn] || p.value || '')
                      .filter(Boolean))).slice(0, 200).map((v) => <option key={v} value={v} />)}
                  </datalist>
                  <div className="da-note">
                    检测到 <strong>{hivePartInfo.total}</strong> 个分区
                    {hivePartInfo.partitions?.length ? `（示例：${Array.from(new Set(hivePartInfo.partitions.map((p) => p.values?.[hivePartColumn] || p.value).filter(Boolean))).slice(0, 6).join('、')}）` : ''}。
                    起止范围均留空时整表迁移（覆盖 ClickHouse 同名表）；填写范围时仅抽取所选分区，并先替换 ClickHouse 对应分区，避免重复数据。
                  </div>
                </>
              ) : (
                <div className="da-note">该表没有分区字段，将整表离线迁移并覆盖 ClickHouse 同名表。</div>
              )}

              <div className="hive-retention">
                <div className="hive-section-title">数据保留分区范围与数量（导入后自动清理 ClickHouse 历史分区）</div>
                <div className="form-row">
                  <div className="form-field" style={{ maxWidth: 190 }}><label>保留最近 N 个分区</label>
                    <input className="input" type="number" min={0} value={retentionCount}
                      onChange={(e) => setRetentionCount(e.target.value)} />
                    <span className="hive-hint">0 表示不按数量清理</span>
                  </div>
                  <div className="form-field"><label>保留分区起始（可选）</label>
                    <input className="input" value={retentionFrom} onChange={(e) => setRetentionFrom(e.target.value)}
                      placeholder="如 2026-01-01" />
                  </div>
                  <div className="form-field"><label>保留分区结束（可选）</label>
                    <input className="input" value={retentionTo} onChange={(e) => setRetentionTo(e.target.value)}
                      placeholder="如 2026-03-31" />
                  </div>
                </div>
                <div className="da-note">
                  超出保留范围（早于起始或晚于结束）或超过最近 N 个分区上限的历史分区，会在导入完成后自动从 ClickHouse 删除；可单独或组合设置，全部留空 / 0 表示保留全部已导入分区。
                </div>
              </div>

              <div className="inline-controls hive-submit">
                <button className="btn primary" disabled={startingImport} onClick={() => void startHiveImport()}>
                  {startingImport ? <Loader2 size={14} className="spin" /> : <Play size={14} />}
                  {startingImport ? '提交中…' : '开始离线导入'}
                </button>
                <span className="hive-hint">提交后可在下方查看进度；导入完成即可在「创建数据集」中生成数据表</span>
              </div>
            </div>
          )}

          <div className="hive-section hive-jobs">
            <div className="da-dataset-head">
              <strong>导入任务</strong>
              <div className="inline-controls">
                {hiveHasActiveJob && <span className="hive-hint"><Loader2 size={12} className="spin" /> 有任务执行中，自动刷新进度</span>}
                <button className="btn sm ghost" onClick={() => void hiveJobsQuery.refetch()}><RefreshCw /> 刷新</button>
              </div>
            </div>
            {!hiveJobs.length && <div className="da-empty-mini">暂无离线导入任务</div>}
            {hiveJobs.map((job) => {
              const t = job.summary?.tables?.[0];
              const names = job.config.tables.map((x) => `${x.schema ? `${x.schema}.` : ''}${x.name}`).join('、');
              return (
                <div className="hive-job" key={job.id}>
                  <div className="hive-job-head">
                    <strong>{names}</strong>
                    <Badge status={job.status} />
                    <span className="hive-hint">{formatTime(job.created_at)}</span>
                    <span className="hive-job-pct">{job.progress}%</span>
                  </div>
                  <div className="hive-progress"><div className="hive-progress-bar" style={{ width: `${Math.max(0, Math.min(100, job.progress))}%` }} /></div>
                  <div className="hive-job-meta">
                    {job.status === 'queued' && <span>排队等待后台 Worker 执行…</span>}
                    {job.status === 'running' && <span>正在分批写入 ClickHouse，已导入 {formatNumber(job.imported_rows)} 行…</span>}
                    {job.status === 'succeeded' && (
                      <span>
                        已完成 · 写入 <strong>{formatNumber(t?.rows ?? job.imported_rows)}</strong> 行
                        {t?.ch_table ? ` · ClickHouse ${t.ch_database}.${t.ch_table}` : ''}
                        {t ? ` · 当前 ${t.partitions} 个分区` : ''}
                        {(t?.dropped_partitions?.length || 0) > 0 ? ` · 清理历史分区 ${t!.dropped_partitions.length} 个` : ''}
                        {t?.full_refresh ? ' · 整表覆盖' : ' · 分区替换'}
                      </span>
                    )}
                    {job.status === 'failed' && <span className="hive-job-error"><AlertCircle size={13} /> {job.error_message || '导入失败'}</span>}
                  </div>
                </div>
              );
            })}
          </div>
        </Modal>
      )}

      {datasetModal && (
        <Modal title="创建数据集" wide onClose={() => setDatasetModal(false)}
          footer={<>
            <button className="btn" onClick={() => setDatasetModal(false)}>取消</button>
            <button className="btn primary" disabled={loadingTables || browsing ||
              (!isFileLikeSource(datasetSource) && !checkedTables.size)}
              onClick={() => void loadSelectedTables()}>
              {loadingTables ? '创建中…' : '创建数据集'}
            </button>
          </>}>
          <div className="da-note" style={{ marginBottom: 16 }}>
            <Table2 size={14} /> 选择一个只读数据源：上传文件（ClickHouse）直接生成数据表；数据库直连则拉取源库表清单后勾选生成数据表（仅建表模型，不改动源库）；Hive 数仓仅列出已离线迁移至 ClickHouse 的表
          </div>
          <div className="form-field"><label>选择数据源</label>
            <select className="select" value={datasetSourceId || ''}
              onChange={(e) => {
                setDatasetSourceId(e.target.value);
                setCheckedTables(new Set());
                setCheckedTableRefs({});
                setTableKeyword('');
                setBrowseKeyword('');
                setBrowsePage(1);
                setBrowseTotal(0);
              }}>
              {sources.filter((s) => !s.virtual).map((s) => (
                <option key={s.id} value={s.id}>{s.name} · {sourceTypeLabel[s.db_type] || s.db_type}</option>
              ))}
            </select>
          </div>
          {datasetSource && isFileLikeSource(datasetSource) && (
            <div className="da-dataset-file">
              <FileSpreadsheet size={18} />
              <div>
                <strong>{datasetSource.name}</strong>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                  已导入 ClickHouse · {Number(datasetSource.meta_json?.rows || 0)} 行 × {Number(datasetSource.meta_json?.columns || 0)} 列 · 将生成 1 张数据表
                </div>
              </div>
            </div>
          )}
          {datasetSource && !isFileLikeSource(datasetSource) && (
            <>
              <div className="da-dataset-head">
                <strong>拉取数据表列表 · {datasetSource.name}</strong>
                <div className="inline-controls">
                  <div className="audit-search"><Search size={14} />
                    <input className="input" value={tableKeyword} placeholder="搜索表名或注释"
                      onChange={(e) => setTableKeyword(e.target.value)}
                      onKeyDown={(e) => { if (e.key === 'Enter' && datasetSource) void browseSourceTables(datasetSource.id, tableKeyword); }} />
                  </div>
                  <button className="btn sm ghost" disabled={browsing} onClick={() => void browseSourceTables(datasetSource.id, tableKeyword)}>
                    <RefreshCw /> 拉取
                  </button>
                </div>
              </div>
              <StateView loading={browsing} empty={!browseTables.length}
                emptyText={datasetSource.db_type === 'hive'
                  ? '该 Hive 数据源尚未完成离线迁移，请先在数据源列表点击「导入」将表/分区迁移至 ClickHouse'
                  : '未找到可访问的库表'}>
                <div className="table-wrap"><table>
                  <thead><tr>
                    <th style={{ width: 36 }} />
                    <th>数据表名称</th><th>数据描述（源注释）</th><th style={{ width: 90 }}>字段数</th><th style={{ width: 100 }}>状态</th>
                  </tr></thead>
                  <tbody>{browseTables.map((t) => (
                    <tr key={t.full_name} className={t.loaded ? 'da-row-loaded' : ''}>
                      <td><input type="checkbox" disabled={t.loaded} checked={checkedTables.has(t.full_name) || Boolean(t.loaded)}
                        onChange={(e) => {
                          const on = e.target.checked;
                          setCheckedTables((prev) => {
                            const next = new Set(prev);
                            if (on) next.add(t.full_name); else next.delete(t.full_name);
                            return next;
                          });
                          setCheckedTableRefs((prev) => {
                            const next = { ...prev };
                            if (on) next[t.full_name] = { schema: t.schema, name: t.name };
                            else delete next[t.full_name];
                            return next;
                          });
                        }} /></td>
                      <td className="mono">
                        <button type="button" className="da-table-link" title="点击在当前页弹窗只读查看该表数据"
                          onClick={(e) => { e.stopPropagation(); previewSourceTable(t); }}>{t.full_name}</button>
                      </td>
                      <td style={{ color: 'var(--text-secondary)' }}>{t.comment || <span className="da-muted">无源注释，创建后可编辑数据描述</span>}</td>
                      <td>{t.columns || '—'}</td>
                      <td>{t.loaded ? <span className="badge success">已创建</span> : <span className="badge">待创建</span>}</td>
                    </tr>
                  ))}</tbody>
                </table></div>
              </StateView>
              <div className="da-browse-foot">
                <span>已勾选 <strong>{checkedTables.size}</strong> 张表 · 共 <strong>{browseTotal}</strong> 张表 · 表名与数据描述将用于模型判断是否采用该表数据</span>
                <div className="audit-pagination-controls da-browse-pager">
                  <label className="audit-page-size">每页
                    <select className="select" value={browsePageSize} disabled={browsing}
                      onChange={(e) => {
                        const size = Number(e.target.value);
                        setBrowsePageSize(size);
                        if (datasetSource) void fetchBrowseTables(datasetSource.id, browseKeyword, 1, size);
                      }}>
                      <option value={10}>10 张</option>
                      <option value={20}>20 张</option>
                      <option value={50}>50 张</option>
                    </select>
                  </label>
                  <button className="btn sm ghost" disabled={browsing || browsePage <= 1} title="首页"
                    onClick={() => { if (datasetSource) void fetchBrowseTables(datasetSource.id, browseKeyword, 1, browsePageSize); }}>«</button>
                  <button className="btn sm ghost" disabled={browsing || browsePage <= 1} title="上一页"
                    onClick={() => { if (datasetSource) void fetchBrowseTables(datasetSource.id, browseKeyword, browsePage - 1, browsePageSize); }}>
                    <ChevronLeft />
                  </button>
                  <span className="da-browse-page-indicator">第 {browsePage} / {browseTotalPages} 页</span>
                  <button className="btn sm ghost" disabled={browsing || browsePage >= browseTotalPages} title="下一页"
                    onClick={() => { if (datasetSource) void fetchBrowseTables(datasetSource.id, browseKeyword, browsePage + 1, browsePageSize); }}>
                    <ChevronRight />
                  </button>
                  <button className="btn sm ghost" disabled={browsing || browsePage >= browseTotalPages} title="末页"
                    onClick={() => { if (datasetSource) void fetchBrowseTables(datasetSource.id, browseKeyword, browseTotalPages, browsePageSize); }}>»</button>
                </div>
              </div>
            </>
          )}
          {!datasetSource && <div className="da-empty-mini">请先新建数据源（本地文件或数据库）</div>}
        </Modal>
      )}

      {editingModel && (
        <Modal title="编辑数据表" onClose={() => setEditingModel(null)}
          footer={<>
            <button className="btn" onClick={() => setEditingModel(null)}>取消</button>
            <button className="btn primary" onClick={() => void saveModelSettings()}>保存</button>
          </>}>
          <div className="form-field"><label>数据表名称</label>
            <input className="input" value={modelForm.display_name}
              onChange={(e) => setModelForm({ ...modelForm, display_name: e.target.value })} />
          </div>
          <div className="form-field"><label>数据描述（模型据此判断是否需要采用该表数据）</label>
            <textarea className="textarea" style={{ minHeight: 100 }} value={modelForm.description}
              onChange={(e) => setModelForm({ ...modelForm, description: e.target.value })}
              placeholder="例如：2026 年各渠道销售订单明细，含订单金额、支付状态与下单日期，用于销售统计与渠道分析" />
          </div>
          <div className="alert">数据描述会随表模型注入 Agent 上下文；请写明该表覆盖的业务范围与适用场景，帮助模型准确选型。</div>
        </Modal>
      )}

      {fieldModel && (
        <Modal title={`字段中文词典 · ${fieldModel.display_name || fieldModel.name}`} wide
          onClose={() => setFieldModel(null)}
          footer={<>
            <button className="btn" onClick={() => setFieldModel(null)}>取消</button>
            <button className="btn primary" disabled={savingFields} onClick={() => void saveFieldLabels()}>
              <Check /> {savingFields ? '保存中…' : '保存字段中文'}
            </button>
          </>}>
          {renderFieldContent(fieldModel)}
        </Modal>
      )}

      {previewModel && (
        <Modal title={`数据表内容 · ${previewModel.display_name || previewModel.name}`} wide className="da-preview-modal"
          onClose={() => setPreviewModel(null)}
          footer={<div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', width: '100%' }}>
            <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
              <ShieldCheck size={12} /> 当前页只读弹窗 · 最多展示 1000 行，支持筛选与翻页，不会修改源库数据
            </span>
            <button className="btn" onClick={() => setPreviewModel(null)}>关闭</button>
          </div>}>
          <div className="da-note" style={{ marginBottom: 12 }}>
            <Table2 size={14} /> {previewModel.source_name || '本地文件'} · {previewModel.rows ?? '—'} 行 × {previewModel.fields?.length || 0} 列
            {previewModel.description && <> · {previewModel.description}</>}
          </div>
          <div className="da-preview-filters">
            <div className="da-preview-filters-head">
              <strong><Filter size={13} /> 筛选条件</strong>
              <div className="inline-controls">
                <button className="btn sm ghost" disabled={previewDraftConditions.length >= 10}
                  onClick={() => setPreviewDraftConditions((prev) => [...prev, {
                    field: (previewModel.fields || [''])[0] || '',
                    op: 'like', value: '',
                  }])}><Plus size={12} /> 添加条件</button>
                <button className="btn sm primary" onClick={() => {
                  setPreviewConditions(previewDraftConditions.filter((c) => c.field && c.value !== ''));
                  setPreviewPage(1);
                }}>查询</button>
                <button className="btn sm ghost" onClick={() => {
                  setPreviewDraftConditions([]);
                  setPreviewConditions([]);
                  setPreviewPage(1);
                }}>重置</button>
              </div>
            </div>
            {previewDraftConditions.length > 0 && (
              <div className="da-preview-filter-rows">
                {previewDraftConditions.map((cond, idx) => (
                  <div className="da-preview-filter-row" key={idx}>
                    <select className="select da-input" value={cond.field}
                      onChange={(e) => setPreviewDraftConditions((prev) => prev.map((c, i) =>
                        i === idx ? { ...c, field: e.target.value } : c))}>
                      {(previewModel.fields || []).map((f) => (
                        <option key={f} value={f}>{previewModel.field_meta?.find((m) => m.name === f)?.label_zh
                          ? `${previewModel.field_meta?.find((m) => m.name === f)?.label_zh}（${f}）` : f}</option>
                      ))}
                    </select>
                    <select className="select da-input" value={cond.op}
                      onChange={(e) => setPreviewDraftConditions((prev) => prev.map((c, i) =>
                        i === idx ? { ...c, op: e.target.value as QueryCondition['op'] } : c))}>
                      <option value="like">包含</option><option value="eq">等于</option><option value="neq">不等于</option>
                      <option value="gt">大于</option><option value="gte">大于等于</option>
                      <option value="lt">小于</option><option value="lte">小于等于</option>
                    </select>
                    <input className="input da-input" value={cond.value} placeholder="输入筛选值"
                      onChange={(e) => setPreviewDraftConditions((prev) => prev.map((c, i) =>
                        i === idx ? { ...c, value: e.target.value } : c))}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          setPreviewConditions(previewDraftConditions.filter((c) => c.field && c.value !== ''));
                          setPreviewPage(1);
                        }
                      }} />
                    <button className="btn sm ghost" title="移除条件"
                      onClick={() => setPreviewDraftConditions((prev) => prev.filter((_, i) => i !== idx))}><X size={12} /></button>
                  </div>
                ))}
              </div>
            )}
          </div>
          <StateView loading={previewData.isLoading} error={previewData.error}
            empty={!(previewData.data?.rows?.length)}
            emptyText="没有符合条件的数据">
            {(() => {
              const d = previewData.data;
              if (!d) return null;
              return <>
                <div className="da-preview-meta">
                  显示 {d.rows.length} 行 · 共 {d.truncated ? `${d.raw_total} 行（最多展示前 ${d.max_rows} 行）` : `${d.total} 行`}
                  {' · '}第 {d.page}/{d.total_pages} 页
                </div>
                <div className="table-wrap"><table>
                  <thead><tr>{d.columns.map((c) => (
                    <th key={c} title={c}>
                      <div>{d.field_labels[c] || c}</div>
                      {d.field_labels[c] && <div className="mono" style={{ fontSize: 10, color: 'var(--text-secondary)', fontWeight: 400 }}>{c}</div>}
                    </th>
                  ))}</tr></thead>
                  <tbody>{d.rows.map((row, idx) => (
                    <tr key={idx}>{d.columns.map((c) => {
                      const val = row[c];
                      const text = val === null || val === undefined ? '' : typeof val === 'object' ? JSON.stringify(val) : String(val);
                      return <td key={c} title={text}>{text}</td>;
                    })}</tr>
                  ))}</tbody>
                </table></div>
                <div className="da-preview-pager">
                  <button className="btn sm" disabled={d.page <= 1} onClick={() => setPreviewPage((p) => Math.max(1, p - 1))}>
                    <ChevronLeft size={13} /> 上一页
                  </button>
                  <span>第 {d.page} / {d.total_pages} 页（每页 {d.page_size} 行）</span>
                  <button className="btn sm" disabled={d.page >= d.total_pages} onClick={() => setPreviewPage((p) => Math.min(d.total_pages, p + 1))}>
                    下一页 <ChevronRight size={13} />
                  </button>
                </div>
              </>;
            })()}
          </StateView>
        </Modal>
      )}
    </div>
  );
}
