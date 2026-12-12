export type ServiceStatus = 'sleeping' | 'starting' | 'running' | 'stopping' | 'error';

export interface ServiceRuntime {
  service: string;
  status: ServiceStatus;
  active_model_id: string | null;
  error_message: string | null;
  tunnel_connected: boolean;
  progress: {
    stage: string;
    percent: number | null;
    detail: string | null;
  };
  resources?: {
    gpu_name: string | null;
    vram_used_gb: number | null;
    vram_total_gb: number | null;
  } | null;
}

export interface ModelInfo {
  id: string;
  service: string;
  status: ServiceStatus;
  name: string;
  hf_repo: string;
  recommended_gpu: string;
  supports_vision: boolean;
  supports_voice_clone: boolean;
}

export interface IntegrationSnapshot {
  services: Record<string, ServiceRuntime>;
  models: ModelInfo[];
}

export function normalizeApiBaseUrl(value: string): string {
  const url = new URL(value.trim());
  const isLoopback = ['localhost', '127.0.0.1', '[::1]', '::1'].includes(url.hostname);
  if (url.protocol !== 'https:' && !(url.protocol === 'http:' && isLoopback)) {
    throw new Error('Use HTTPS for remote servers. HTTP is allowed only for localhost.');
  }
  if (url.username || url.password) {
    throw new Error('Do not include credentials in the server URL.');
  }
  return url.toString().replace(/\/$/, '');
}

async function requestJson<T>(url: string, apiKey: string, path: string): Promise<T> {
  const headers = new Headers({ Accept: 'application/json' });
  if (apiKey.trim()) headers.set('Authorization', `Bearer ${apiKey.trim()}`);

  const response = await fetch(`${url}${path}`, {
    headers,
    cache: 'no-store',
    credentials: 'omit',
  });
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = payload as { error?: { message?: string }; message?: string } | null;
    throw new Error(
      error?.error?.message ?? error?.message ?? `Request failed (${response.status}).`
    );
  }
  return payload as T;
}

export async function loadIntegrationSnapshot(
  apiBaseUrl: string,
  apiKey: string
): Promise<IntegrationSnapshot> {
  const baseUrl = normalizeApiBaseUrl(apiBaseUrl);
  const [status, catalog] = await Promise.all([
    requestJson<{ services: Record<string, ServiceRuntime> }>(
      baseUrl,
      apiKey,
      '/openai/v1/services/status'
    ),
    requestJson<{ data: ModelInfo[] }>(baseUrl, apiKey, '/openai/v1/models'),
  ]);

  return { services: status.services, models: catalog.data };
}
