import { ApiError, getAccessToken } from './client';
import type { AgentStep } from './types';

export interface StreamStep extends AgentStep {
  title?: string;
}

export interface StreamDone {
  status: 'succeeded' | 'failed';
  output_text: string | null;
  output_doc_path: string | null;
  error_message: string | null;
  tokens: number;
  latency_ms: number;
  report_url?: string | null;
  steps?: StreamStep[];
}

export interface StreamHandlers {
  onStatus?: (status: string) => void;
  onStep?: (step: StreamStep) => void;
  onDone?: (done: StreamDone) => void;
  onError?: (message: string) => void;
  onTimeout?: () => void;
}

/** 订阅 Agent 任务 SSE 流；Access Token 仅存内存，故使用 fetch 而非 EventSource */
export async function streamAgentTask(
  taskId: string,
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const headers = new Headers({ Accept: 'text/event-stream' });
  const token = getAccessToken();
  if (token) headers.set('Authorization', `Bearer ${token}`);

  const res = await fetch(`/api/v1/agents/tasks/${taskId}/stream`, {
    headers,
    credentials: 'include',
    signal,
  });
  if (!res.ok || !res.body) {
    throw new ApiError(res.status, { code: 'STREAM_ERROR', message: `任务流连接失败 (${res.status})` });
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  const dispatch = (frame: string) => {
    const lines = frame.split('\n');
    const event = lines.find((l) => l.startsWith('event:'))?.slice(6).trim() || 'message';
    const dataLine = lines.find((l) => l.startsWith('data:'));
    if (!dataLine) return;
    let payload: Record<string, unknown> = {};
    try {
      payload = JSON.parse(dataLine.slice(5).trim());
    } catch {
      return;
    }
    if (event === 'status') handlers.onStatus?.(String(payload.status || ''));
    else if (event === 'step') handlers.onStep?.(payload as unknown as StreamStep);
    else if (event === 'done') handlers.onDone?.(payload as unknown as StreamDone);
    else if (event === 'error') handlers.onError?.(String(payload.message || '任务执行异常'));
    else if (event === 'timeout') handlers.onTimeout?.();
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');
    const frames = buffer.split('\n\n');
    buffer = frames.pop() || '';
    for (const frame of frames) {
      if (frame.trim()) dispatch(frame);
    }
  }
  if (buffer.trim()) dispatch(buffer);
}
