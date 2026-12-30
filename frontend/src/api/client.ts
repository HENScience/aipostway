import type { ApiErrorBody } from './types';

/** Access Token 仅保存在内存，Refresh Token 由后端 HttpOnly Cookie 持有 */
let accessToken: string | null = null;
let refreshPromise: Promise<string | null> | null = null;

export class ApiError extends Error {
  code: string;
  requestId?: string;
  status: number;
  constructor(status: number, body: ApiErrorBody) {
    super(body.message || '请求失败');
    this.status = status;
    this.code = body.code || 'UNKNOWN';
    this.requestId = body.request_id;
  }
}

export const FRIENDLY_ERRORS: Record<string, string> = {
  UNAUTHORIZED: '登录已过期，请重新登录',
  FORBIDDEN: '当前账号无权执行此操作，请联系管理员授权',
  MODEL_KEY_INVALID: '模型密钥无效，请联系管理员检查 Key 池',
  RATE_LIMITED: '请求过于频繁，已触发限流，请稍后重试',
  NOT_FOUND: '请求的资源不存在',
  INTERNAL_ERROR: '服务暂时不可用，请稍后重试',
  SERVICE_UNAVAILABLE: '依赖服务不可用，请稍后重试',
};

export function setAccessToken(token: string | null) {
  accessToken = token;
}

export function getAccessToken() {
  return accessToken;
}

async function refreshToken(): Promise<string | null> {
  if (refreshPromise) return refreshPromise;
  refreshPromise = (async () => {
    try {
      const res = await fetch('/api/v1/auth/refresh', {
        method: 'POST',
        credentials: 'include',
      });
      if (!res.ok) {
        accessToken = null;
        return null;
      }
      const data = await res.json();
      accessToken = data.access_token;
      return accessToken;
    } catch {
      accessToken = null;
      return null;
    } finally {
      refreshPromise = null;
    }
  })();
  return refreshPromise;
}

export async function ensureAuthenticated(): Promise<boolean> {
  if (accessToken) return true;
  return (await refreshToken()) !== null;
}

export async function api<T>(
  path: string,
  options: RequestInit & { retry?: boolean } = {},
): Promise<T> {
  const { retry = true, ...init } = options;
  const headers = new Headers(init.headers);
  if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`);
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  let res: Response;
  try {
    res = await fetch(path, { ...init, headers, credentials: 'include' });
  } catch {
    throw new ApiError(0, { code: 'NETWORK_ERROR', message: '网络连接失败，请检查服务是否在线' });
  }
  if (res.status === 401 && retry) {
    const token = await refreshToken();
    if (token) return api<T>(path, { ...options, retry: false });
  }
  if (!res.ok) {
    let body: ApiErrorBody = { code: 'UNKNOWN', message: `请求失败 (${res.status})` };
    try {
      body = await res.json();
    } catch {
      /* 保留默认文案 */
    }
    throw new ApiError(res.status, {
      ...body,
      message: FRIENDLY_ERRORS[body.code] || body.message || `请求失败 (${res.status})`,
    });
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export async function apiText(path: string): Promise<string> {
  const headers = new Headers();
  if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`);
  const res = await fetch(path, { headers, credentials: 'include' });
  if (res.status === 401) {
    const token = await refreshToken();
    if (token) return apiText(path);
  }
  if (!res.ok) {
    let body: ApiErrorBody = { code: 'UNKNOWN', message: `请求失败 (${res.status})` };
    try {
      body = await res.json();
    } catch {
      /* 保留默认文案 */
    }
    throw new ApiError(res.status, {
      ...body,
      message: FRIENDLY_ERRORS[body.code] || body.message || `请求失败 (${res.status})`,
    });
  }
  return res.text();
}

/** 报告文件链接：带 sig 签名时正确追加 inline 参数 */
export function withInline(url: string): string {
  return url.includes('?') ? `${url}&inline=1` : `${url}?inline=1`;
}

export function reportFileUrl(taskId: string, reportUrl?: string | null): string {
  return reportUrl || `/api/v1/audit/tasks/${taskId}/report`;
}

export const get = <T>(path: string) => api<T>(path);
export const post = <T>(path: string, body?: unknown) =>
  api<T>(path, {
    method: 'POST',
    body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
  });
export const patch = <T>(path: string, body: unknown) =>
  api<T>(path, { method: 'PATCH', body: JSON.stringify(body) });
export const del = <T>(path: string) => api<T>(path, { method: 'DELETE' });
