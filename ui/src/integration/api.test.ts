import { afterEach, describe, expect, it, vi } from 'vitest';
import { loadIntegrationSnapshot, normalizeApiBaseUrl } from './api';

afterEach(() => vi.unstubAllGlobals());

function jsonResponse(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  } as Response;
}

describe('browser integration API client', () => {
  it('allows loopback HTTP and remote HTTPS only', () => {
    expect(normalizeApiBaseUrl('http://127.0.0.1:8765/')).toBe('http://127.0.0.1:8765');
    expect(normalizeApiBaseUrl('https://gpu.example.test:8765')).toBe(
      'https://gpu.example.test:8765'
    );
    expect(() => normalizeApiBaseUrl('http://gpu.example.test:8765')).toThrow(/HTTPS/);
    expect(() => normalizeApiBaseUrl('https://user:secret@gpu.example.test')).toThrow(
      /credentials/
    );
  });

  it('uses the existing bearer-authenticated model and status routes', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(
      jsonResponse({ services: { qwen_vl: { status: 'running' } } })
    ).mockResolvedValueOnce(jsonResponse({ data: [{ id: 'model-a' }] }));
    vi.stubGlobal('fetch', fetchMock);

    const result = await loadIntegrationSnapshot('http://localhost:8765', ' secret ');

    expect(result.services.qwen_vl.status).toBe('running');
    expect(result.models[0]?.id).toBe('model-a');
    expect(fetchMock).toHaveBeenCalledTimes(2);
    for (const [url, options] of fetchMock.mock.calls) {
      expect(String(url)).toContain('/openai/v1/');
      expect(new Headers((options as RequestInit).headers).get('Authorization')).toBe(
        'Bearer secret'
      );
      expect((options as RequestInit).credentials).toBe('omit');
    }
  });

  it('surfaces authentication errors without caching the key', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse({ error: { message: 'Invalid or missing API key.' } }, 401)
      )
    );

    await expect(loadIntegrationSnapshot('http://localhost:8765', 'bad')).rejects.toThrow(
      'Invalid or missing API key.'
    );
  });
});
