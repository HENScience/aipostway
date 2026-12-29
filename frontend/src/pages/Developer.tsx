import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Copy, ExternalLink, Plus } from 'lucide-react';
import { del, get, post } from '../api/client';
import type { ApiKeyItem } from '../api/types';
import { Badge, Card, Modal, StateView, formatTime, useToast } from '../components/ui';

const SCOPE_GROUPS = [
  {
    title: '模型与网关',
    items: [
      { code: 'gateway:call', label: '统一模型调用' },
      { code: 'model:read', label: '查看模型目录' },
      { code: 'model:configure', label: '配置厂商与模型' },
      { code: 'stats:read', label: '查看统计仪表盘' },
    ],
  },
  {
    title: 'Agent 与审计',
    items: [
      { code: 'agent:read', label: '查看 Agent' },
      { code: 'agent:run', label: '执行 Agent 任务' },
      { code: 'agent:create', label: '管理 Agent 配置' },
      { code: 'audit:read', label: '查询调用与任务审计' },
    ],
  },
  {
    title: '能力与知识库',
    items: [
      { code: 'capability:read', label: '查看 MCP / Skill' },
      { code: 'capability:manage', label: '管理 MCP / Skill' },
      { code: 'knowledge:read', label: '查看知识库' },
      { code: 'knowledge:manage', label: '管理知识库' },
    ],
  },
  {
    title: '系统管理',
    items: [
      { code: 'apikey:manage', label: '管理 API Key' },
      { code: 'admin:manage', label: '用户·角色·组织管理' },
    ],
  },
];

const ALL_SCOPES = SCOPE_GROUPS.flatMap((g) => g.items.map((i) => i.code));

const ENDPOINTS = [
  { method: 'POST', path: '/api/v1/gateway/chat/completions', desc: '统一模型调用（支持流式 SSE）', tag: '模型调用' },
  { method: 'POST', path: '/api/v1/agents/tasks', desc: '创建 Agent 异步任务', tag: 'Agent 运行' },
  { method: 'GET', path: '/api/v1/agents/tasks/{task_id}/stream', desc: 'SSE 流式推送阶段、推理与工具结果', tag: 'Agent 运行' },
  { method: 'GET', path: '/api/v1/audit/tasks?agent_id=...', desc: '按 Agent 查询历史任务审计', tag: '审计' },
  { method: 'GET', path: '/api/v1/audit/tasks/paged?agent_id=...&page=1', desc: '按日期倒序分页筛选审计任务', tag: '审计' },
  { method: 'GET', path: '/api/v1/audit/tasks/{task_id}', desc: '查询任务状态与步骤轨迹', tag: 'Agent 运行' },
  { method: 'GET', path: '/api/v1/audit/tasks/{task_id}/report', desc: '下载任务结果文档', tag: '审计' },
  { method: 'DELETE', path: '/api/v1/audit/tasks/{task_id}', desc: '删除审计任务及轨迹与报告', tag: '审计' },
  { method: 'POST', path: '/api/v1/audit/tasks/{task_id}/share', desc: '创建/获取报告公开只读分享链接', tag: '审计' },
  { method: 'GET', path: '/api/v1/share/{token}', desc: '免登录查看分享的 Markdown 报告', tag: '审计' },
  { method: 'POST', path: '/api/v1/agents/{agent_id}/resources/upload', desc: '上传并解析 Excel / CSV 数据文件', tag: 'Agent 运行' },
  { method: 'POST', path: '/api/v1/agents/{agent_id}/knowledge/upload', desc: '导入 PDF / MD 报告模板为 Agent 知识', tag: 'Agent 运行' },
  { method: 'GET', path: '/api/v1/stats/overview', desc: '查询仪表盘统计数据', tag: '统计' },
  { method: 'GET', path: '/api/v1/gateway/logs', desc: '查询模型调用日志', tag: '审计' },
];

const CLI_LINES = [
  'export AIPOSTWAY_BASE_URL=http://localhost:8080',
  'python cli/aipostway.py login --email admin@aipostway.com --password ******',
  'python cli/aipostway.py models',
  'python cli/aipostway.py chat -m <your_model> -p "你好"',
  'python cli/aipostway.py agent --id <agent_id> --input "分析上季度销售"',
  'python cli/aipostway.py task --id <task_id>',
  'python cli/aipostway.py audit',
];

export function DeveloperPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const keys = useQuery({ queryKey: ['api-keys'], queryFn: () => get<ApiKeyItem[]>('/api/v1/admin/api-keys') });
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: '', quota_daily: '100000', scopes: ['gateway:call', 'agent:run'] });
  const [rawKey, setRawKey] = useState<string | null>(null);
  const [lang, setLang] = useState<'curl' | 'python' | 'typescript'>('curl');

  const revoke = useMutation({
    mutationFn: (id: string) => del(`/api/v1/admin/api-keys/${id}`),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['api-keys'] }); toast('API Key 已吊销', 'success'); },
    onError: (e: Error) => toast(e.message, 'error'),
  });

  async function createKey() {
    try {
      const res = await post<ApiKeyItem>('/api/v1/admin/api-keys', {
        name: form.name,
        quota_daily: Number(form.quota_daily),
        scopes: form.scopes,
        expires_in_days: 90,
      });
      setRawKey(res.raw_key || null);
      setOpen(false);
      qc.invalidateQueries({ queryKey: ['api-keys'] });
      toast('API Key 已创建，请妥善保存明文', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  const examples: Record<typeof lang, string> = {
    curl: `curl -X POST http://localhost:8080/api/v1/gateway/chat/completions \\
  -H "Authorization: Bearer $AIPOSTWAY_API_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"model":"<your_model>","messages":[{"role":"user","content":"你好"}]}'`,
    python: `import httpx

resp = httpx.post(
    "http://localhost:8080/api/v1/gateway/chat/completions",
    headers={"Authorization": f"Bearer {api_key}"},
    json={"model": "<your_model>", "messages": [{"role": "user", "content": "你好"}]},
)
print(resp.json()["choices"][0]["message"]["content"])`,
    typescript: `const res = await fetch('/api/v1/gateway/chat/completions', {
  method: 'POST',
  headers: {
    'Authorization': \`Bearer \${apiKey}\`,
    'Content-Type': 'application/json',
  },
  body: JSON.stringify({
    model: '<your_model>',
    messages: [{ role: 'user', content: '你好' }],
  }),
});
const data = await res.json();
console.log(data.choices[0].message.content);`,
  };

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      toast('已复制到剪贴板', 'success');
    } catch {
      toast('复制失败，请手动选中复制', 'error');
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">API 与 CLI 接入</h1>
          <p className="page-desc">管理 API Key、查看 OpenAPI 文档与 CLI 快速开始</p>
        </div>
        <div className="head-actions">
          <a className="btn" href="/docs" target="_blank" rel="noreferrer"><ExternalLink /> OpenAPI /docs</a>
          <a className="btn" href="/redoc" target="_blank" rel="noreferrer"><ExternalLink /> ReDoc</a>
          <button className="btn primary" onClick={() => setOpen(true)}><Plus /> 创建 API Key</button>
        </div>
      </div>

      {rawKey && (
        <div className="alert warning">
          <strong>仅显示一次明文 Key，请立即复制保存：</strong>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 8 }}>
            <code className="mono" style={{ wordBreak: 'break-all' }}>{rawKey}</code>
            <button className="btn sm" onClick={() => copy(rawKey)}><Copy /> 复制</button>
            <button className="btn sm ghost" onClick={() => setRawKey(null)}>我已保存</button>
          </div>
        </div>
      )}

      <Card title="API Key（仅存哈希 · 仅显示一次明文）" sub="可作为 Bearer Token 调用统一网关与 Agent 能力" style={{ marginBottom: 16 }}>
        <StateView loading={keys.isLoading} error={keys.error} empty={!keys.data?.length} emptyText="暂无 API Key">
          <div className="table-wrap">
            <table>
              <thead><tr><th>名称</th><th>Key 前缀</th><th>授权范围</th><th>配额</th><th>到期时间</th><th>状态</th><th>操作</th></tr></thead>
              <tbody>
                {(keys.data || []).map((k) => (
                  <tr key={k.id}>
                    <td>{k.name}</td>
                    <td className="mono">{k.prefix}…</td>
                    <td>{(k.scopes || []).join(', ')}</td>
                    <td>{k.quota_daily.toLocaleString('zh-CN')}/日</td>
                    <td>{formatTime(k.expires_at)}</td>
                    <td><Badge status={k.status} /></td>
                    <td><button className="btn sm danger" disabled={k.status === 'revoked'} onClick={() => revoke.mutate(k.id)}>吊销</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </StateView>
      </Card>

      <div className="grid grid-2">
        <Card title="CLI 快速开始" sub="命令与凭证来自环境变量或 ~/.aipostway/config.json" actions={<button className="btn sm" onClick={() => copy(CLI_LINES.join('\n'))}><Copy /> 复制</button>}>
          <pre className="code-block">{CLI_LINES.join('\n')}</pre>
        </Card>
        <Card title="调用示例" sub="支持 curl / Python / TypeScript" actions={
          <div className="inline-controls">
            {(['curl', 'python', 'typescript'] as const).map((l) => (
              <button key={l} className={`btn sm ${lang === l ? 'primary' : ''}`} onClick={() => setLang(l)}>{l}</button>
            ))}
            <button className="btn sm" onClick={() => copy(examples[lang])}><Copy /></button>
          </div>
        }>
          <pre className="code-block">{examples[lang]}</pre>
        </Card>
      </div>

      <div style={{ marginTop: 16 }}>
        <Card title="OpenAPI 端点速览" sub="完整交互式文档见 /docs 与 /redoc">
          <div className="table-wrap">
            <table>
              <thead><tr><th>方法</th><th>路径</th><th>说明</th><th>分类</th></tr></thead>
              <tbody>
                {ENDPOINTS.map((e) => (
                  <tr key={e.path}>
                    <td><span className={`badge ${e.method === 'POST' ? 'brand' : 'success'}`}>{e.method}</span></td>
                    <td className="mono">{e.path}</td>
                    <td>{e.desc}</td>
                    <td>{e.tag}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      {open && (
        <Modal title="创建 API Key" onClose={() => setOpen(false)} footer={<><button className="btn" onClick={() => setOpen(false)}>取消</button><button className="btn primary" disabled={!form.scopes.length} onClick={createKey}>创建</button></>}>
          <div className="form-field"><label>名称</label><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="如 数据分析流水线" /></div>
          <div className="form-field"><label>每日配额 (Token)</label><input className="input" type="number" value={form.quota_daily} onChange={(e) => setForm({ ...form, quota_daily: e.target.value })} /></div>
          <div className="form-field">
            <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span>授权范围（勾选，已选 {form.scopes.length} 项）</span>
              <span className="inline-controls">
                <button type="button" className="btn sm ghost" onClick={() => setForm({ ...form, scopes: ALL_SCOPES })}>全选</button>
                <button type="button" className="btn sm ghost" onClick={() => setForm({ ...form, scopes: [] })}>清空</button>
              </span>
            </label>
            <div className="scope-groups">
              {SCOPE_GROUPS.map((group) => (
                <div className="scope-group" key={group.title}>
                  <div className="scope-group-title">{group.title}</div>
                  <div className="scope-options">
                    {group.items.map((item) => (
                      <label className="scope-option" key={item.code}>
                        <input type="checkbox" checked={form.scopes.includes(item.code)}
                          onChange={(e) => {
                            const next = e.target.checked
                              ? [...form.scopes, item.code]
                              : form.scopes.filter((s) => s !== item.code);
                            setForm({ ...form, scopes: ALL_SCOPES.filter((s) => next.includes(s)) });
                          }} />
                        <span>{item.label}</span>
                        <code className="mono">{item.code}</code>
                      </label>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}
