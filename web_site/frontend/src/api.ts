export interface Plan {
  code: string;
  name: string;
  tagline: string;
  price: string;
  price_unit: string;
  highlight: boolean;
  badge: string;
  features: string[];
  cta_label: string;
  cta_action: string;
}

export interface LeadPayload {
  name: string;
  email: string;
  company: string;
  role?: string;
  phone?: string;
  plan?: string;
  message?: string;
  source_page?: string;
}

const API_BASE = '/api';

async function parseError(res: Response): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data?.detail === 'string') return data.detail;
    return '请求失败，请稍后重试';
  } catch {
    return '网络异常，请检查网络后重试';
  }
}

export async function fetchPlans(fallback: Plan[]): Promise<Plan[]> {
  try {
    const res = await fetch(`${API_BASE}/plans`);
    if (!res.ok) return fallback;
    const data = (await res.json()) as Plan[];
    return Array.isArray(data) && data.length ? data : fallback;
  } catch {
    return fallback;
  }
}

export async function submitLead(payload: LeadPayload): Promise<{ id: number; message: string }> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/leads`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
  } catch {
    throw new Error('网络异常，请检查网络后重试');
  }
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function subscribeEmail(email: string): Promise<string> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/subscribe`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email }),
    });
  } catch {
    throw new Error('网络异常，请检查网络后重试');
  }
  if (!res.ok) throw new Error(await parseError(res));
  const data = await res.json();
  return data.message as string;
}

export function trackPageView(path: string): void {
  try {
    const body = JSON.stringify({ path, referrer: document.referrer || '' });
    if (navigator.sendBeacon) {
      const blob = new Blob([body], { type: 'application/json' });
      navigator.sendBeacon(`${API_BASE}/track`, blob);
    } else {
      void fetch(`${API_BASE}/track`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body, keepalive: true });
    }
  } catch {
    /* 埋点失败不影响浏览 */
  }
}
