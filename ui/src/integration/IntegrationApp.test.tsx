import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { IntegrationApp } from './IntegrationApp';

function jsonResponse(payload: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  } as Response;
}

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
  window.sessionStorage.clear();
});

describe('IntegrationApp', () => {
  it('loads status and models without persisting the API key', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse({
          services: {
            qwen_vl: {
              status: 'running',
              active_model_id: 'model-a',
              progress: { detail: null },
            },
          },
        })
      )
      .mockResolvedValueOnce(
        jsonResponse({
          data: [
            {
              id: 'model-a',
              service: 'qwen_vl',
              status: 'running',
              name: 'Model A',
              hf_repo: 'example/model-a',
              recommended_gpu: 'A100',
              supports_vision: true,
              supports_voice_clone: false,
            },
          ],
        })
      );
    vi.stubGlobal('fetch', fetchMock);
    const user = userEvent.setup();

    render(<IntegrationApp />);
    await user.type(screen.getByLabelText('Dashboard API key'), 'private-local-key');
    await user.click(screen.getByRole('button', { name: 'Connect' }));

    expect(await screen.findByText('Model A')).toBeInTheDocument();
    expect(screen.getByText('1 running')).toBeInTheDocument();
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('shows a useful authentication error', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse({ error: { message: 'Invalid or missing API key.' } }, 401)
      )
    );
    const user = userEvent.setup();

    render(<IntegrationApp />);
    await user.click(screen.getByRole('button', { name: 'Connect' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid or missing API key.');
  });
});
