import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  Bot,
  Database,
  Gauge,
  KeyRound,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  Plug,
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
    items: [{ to: '/models', label: '模型配置', icon: Sliders }],
  },
  {
    label: '智能体',
    items: [{ to: '/agents', label: 'Agents', icon: Bot }],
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
  '/agents': 'Agents',
  '/capabilities': 'MCP 与 Skill',
  '/knowledge': '企业知识库',
  '/developer': 'API 与 CLI',
  '/admin': '用户·角色·组织',
};

function titleFor(pathname: string) {
  if (/^\/agents\/[^/]+\/settings$/.test(pathname)) return 'Agent 设置';
  if (/^\/agents\/[^/]+$/.test(pathname)) return 'Agent 对话';
  return TITLES[pathname] || 'AIPostway';
}

const COLLAPSE_KEY = 'aipostway.sidebar.collapsed';

export function Layout({ user, onLogout }: { user: { display_name: string; email: string }; onLogout: () => void }) {
  const loc = useLocation();
  const navigate = useNavigate();
  const toast = useToast();
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem(COLLAPSE_KEY) === '1';
    } catch {
      return false;
    }
  });

  useEffect(() => {
    try {
      localStorage.setItem(COLLAPSE_KEY, collapsed ? '1' : '0');
    } catch {
      /* 忽略隐私模式存储限制 */
    }
  }, [collapsed]);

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

  const isChatPage = /^\/agents\/[^/]+$/.test(loc.pathname);

  return (
    <div className={`app-shell ${collapsed ? 'sidebar-collapsed' : ''}${isChatPage ? ' is-chat-route' : ''}`}>
      <aside className="sidebar" aria-label="主导航">
        <div className={`brand-row ${collapsed ? 'centered' : ''}`}>
          <div className="brand-mark">A</div>
          {!collapsed && <div className="brand-name">AIPostway</div>}
          <button
            type="button"
            className="sidebar-toggle"
            title={collapsed ? '展开左侧导航' : '缩进为图标导航（宽屏内容）'}
            aria-label={collapsed ? '展开左侧导航' : '缩进为图标导航'}
            onClick={() => setCollapsed((v) => !v)}
          >
            {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
          </button>
        </div>
        {NAV_GROUPS.map((g) => (
          <div key={g.label}>
            {!collapsed && <div className="nav-group-label">{g.label}</div>}
            {collapsed && <div className="nav-rail-divider" />}
            {g.items.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                title={label}
                className={({ isActive }) => `nav-item ${isActive ? 'active' : ''} ${collapsed ? 'icon-only' : ''}`}
              >
                <Icon />
                {!collapsed && <span>{label}</span>}
              </NavLink>
            ))}
          </div>
        ))}
        <div className={`sidebar-footer ${collapsed ? 'centered' : ''}`}>
          <div className="avatar" title={user.display_name}>{user.display_name.slice(0, 1) || 'A'}</div>
          {!collapsed && (
            <div style={{ minWidth: 0 }}>
              <div style={{ color: '#E6ECF7', fontWeight: 600 }}>{user.display_name}</div>
              <div style={{ fontSize: 11, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                科技集团 · 生产环境
              </div>
            </div>
          )}
        </div>
      </aside>
      <div className="main-column">
        <header className="topbar">
          <div>
            <div className="topbar-title">{titleFor(loc.pathname)}</div>
          </div>
          <div className="topbar-right">
            <span className="env-pill">网关运行中</span>
            <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{user.email}</span>
            <button className="btn sm" onClick={handleLogout} title="退出登录">
              <LogOut /> 退出
            </button>
          </div>
        </header>
        <main className={`page-content${isChatPage ? ' is-chat' : ''}`}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}

export function isAuthenticated() {
  return Boolean(getAccessToken());
}
