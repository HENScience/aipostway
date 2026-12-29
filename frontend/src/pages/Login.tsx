import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { post, setAccessToken } from '../api/client';
import { Card, useToast } from '../components/ui';

export function LoginPage({ onLogin }: { onLogin: () => Promise<void> | void }) {
  const navigate = useNavigate();
  const toast = useToast();
  const [email, setEmail] = useState('admin@aipostway.com');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await post<{ access_token: string }>('/api/v1/auth/login', { email, password });
      setAccessToken(res.access_token);
      await onLogin();
      navigate('/dashboard', { replace: true });
      toast('登录成功', 'success');
    } catch (err) {
      toast((err as Error).message, 'error');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-page">
      <div className="login-card">
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 20 }}>
          <div className="brand-mark" style={{ width: 40, height: 40, fontSize: 20 }}>A</div>
          <div>
            <h1 style={{ margin: 0, fontSize: 22 }}>AIPostway</h1>
            <div style={{ color: 'var(--text-secondary)', fontSize: 12 }}>企业 AI 大模型网关与 Agent 平台</div>
          </div>
        </div>
        <Card title="账号登录" sub="凭证由服务端签发，Access Token 仅保存在内存">
          <form onSubmit={submit}>
            <div className="form-field"><label>邮箱</label><input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></div>
            <div className="form-field"><label>密码</label><input className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required placeholder="请输入密码" /></div>
            <button className="btn primary" style={{ width: '100%', marginTop: 6 }} disabled={loading} type="submit">
              {loading ? '登录中…' : '登录'}
            </button>
          </form>
        </Card>
        <div style={{ textAlign: 'center', fontSize: 12, color: 'var(--text-secondary)', marginTop: 14 }}>
          默认管理员：admin@aipostway.com（密码见启动配置 BOOTSTRAP_ADMIN_PASSWORD）
        </div>
      </div>
    </div>
  );
}
