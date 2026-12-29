import { useEffect, useState } from 'react';
import { get } from './client';
import type { AgentTask } from './types';

const TERMINAL = new Set(['succeeded', 'failed', 'cancelled']);

/** 轮询任务详情，直到进入终态 */
export function useTaskPolling(taskId: string | null) {
  const [task, setTask] = useState<AgentTask | null>(null);
  const [error, setError] = useState<Error | null>(null);

  useEffect(() => {
    if (!taskId) {
      setTask(null);
      return;
    }
    let active = true;
    let timer: number | undefined;
    async function load() {
      try {
        const data = await get<AgentTask>(`/api/v1/audit/tasks/${taskId}`);
        if (!active) return;
        setTask(data);
        setError(null);
        if (!TERMINAL.has(data.status)) timer = window.setTimeout(load, 1200);
      } catch (e) {
        if (active) setError(e as Error);
      }
    }
    load();
    return () => { active = false; if (timer) window.clearTimeout(timer); };
  }, [taskId]);

  return { task, error };
}
