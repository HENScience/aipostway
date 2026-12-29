import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity,
  Bot,
  Database,
  FileClock,
  Gauge,
  KeyRound,
  LogOut,
  Plug,
  Settings2,
  Sliders,
  Terminal,
} from 'lucide-react';
import { getAccessToken, post, setAccessToken } from '../api/client';
import { useToast } from './ui';

const NAV_GROUPS = [
  {
    label: '概览',
    items: [{ to: '/dashboard', label: '仪表盘', icon: Gauge }],
  },
  {
    label: '模型与网关',
    items: [
      { to: '/models', label: '模型配置', icon: Sliders },
      { to: '/gateway', label: '模型调用', icon: Activity },
    ],
  },
  {
    label: '智能体',
    items: [
      { to: '/agents/general', label: '通用 Agent', icon: Bot },
      { to: '/agents/custom', label: '自定义 Agent', icon: Settings2 },
      { to: '/audit', label: '任务审计', icon: FileClock },
    ],
  },
  {
    label: '数据与开放',
    items: [
      { to: '/capabilities', label: 'MCP 与 Skill', icon: Plug },
      { to: '/knowledge', label: '企业知识库', icon: Database },
      { to: '/developer', label: 'API 与 CLI', icon: Terminal },
    ],
  },
  {
    label: '系统管理',
    items: [{ to: '/admin', label: '用户·角色·组织', icon: KeyRound }],
  },
];

const TITLES: Record<string, string> = {
  '/dashboard': '仪表盘',
  '/models': '模型配置',
  '/gateway': '模型调用',
  '/agents/general': '通用 Agent',
  '/agents/custom': '自定义 Agent',
  '/audit': '任务审计',
  '/capabilities': 'MCP 与 Skill',
  '/knowledge': '企业知识库',
  '/developer': 'API 与 CLI',
  '/admin': '用户·角色·组织',
};

export function Layout({ user, onLogout }: { user: { display_name: string; email: string }; onLogout: () => void }) {
  const loc = useLocation();
  const navigate = useNavigate();
  const toast = useToast();

  async function handleLogout() {
    try {
      await post('/api/v1/auth/logout');
    } catch {
      /* 忽略网络错误，仍清理本地态 */
    }
    setAccessToken(null);
    onLogout();
    navigate('/login', { replace: true });
    toast('已退出登录', 'success');
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-row">
          <div className="brand-mark">A</div>
          <div className="brand-name">AIPostway</div>
        </div>
        {NAV_GROUPS.map((g) => (
          <div key={g.label}>
            <div className="nav-group-label">{g.label}</div>
            {g.items.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
              >
                <Icon />
                <span>{label}</span>
              </NavLink>
            ))}
          </div>
        ))}
        <div className="sidebar-footer">
          <div className="avatar">{user.display_name.slice(0, 1) || 'A'}</div>
          <div style={{ minWidth: 0 }}>
            <div style={{ color: '#E6ECF7', fontWeight: 600 }}>{user.display_name}</div>
            <div style={{ fontSize: 11, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              科技集团 · 生产环境
            </div>
          </div>
        </div>
      </aside>
      <div className="main-column">
        <header className="topbar">
          <div>
            <div className="topbar-title">{TITLES[loc.pathname] || 'AIPostway'}</div>
          </div>
          <div className="topbar-right">
            <span className="env-pill">网关运行中</span>
            <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{user.email}</span>
            <button className="btn sm" onClick={handleLogout} title="退出登录">
              <LogOut /> 退出
            </button>
          </div>
        </header>
        <main className="page-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

export function isAuthenticated() {
  return Boolean(getAccessToken());
}
