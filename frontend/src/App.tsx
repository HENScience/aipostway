import { useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import { ensureAuthenticated, get } from './api/client';
import type { Me } from './api/types';
import { Layout } from './components/Layout';
import { ToastProvider } from './components/ui';
import { AdminPage } from './pages/Admin';
import { AuditPage } from './pages/Audit';
import { CapabilitiesPage } from './pages/Capabilities';
import { CustomAgentPage } from './pages/CustomAgent';
import { DashboardPage } from './pages/Dashboard';
import { DeveloperPage } from './pages/Developer';
import { GatewayPage } from './pages/GatewayPage';
import { GeneralAgentPage } from './pages/GeneralAgent';
import { KnowledgePage } from './pages/Knowledge';
import { LoginPage } from './pages/Login';
import { ModelsPage } from './pages/Models';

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

  if (!ready) return <div className="state-box">正在连接 AIPostway…</div>;

  return (
    <Routes>
      <Route path="/login" element={<LoginPage onLogin={() => setAuthed(true)} />} />
      <Route
        element={
          authed && me.data ? (
            <Layout user={{ display_name: me.data.display_name, email: me.data.email }} onLogout={() => { setAuthed(false); queryClient.clear(); }} />
          ) : (
            <Navigate to="/login" replace />
          )
        }
      >
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/models" element={<ModelsPage />} />
        <Route path="/gateway" element={<GatewayPage />} />
        <Route path="/agents/general" element={<GeneralAgentPage />} />
        <Route path="/agents/custom" element={<CustomAgentPage />} />
        <Route path="/audit" element={<AuditPage />} />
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
