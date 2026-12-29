import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { get, post } from '../api/client';
import type { GrantItem, Organization, RoleItem, UserItem } from '../api/types';
import { Badge, Card, Modal, StateView, useToast } from '../components/ui';

const ALL_PERMISSIONS = [
  'model:read', 'model:configure', 'gateway:call', 'agent:read', 'agent:create',
  'agent:run', 'audit:read', 'stats:read', 'capability:read', 'capability:manage',
  'knowledge:read', 'knowledge:manage', 'apikey:manage', 'admin:manage',
];

export function AdminPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const [tab, setTab] = useState<'orgs' | 'users' | 'roles' | 'grants'>('orgs');
  const orgs = useQuery({ queryKey: ['orgs'], queryFn: () => get<Organization[]>('/api/v1/admin/orgs') });
  const users = useQuery({ queryKey: ['users'], queryFn: () => get<UserItem[]>('/api/v1/admin/users') });
  const roles = useQuery({ queryKey: ['roles'], queryFn: () => get<RoleItem[]>('/api/v1/admin/roles') });
  const grants = useQuery({ queryKey: ['grants'], queryFn: () => get<GrantItem[]>('/api/v1/admin/grants') });

  const [modal, setModal] = useState<'org' | 'user' | 'role' | 'grant' | null>(null);
  const [form, setForm] = useState<Record<string, string>>({});
  const [selectedPerms, setSelectedPerms] = useState<string[]>([]);

  const create = useMutation({
    mutationFn: async () => {
      if (modal === 'org') {
        return post('/api/v1/admin/orgs', { name: form.name, code: form.code, token_quota_daily: Number(form.token_quota_daily || 1000000) });
      }
      if (modal === 'user') {
        return post('/api/v1/admin/users', { email: form.email, display_name: form.display_name, password: form.password, org_id: form.org_id, role_code: form.role_code || 'analyst' });
      }
      if (modal === 'role') {
        return post('/api/v1/admin/roles', { code: form.code, name: form.name, permissions: selectedPerms });
      }
      return post('/api/v1/admin/grants', {
        resource_type: form.resource_type || 'agent',
        resource_id: form.resource_id,
        principal_type: form.principal_type || 'user',
        principal_id: form.principal_id,
        level: form.level || 'use',
      });
    },
    onSuccess: () => {
      setModal(null);
      setForm({});
      setSelectedPerms([]);
      qc.invalidateQueries({ queryKey: ['orgs'] });
      qc.invalidateQueries({ queryKey: ['users'] });
      qc.invalidateQueries({ queryKey: ['roles'] });
      qc.invalidateQueries({ queryKey: ['grants'] });
      toast('保存成功', 'success');
    },
    onError: (e: Error) => toast(e.message, 'error'),
  });

  function open(kind: typeof modal) {
    setModal(kind);
    setForm({});
    setSelectedPerms([]);
  }

  const orgName = (id: string) => (orgs.data || []).find((o) => o.id === id)?.name || id.slice(0, 8);

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">用户、角色与组织授权</h1>
          <p className="page-desc">统一管理组织、用户、角色权限点与资源级授权</p>
        </div>
        <div className="head-actions">
          <button className="btn primary" onClick={() => open(tab === 'orgs' ? 'org' : tab === 'users' ? 'user' : tab === 'roles' ? 'role' : 'grant')}>
            <Plus /> {tab === 'orgs' ? '新增组织' : tab === 'users' ? '新增用户' : tab === 'roles' ? '新增角色' : '新增授权'}
          </button>
        </div>
      </div>

      <div className="tabs">
        {([['orgs', '组织 / 部门'], ['users', '用户管理'], ['roles', '角色权限矩阵'], ['grants', '资源授权']] as const).map(([key, label]) => (
          <button key={key} className={`tab ${tab === key ? 'active' : ''}`} onClick={() => setTab(key)}>{label}</button>
        ))}
      </div>

      {tab === 'orgs' && (
        <Card title="组织 / 部门" sub="按组织隔离资源并配置每日 Token 配额">
          <StateView loading={orgs.isLoading} error={orgs.error} empty={!orgs.data?.length}>
            <div className="table-wrap">
              <table>
                <thead><tr><th>组织名称</th><th>编码</th><th>每日配额 (Token)</th><th>状态</th></tr></thead>
                <tbody>
                  {(orgs.data || []).map((o) => (
                    <tr key={o.id}>
                      <td><strong>{o.name}</strong></td>
                      <td className="mono">{o.code}</td>
                      <td>{o.token_quota_daily.toLocaleString('zh-CN')}</td>
                      <td><Badge status={o.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </StateView>
        </Card>
      )}

      {tab === 'users' && (
        <Card title="用户管理" sub="密码经 PBKDF2-HMAC-SHA256 加盐哈希存储">
          <StateView loading={users.isLoading} error={users.error} empty={!users.data?.length}>
            <div className="table-wrap">
              <table>
                <thead><tr><th>姓名</th><th>邮箱</th><th>组织</th><th>角色</th><th>状态</th></tr></thead>
                <tbody>
                  {(users.data || []).map((u) => (
                    <tr key={u.id}>
                      <td><strong>{u.display_name}</strong></td>
                      <td className="mono">{u.email}</td>
                      <td>{orgName(u.org_id)}</td>
                      <td><span className="badge brand">{u.role_code}</span></td>
                      <td><Badge status={u.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </StateView>
        </Card>
      )}

      {tab === 'roles' && (
        <Card title="角色权限矩阵" sub="内置角色不可删除，支持自定义角色与权限点勾选">
          <StateView loading={roles.isLoading} error={roles.error} empty={!roles.data?.length}>
            <div className="table-wrap">
              <table>
                <thead><tr><th>角色</th><th>编码</th><th>权限点</th><th>类型</th></tr></thead>
                <tbody>
                  {(roles.data || []).map((r) => (
                    <tr key={r.id}>
                      <td><strong>{r.name}</strong></td>
                      <td className="mono">{r.code}</td>
                      <td>
                        <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                          {(r.permissions || []).map((p) => <span className="badge" key={p}>{p}</span>)}
                        </div>
                      </td>
                      <td>{r.builtin ? <Badge text="内置" /> : <Badge text="自定义" />}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </StateView>
        </Card>
      )}

      {tab === 'grants' && (
        <Card title="资源授权" sub="对 Agent、知识库、MCP Server、Skill 配置主体与级别（使用/编辑/管理）">
          <StateView loading={grants.isLoading} error={grants.error} empty={!grants.data?.length} emptyText="暂无资源级授权">
            <div className="table-wrap">
              <table>
                <thead><tr><th>资源类型</th><th>资源 ID</th><th>授权主体</th><th>主体 ID</th><th>级别</th></tr></thead>
                <tbody>
                  {(grants.data || []).map((g) => (
                    <tr key={g.id}>
                      <td>{g.resource_type}</td>
                      <td className="mono">{g.resource_id.slice(0, 12)}</td>
                      <td>{g.principal_type}</td>
                      <td className="mono">{g.principal_id.slice(0, 12)}</td>
                      <td><span className="badge brand">{g.level}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </StateView>
        </Card>
      )}

      {modal && (
        <Modal
          title={modal === 'org' ? '新增组织' : modal === 'user' ? '新增用户' : modal === 'role' ? '新增角色' : '新增资源授权'}
          onClose={() => setModal(null)}
          footer={<><button className="btn" onClick={() => setModal(null)}>取消</button><button className="btn primary" disabled={create.isPending} onClick={() => create.mutate()}>保存</button></>}
        >
          {modal === 'org' && (
            <>
              <div className="form-field"><label>组织名称</label><input className="input" value={form.name || ''} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
              <div className="form-field"><label>组织编码</label><input className="input" value={form.code || ''} onChange={(e) => setForm({ ...form, code: e.target.value })} placeholder="rd-center" /></div>
              <div className="form-field"><label>每日 Token 配额</label><input className="input" type="number" value={form.token_quota_daily || '1000000'} onChange={(e) => setForm({ ...form, token_quota_daily: e.target.value })} /></div>
            </>
          )}
          {modal === 'user' && (
            <>
              <div className="form-field"><label>姓名</label><input className="input" value={form.display_name || ''} onChange={(e) => setForm({ ...form, display_name: e.target.value })} /></div>
              <div className="form-field"><label>邮箱</label><input className="input" type="email" value={form.email || ''} onChange={(e) => setForm({ ...form, email: e.target.value })} placeholder="user@company.com" /></div>
              <div className="form-field"><label>初始密码（至少 8 位）</label><input className="input" type="password" value={form.password || ''} onChange={(e) => setForm({ ...form, password: e.target.value })} /></div>
              <div className="form-row">
                <div className="form-field"><label>所属组织</label><select className="select" value={form.org_id || ''} onChange={(e) => setForm({ ...form, org_id: e.target.value })}>
                  <option value="">请选择</option>
                  {(orgs.data || []).map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                </select></div>
                <div className="form-field"><label>角色</label><select className="select" value={form.role_code || 'analyst'} onChange={(e) => setForm({ ...form, role_code: e.target.value })}>
                  {(roles.data?.length ? roles.data.map((r) => r.code) : ['analyst', 'developer', 'org_admin', 'viewer']).map((c) => <option key={c} value={c}>{c}</option>)}
                </select></div>
              </div>
            </>
          )}
          {modal === 'role' && (
            <>
              <div className="form-row">
                <div className="form-field"><label>角色编码</label><input className="input" value={form.code || ''} onChange={(e) => setForm({ ...form, code: e.target.value })} /></div>
                <div className="form-field"><label>角色名称</label><input className="input" value={form.name || ''} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
              </div>
              <div className="form-field">
                <label>权限点</label>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                  {ALL_PERMISSIONS.map((p) => (
                    <label key={p} style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 12, padding: '4px 8px', border: '1px solid var(--border)', borderRadius: 6 }}>
                      <input type="checkbox" checked={selectedPerms.includes(p)} onChange={(e) => setSelectedPerms(e.target.checked ? [...selectedPerms, p] : selectedPerms.filter((x) => x !== p))} />
                      {p}
                    </label>
                  ))}
                </div>
              </div>
            </>
          )}
          {modal === 'grant' && (
            <>
              <div className="form-row">
                <div className="form-field"><label>资源类型</label><select className="select" value={form.resource_type || 'agent'} onChange={(e) => setForm({ ...form, resource_type: e.target.value })}>
                  <option value="agent">agent</option><option value="knowledge">knowledge</option><option value="mcp">mcp</option><option value="skill">skill</option><option value="app">app</option>
                </select></div>
                <div className="form-field"><label>授权级别</label><select className="select" value={form.level || 'use'} onChange={(e) => setForm({ ...form, level: e.target.value })}>
                  <option value="use">使用</option><option value="edit">编辑</option><option value="admin">管理</option>
                </select></div>
              </div>
              <div className="form-field"><label>资源 ID</label><input className="input" value={form.resource_id || ''} onChange={(e) => setForm({ ...form, resource_id: e.target.value })} /></div>
              <div className="form-row">
                <div className="form-field"><label>主体类型</label><select className="select" value={form.principal_type || 'user'} onChange={(e) => setForm({ ...form, principal_type: e.target.value })}>
                  <option value="user">user</option><option value="role">role</option><option value="org">org</option>
                </select></div>
                <div className="form-field"><label>主体 ID</label><input className="input" value={form.principal_id || ''} onChange={(e) => setForm({ ...form, principal_id: e.target.value })} /></div>
              </div>
            </>
          )}
        </Modal>
      )}
    </>
  );
}
