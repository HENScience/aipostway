import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { FileUp, Plus } from 'lucide-react';
import { get, post } from '../api/client';
import type { KnowledgeBase, KnowledgeDocument } from '../api/types';
import { Badge, Card, Modal, StateView, useToast } from '../components/ui';

export function KnowledgePage() {
  const qc = useQueryClient();
  const toast = useToast();
  const pipeline = useQuery({ queryKey: ['knowledge-pipeline'], queryFn: () => get<{ stage: string; steps: string[] }>('/api/v1/knowledge/pipeline-status') });
  const bases = useQuery({ queryKey: ['knowledge-bases'], queryFn: () => get<KnowledgeBase[]>('/api/v1/knowledge/bases') });
  const [selected, setSelected] = useState<string | null>(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [form, setForm] = useState({ name: '', description: '' });
  const [file, setFile] = useState<File | null>(null);

  const active = selected || bases.data?.[0]?.id || null;
  const docs = useQuery({
    queryKey: ['knowledge-docs', active],
    queryFn: () => get<KnowledgeDocument[]>(`/api/v1/knowledge/bases/${active}/documents`),
    enabled: Boolean(active),
  });

  useEffect(() => {
    if (!active && bases.data?.length) setSelected(bases.data[0].id);
  }, [active, bases.data]);

  const upload = useMutation({
    mutationFn: async () => {
      if (!active || !file) return;
      const fd = new FormData();
      fd.append('file', file);
      await post(`/api/v1/knowledge/bases/${active}/documents`, fd);
    },
    onSuccess: () => { setFile(null); qc.invalidateQueries({ queryKey: ['knowledge-docs', active] }); toast('文件元数据已登记（待解析）', 'success'); },
    onError: (e: Error) => toast(e.message, 'error'),
  });

  async function createBase() {
    try {
      await post('/api/v1/knowledge/bases', { name: form.name, description: form.description });
      setCreateOpen(false);
      setForm({ name: '', description: '' });
      qc.invalidateQueries({ queryKey: ['knowledge-bases'] });
      toast('知识库已创建', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">企业知识库</h1>
          <p className="page-desc">知识库与文档元数据管理；解析、抽取、Embedding 与向量入库即将上线</p>
        </div>
        <div className="head-actions">
          <button className="btn primary" onClick={() => setCreateOpen(true)}><Plus /> 创建知识库</button>
        </div>
      </div>

      <div className="alert warning">
        <strong>页面骨架版</strong>：支持知识库创建与文档上传元数据登记；解析、关键词/实体/事件抽取、Embedding 与向量入库将在后续里程碑实现，当前不提供检索结果。
      </div>

      <div className="grid grid-side">
        <Card title="我的知识库" sub="选择知识库查看文档列表">
          <StateView loading={bases.isLoading} error={bases.error} empty={!bases.data?.length} emptyText="暂无知识库">
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {(bases.data || []).map((b) => (
                <div
                  key={b.id}
                  className="step-card"
                  style={{ marginBottom: 0, cursor: 'pointer', borderLeftColor: active === b.id ? 'var(--brand)' : 'var(--border)' }}
                  onClick={() => setSelected(b.id)}
                >
                  <div className="step-top">
                    <strong>{b.name}</strong>
                    <span className="badge warning" style={{ marginLeft: 'auto' }}>向量化：即将上线</span>
                  </div>
                  <div className="step-body">{b.description || '暂无描述'}</div>
                </div>
              ))}
            </div>
          </StateView>
        </Card>

        <Card title="知识加工流水线（后续实现）" sub="后端已预留 VectorStore 抽象与 pgvector 迁移">
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {(pipeline.data?.steps || ['解析', '分块', '关键词/实体/事件抽取', 'Embedding', 'pgvector 入库']).map((s, i) => (
              <div className="pipeline-stage" key={s}>
                <span className="step-no">{i + 1}</span>
                <strong style={{ color: 'var(--text-primary)' }}>{s}</strong>
                <span className="badge warning" style={{ marginLeft: 'auto' }}>即将上线</span>
              </div>
            ))}
          </div>
        </Card>
      </div>

      {active && (
        <div style={{ marginTop: 16 }}>
          <Card
            title="文档管理"
            sub="上传文件仅登记元数据，解析状态为「已上传 · 待解析」"
            actions={
              <div className="inline-controls">
                <input type="file" onChange={(e) => setFile(e.target.files?.[0] || null)} style={{ fontSize: 12 }} />
                <button className="btn sm primary" disabled={!file || upload.isPending} onClick={() => upload.mutate()}>
                  <FileUp /> {upload.isPending ? '上传中…' : '上传文件'}
                </button>
              </div>
            }
          >
            <StateView loading={docs.isLoading} error={docs.error} empty={!docs.data?.length} emptyText="暂无文档">
              <div className="table-wrap">
                <table>
                  <thead><tr><th>文件名</th><th>大小</th><th>解析状态</th><th>分块数</th></tr></thead>
                  <tbody>
                    {(docs.data || []).map((d) => (
                      <tr key={d.id}>
                        <td>{d.file_name}</td>
                        <td>{(d.file_size / 1024).toFixed(1)} KB</td>
                        <td><Badge status={d.parse_status} /></td>
                        <td>{d.chunk_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </StateView>
          </Card>
        </div>
      )}

      {createOpen && (
        <Modal title="创建知识库" onClose={() => setCreateOpen(false)} footer={<><button className="btn" onClick={() => setCreateOpen(false)}>取消</button><button className="btn primary" onClick={createBase}>创建</button></>}>
          <div className="form-field"><label>知识库名称</label><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
          <div className="form-field"><label>说明</label><textarea className="textarea" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
        </Modal>
      )}
    </>
  );
}
