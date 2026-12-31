import { Link } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';

export function NotFound() {
  return (
    <section className="not-found">
      <div className="container">
        <div className="nf-code">404</div>
        <h1>这条路径还没被 Agent 规划出来</h1>
        <p>页面不存在或已移动，回到首页继续了解 AIPostway。</p>
        <Link to="/" className="btn btn-primary btn-lg">
          <ArrowLeft size={16} /> 返回首页
        </Link>
      </div>
    </section>
  );
}
