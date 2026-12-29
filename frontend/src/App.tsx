import { useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import { ensureAuthenticated, get, post, setAccessToken } from './api/client';
import type { Me } from './api/types';
import { Layout } from './components/Layout';
import { ToastProvider } from './components/ui';
import { AdminPage } from './pages/Admin';
import { AgentChatPage } from './pages/AgentChat';
import { AgentSettingsPage } from './pages/AgentSettings';
import { AgentsPage } from './pages/Agents';
import { CapabilitiesPage } from './pages/Capabilities';
import { DashboardPage } from './pages/Dashboard';
import { DeveloperPage } from './pages/Developer';
import { KnowledgePage } from './pages/Knowledge';
import { LoginPage } from './pages/Login';
import { ModelsPage } from './pages/Models';
import { SharedReportPage } from './pages/SharedReportPage';

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
});

function AppRoutes() {
  const [ready, setReady] = useState(false);
  const [authed, setAuthed] = useState(false);
  const me = useQuery({
    queryKey: ['me'],
    queryFn: () => get<Me>('/api/v1/auth/me'),
    enabled: authed,
    retry: false,
  });

  useEffect(() => {
    ensureAuthenticated().then((ok) => {
      setAuthed(ok);
      setReady(true);
    });
  }, []);

  useEffect(() => {
    if (authed && me.isError) {
      setAccessToken(null);
      setAuthed(false);
    }
  }, [authed, me.isError]);

  if (!ready) return <div className="state-box">正在连接 AIPostway…</div>;

  async function handleLogin() {
    // 先拉取并缓存当前用户信息，确保守卫在跳转时已有 me.data，避免被重定向回登录页
    await queryClient.fetchQuery({ queryKey: ['me'], queryFn: () => get<Me>('/api/v1/auth/me') });
    setAuthed(true);
  }

  async function handleLogout() {
    try {
      await post('/api/v1/auth/logout');
    } catch {
      /* 服务端会话已失效时仍清理本地状态 */
    }
    setAccessToken(null);
    setAuthed(false);
    queryClient.clear();
  }

  const protectedElement = !authed ? (
    <Navigate to="/login" replace />
  ) : me.isLoading ? (
    <div className="state-box">正在加载用户信息…</div>
  ) : me.data ? (
    <Layout user={{ display_name: me.data.display_name, email: me.data.email }} onLogout={handleLogout} />
  ) : (
    <Navigate to="/login" replace />
  );

  return (
    <Routes>
      <Route path="/login" element={<LoginPage onLogin={handleLogin} />} />
      <Route path="/share/:token" element={<SharedReportPage />} />
      <Route element={protectedElement}>
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/models" element={<ModelsPage />} />
        <Route path="/gateway" element={<Navigate to="/models" replace />} />
        <Route path="/agents" element={<AgentsPage />} />
        <Route path="/agents/:agentId" element={<AgentChatPage />} />
        <Route path="/agents/:agentId/settings" element={<AgentSettingsPage />} />
        <Route path="/capabilities" element={<CapabilitiesPage />} />
        <Route path="/knowledge" element={<KnowledgePage />} />
        <Route path="/developer" element={<DeveloperPage />} />
        <Route path="/admin" element={<AdminPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}
