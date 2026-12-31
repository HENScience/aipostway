import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Pencil, Trash2 } from 'lucide-react';
import { del, get, patch } from '../api/client';
import type { GrantItem, Me, Organization, RoleItem, UserItem } from '../api/types';
import { Badge, Card, Modal, StateView, useToast } from '../components/ui';

const ALL_PERMISSIONS = [
  'model:read', 'model:configure', 'gateway:call', 'agent:read', 'agent:create',
  'agent:run', 'audit:read', 'stats:read', 'capability:read', 'capability:manage',
  'knowledge:read', 'knowledge:manage', 'apikey:manage', 'admin:manage',
];

type Kind = 'org' | 'user' | 'role' | 'grant';

function Actions({ children }: { children: React.ReactNode }) {
  return <div style={{ display: 'flex', gap: 6, justifyContent: 'flex-end' }}>{children}</div>;
}

export function AdminPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const [tab, setTab] = useState<'orgs' | 'users' | 'roles' | 'grants'>('orgs');
  const me = useQuery({ queryKey: ['me'], queryFn: () => get<Me>('/api/v1/auth/me') });
  const orgs = useQuery({ queryKey: ['orgs'], queryFn: () => get<Organization[]>('/api/v1/admin/orgs') });
  const users = useQuery({ queryKey: ['users'], queryFn: () => get<UserItem[]>('/api/v1/admin/users') });
  const roles = useQuery({ queryKey: ['roles'], queryFn: () => get<RoleItem[]>('/api/v1/admin/roles') });
  const grants = useQuery({ queryKey: ['grants'], queryFn: () => get<GrantItem[]>('/api/v1/admin/grants') });

  const [editing, setEditing] = useState<{ kind: Kind; id: string } | null>(null);
  const [form, setForm] = useState<Record<string, string>>({});
  const [selectedPerms, setSelectedPerms] = useState<string[]>([]);

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['orgs'] });
    qc.invalidateQueries({ queryKey: ['users'] });
    qc.invalidateQueries({ queryKey: ['roles'] });
    qc.invalidateQueries({ queryKey: ['grants'] });
  };

  const save = useMutation({
    mutationFn: async () => {
      if (!editing) return;
      const { kind, id } = editing;
      if (kind === 'org') {
        return patch(`/api/v1/admin/orgs/${id}`, {
          name: form.name,
          code: form.code,
          status: form.status,
          token_quota_daily: Number(form.token_quota_daily || 1000000),
        });
      }
      if (kind === 'user') {
        const body: Record<string, string> = {
          display_name: form.display_name,
          email: form.email,
          status: form.status,
          org_id: form.org_id,
          role_code: form.role_code,
        };
        if (form.password) body.password = form.password;
        return patch(`/api/v1/admin/users/${id}`, body);
      }
      if (kind === 'role') {
        return patch(`/api/v1/admin/roles/${id}`, { name: form.name, permissions: selectedPerms });
      }
      return patch(`/api/v1/admin/grants/${id}`, {
        resource_type: form.resource_type,
        resource_id: form.resource_id,
        principal_type: form.principal_type,
        principal_id: form.principal_id,
        level: form.level,
      });
    },
    onSuccess: () => {
      setEditing(null);
      setForm({});
      setSelectedPerms([]);
      refresh();
      toast('修改已保存', 'success');
    },
    onError: (e: Error) => toast(e.message, 'error'),
  });

  const remove = useMutation({
    mutationFn: ({ kind, id }: { kind: Kind; id: string }) => del(`/api/v1/admin/${kind}s/${id}`),
    onSuccess: () => {
      refresh();
      toast('已删除', 'success');
    },
    onError: (e: Error) => toast(e.message, 'error'),
  });

  function openEdit(kind: Kind, item: Organization | UserItem | RoleItem | GrantItem) {
    setEditing({ kind, id: item.id });
    setSelectedPerms([]);
    if (kind === 'org') {
      const o = item as Organization;
      setForm({
        name: o.name, code: o.code, status: o.status,
        token_quota_daily: String(o.token_quota_daily),
      });
    } else if (kind === 'user') {
      const u = item as UserItem;
      setForm({
        display_name: u.display_name, email: u.email, status: u.status,
        org_id: u.org_id, role_code: u.role_code, password: '',
      });
    } else if (kind === 'role') {
      const r = item as RoleItem;
      setForm({ name: r.name, code: r.code });
      setSelectedPerms(r.permissions || []);
    } else {
      const g = item as GrantItem;
      setForm({
        resource_type: g.resource_type, resource_id: g.resource_id,
        principal_type: g.principal_type, principal_id: g.principal_id, level: g.level,
      });
    }
  }

  function confirmDelete(kind: Kind, id: string, label: string) {
    if (!window.confirm(`确认删除「${label}」？此操作不可撤销。`)) return;
    remove.mutate({ kind, id });
  }

  const orgName = (id: string) => (orgs.data || []).find((o) => o.id === id)?.name || id.slice(0, 8);
  const defaultRoleCode = roles.data?.find((r) => r.code === 'analyst')?.code || roles.data?.[0]?.code || '';
  const roleUsedIds = new Set(
    (users.data || []).map((u) => u.role_code).filter(Boolean)
  );

  const editTitle = editing
    ? { org: '编辑组织 / 部门', user: '编辑用户', role: '编辑角色权限', grant: '编辑资源授权' }[editing.kind]
    : '';

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">用户、角色与组织授权</h1>
          <p className="page-desc">统一管理组织、用户、角色权限点与资源级授权（支持编辑与删除）</p>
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
                <thead><tr><th>组织名称</th><th>编码</th><th>每日配额 (Token)</th><th>状态</th><th style={{ textAlign: 'right' }}>操作</th></tr></thead>
                <tbody>
                  {(orgs.data || []).map((o) => (
                    <tr key={o.id}>
                      <td><strong>{o.name}</strong></td>
                      <td className="mono">{o.code}</td>
                      <td>{o.token_quota_daily.toLocaleString('zh-CN')}</td>
                      <td><Badge status={o.status} /></td>
                      <td>
                        <Actions>
                          <button className="btn ghost sm" onClick={() => openEdit('org', o)} title="编辑"><Pencil size={14} />编辑</button>
                          <button className="btn ghost sm" disabled={o.code === 'default' || remove.isPending}
                            title={o.code === 'default' ? '默认企业组织不可删除' : '删除'}
                            onClick={() => confirmDelete('org', o.id, o.name)}><Trash2 size={14} />删除</button>
                        </Actions>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </StateView>
        </Card>
      )}

      {tab === 'users' && (
        <Card title="用户管理" sub="密码经 PBKDF2-HMAC-SHA256 加盐哈希存储，留空则不修改密码">
          <StateView loading={users.isLoading} error={users.error} empty={!users.data?.length}>
            <div className="table-wrap">
              <table>
                <thead><tr><th>姓名</th><th>邮箱</th><th>组织</th><th>角色</th><th>状态</th><th style={{ textAlign: 'right' }}>操作</th></tr></thead>
                <tbody>
                  {(users.data || []).map((u) => (
                    <tr key={u.id}>
                      <td><strong>{u.display_name}</strong></td>
                      <td className="mono">{u.email}</td>
                      <td>{orgName(u.org_id)}</td>
                      <td><span className="badge brand">{u.role_code}</span></td>
                      <td><Badge status={u.status} /></td>
                      <td>
                        <Actions>
                          <button className="btn ghost sm" onClick={() => openEdit('user', u)} title="编辑"><Pencil size={14} />编辑</button>
                          <button className="btn ghost sm" disabled={me.data?.id === u.id || remove.isPending}
                            title={me.data?.id === u.id ? '不能删除当前登录账号' : '删除'}
                            onClick={() => confirmDelete('user', u.id, u.display_name)}><Trash2 size={14} />删除</button>
                        </Actions>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </StateView>
        </Card>
      )}

      {tab === 'roles' && (
        <Card title="角色权限矩阵" sub="可编辑角色名称与权限点；超级管理员角色不可编辑或删除，已分配用户的角色需先调整用户角色">
          <StateView loading={roles.isLoading} error={roles.error} empty={!roles.data?.length}>
            <div className="table-wrap">
              <table>
                <thead><tr><th>角色</th><th>编码</th><th>权限点</th><th>类型</th><th style={{ textAlign: 'right' }}>操作</th></tr></thead>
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
                      <td>
                        <Actions>
                          <button className="btn ghost sm" disabled={r.code === 'super_admin'} title={r.code === 'super_admin' ? '超级管理员角色不可修改' : '编辑'} onClick={() => openEdit('role', r)}><Pencil size={14} />编辑</button>
                          <button className="btn ghost sm" disabled={r.code === 'super_admin' || roleUsedIds.has(r.code) || remove.isPending}
                            title={r.code === 'super_admin' ? '超级管理员角色不可删除' : roleUsedIds.has(r.code) ? '该角色已分配给用户，请先修改用户角色' : '删除'}
                            onClick={() => confirmDelete('role', r.id, r.name)}><Trash2 size={14} />删除</button>
                        </Actions>
                      </td>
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
                <thead><tr><th>资源类型</th><th>资源 ID</th><th>授权主体</th><th>主体 ID</th><th>级别</th><th style={{ textAlign: 'right' }}>操作</th></tr></thead>
                <tbody>
                  {(grants.data || []).map((g) => (
                    <tr key={g.id}>
                      <td>{g.resource_type}</td>
                      <td className="mono">{g.resource_id.slice(0, 12)}</td>
                      <td>{g.principal_type}</td>
                      <td className="mono">{g.principal_id.slice(0, 12)}</td>
                      <td><span className="badge brand">{g.level}</span></td>
                      <td>
                        <Actions>
                          <button className="btn ghost sm" onClick={() => openEdit('grant', g)} title="编辑"><Pencil size={14} />编辑</button>
                          <button className="btn ghost sm" disabled={remove.isPending} title="删除"
                            onClick={() => confirmDelete('grant', g.id, `${g.resource_type} / ${g.resource_id.slice(0, 8)}`)}><Trash2 size={14} />删除</button>
                        </Actions>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </StateView>
        </Card>
      )}

      {editing && (
        <Modal
          title={editTitle}
          onClose={() => setEditing(null)}
          footer={<><button className="btn" onClick={() => setEditing(null)}>取消</button><button className="btn primary" disabled={save.isPending} onClick={() => save.mutate()}>保存修改</button></>}
        >
          {editing.kind === 'org' && (
            <>
              <div className="form-field"><label>组织名称</label><input className="input" value={form.name || ''} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
              <div className="form-field"><label>组织编码</label><input className="input" value={form.code || ''} onChange={(e) => setForm({ ...form, code: e.target.value })} /></div>
              <div className="form-field"><label>每日 Token 配额</label><input className="input" type="number" value={form.token_quota_daily || '1000000'} onChange={(e) => setForm({ ...form, token_quota_daily: e.target.value })} /></div>
              <div className="form-field"><label>状态</label><select className="select" value={form.status || 'active'} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                <option value="active">正常</option><option value="disabled">禁用</option>
              </select></div>
            </>
          )}
          {editing.kind === 'user' && (
            <>
              <div className="form-field"><label>姓名</label><input className="input" value={form.display_name || ''} onChange={(e) => setForm({ ...form, display_name: e.target.value })} /></div>
              <div className="form-field"><label>邮箱</label><input className="input" type="email" value={form.email || ''} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
              <div className="form-field"><label>重置密码（至少 8 位，留空不修改）</label><input className="input" type="password" value={form.password || ''} onChange={(e) => setForm({ ...form, password: e.target.value })} /></div>
              <div className="form-row">
                <div className="form-field"><label>所属组织</label><select className="select" value={form.org_id || ''} onChange={(e) => setForm({ ...form, org_id: e.target.value })}>
                  <option value="">请选择</option>
                  {(orgs.data || []).map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                </select></div>
                <div className="form-field"><label>角色</label><select className="select" value={form.role_code || defaultRoleCode} onChange={(e) => setForm({ ...form, role_code: e.target.value })}>
                  {(roles.data || []).map((r) => <option key={r.code} value={r.code}>{r.name} ({r.code})</option>)}
                </select></div>
              </div>
              <div className="form-field"><label>状态</label><select className="select" value={form.status || 'active'} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                <option value="active">正常</option><option value="disabled">禁用</option>
              </select></div>
            </>
          )}
          {editing.kind === 'role' && (
            <>
              <div className="form-row">
                <div className="form-field"><label>角色名称</label><input className="input" value={form.name || ''} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
                <div className="form-field"><label>角色编码（不可修改）</label><input className="input" value={form.code || ''} disabled /></div>
              </div>
              <div className="form-field">
                <label>权限点</label>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                  {ALL_PERMISSIONS.map((p) => (
                    <label key={p} style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 12, padding: '4px 8px', border: '1px solid var(--border)', borderRadius: 6 }}>
                      <input type="checkbox" checked={selectedPerms.includes(p) || selectedPerms.includes('*')} onChange={(e) => setSelectedPerms(e.target.checked ? [...selectedPerms, p] : selectedPerms.filter((x) => x !== p))} />
                      {p}
                    </label>
                  ))}
                </div>
              </div>
            </>
          )}
          {editing.kind === 'grant' && (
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
