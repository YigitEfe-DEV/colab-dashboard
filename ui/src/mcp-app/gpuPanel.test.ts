import { afterEach, describe, expect, it, vi } from 'vitest';
import panelHtml from '../../mcp-app/gpu-panel.html?raw';

type Json = Record<string, unknown>;

interface AppRequest {
  id: number | string;
  method: string;
  params: Json;
}

interface AppMessage {
  id?: number | string;
  method?: string;
  params?: Json;
  result?: unknown;
  error?: unknown;
}

interface HostHandlers {
  initialize?: (params: Json) => unknown;
  callTool?: (params: Json) => unknown | Promise<unknown>;
  displayMode?: (mode: string) => string;
}

const snapshot: Json = {
  generated_at: '2026-12-12T18:00:00Z',
  summary: { total: 3, running: 1, starting: 0, stopping: 0, sleeping: 1, error: 1 },
  services: [
    {
      id: 'qwen_vl',
      label: 'Chat & Vision',
      status: 'running',
      active_model_id: 'huihui-qwen38-27b-abliterated',
      tunnel_connected: true,
      error_message: null,
      started_at: '2026-12-12T17:30:00Z',
      progress: { stage: 'ready', percent: 100, detail: null },
      resources: {
        gpu_name: 'Tesla T4',
        vram_used_gb: 12.5,
        vram_total_gb: 15,
        ram_used_gb: 5.1,
        ram_total_gb: 12.9,
        disk_used_gb: 20,
        disk_total_gb: 78,
        cpu_cores: 2,
      },
    },
    {
      id: 'flux',
      label: 'Image generation',
      status: 'error',
      active_model_id: null,
      tunnel_connected: false,
      error_message: 'VM failed to start',
      started_at: null,
      progress: { stage: 'error', percent: null, detail: null },
      resources: null,
    },
    {
      id: 'tts_tr',
      label: 'Turkish speech',
      status: 'sleeping',
      active_model_id: null,
      tunnel_connected: false,
      error_message: null,
      started_at: null,
      progress: { stage: 'idle', percent: null, detail: null },
      resources: null,
    },
  ],
  usage: {
    balance_cu: 42.5,
    usage_rate_per_hour: 1.25,
    active_assignments: 1,
    session_cu_spent: 0.4,
    daily_cu_spent: 2,
    guardrail_triggered: false,
    guardrail_reason: null,
    last_refreshed_at: null,
  },
  models: [
    {
      id: 'huihui-qwen38-27b-abliterated',
      service: 'qwen_vl',
      name: 'Huihui Qwen3.8 27B',
      hf_repo: 'huihui-ai/Huihui-Qwen3.8-27B-abliterated',
      recommended_gpu: 'A100',
      vram_gb: 27,
      supports_vision: true,
      supports_voice_clone: false,
      active: true,
    },
    {
      id: 'krea-2-turbo-uncensored',
      service: 'flux',
      name: 'Krea 2 Turbo',
      hf_repo: 'krea/Krea-2-Turbo',
      recommended_gpu: 'L4',
      vram_gb: 12,
      supports_vision: false,
      supports_voice_clone: false,
      active: false,
    },
    {
      id: 'coqui-xtts-v2-tr',
      service: 'tts_tr',
      name: 'Coqui XTTS-v2',
      hf_repo: 'coqui/XTTS-v2',
      recommended_gpu: 'T4',
      vram_gb: 4,
      supports_vision: false,
      supports_voice_clone: true,
      active: false,
    },
  ],
};

const sleepingSnapshot: Json = {
  ...snapshot,
  summary: { total: 3, running: 0, starting: 0, stopping: 0, sleeping: 3, error: 0 },
  services: (snapshot.services as Json[]).map((service) => ({
    ...service,
    status: 'sleeping',
    active_model_id: null,
    tunnel_connected: false,
    error_message: null,
    resources: null,
  })),
};

const hostContext = {
  theme: 'dark',
  styles: { variables: { '--color-background-primary': 'oklch(0.2 0 0)' } },
  displayMode: 'inline',
  availableDisplayModes: ['inline', 'fullscreen'],
  containerDimensions: { width: 720, maxHeight: 2000 },
  platform: 'desktop',
};

function toolResult(payload: unknown, structured = true): Json {
  return {
    content: [{ type: 'text', text: JSON.stringify(payload) }],
    ...(structured ? { structuredContent: payload } : {}),
  };
}

const cleanups: Array<() => void> = [];

afterEach(() => {
  while (cleanups.length > 0) cleanups.pop()?.();
  vi.restoreAllMocks();
});

/**
 * Loads the panel document into an iframe and runs its script there, so the app
 * talks to this window as its real parent, the way an MCP app host does.
 */
function mount(handlers: HostHandlers = {}) {
  const frame = document.createElement('iframe');
  document.body.append(frame);
  const win = frame.contentWindow as Window & typeof globalThis;
  const doc = win.document;

  const style = /<style>([\s\S]*?)<\/style>/.exec(panelHtml)?.[1] ?? '';
  const body = /<body>([\s\S]*?)<script>/.exec(panelHtml)?.[1] ?? '';
  const script = /<script>([\s\S]*?)<\/script>/.exec(panelHtml)?.[1] ?? '';
  expect(style).not.toBe('');
  expect(body).not.toBe('');
  expect(script).not.toBe('');
  doc.head.innerHTML = `<style>${style}</style>`;
  doc.body.innerHTML = body;

  const requests: AppRequest[] = [];
  const notifications: AppMessage[] = [];
  const replies: AppMessage[] = [];

  const listener = (event: MessageEvent) => {
    // jsdom reports a null `source` for messages an iframe posts to its parent,
    // so the host accepts every message on this window. It only ever posts to
    // the frame, and each test removes its frame and listener afterwards.
    const data = event.data as AppMessage & { jsonrpc?: string };
    if (!data || data.jsonrpc !== '2.0') return;
    if (typeof data.method !== 'string') {
      replies.push(data);
      return;
    }
    if (data.id === undefined) {
      notifications.push(data);
      return;
    }
    const request: AppRequest = { id: data.id, method: data.method, params: data.params ?? {} };
    requests.push(request);
    void (async () => {
      let reply: AppMessage;
      try {
        if (request.method === 'ui/initialize') {
          reply = {
            id: request.id,
            result: handlers.initialize?.(request.params) ?? {
              protocolVersion: '2026-01-26',
              hostInfo: { name: 't3-code', version: '0.1.9' },
              hostCapabilities: {},
              hostContext,
            },
          };
        } else if (request.method === 'tools/call') {
          reply = { id: request.id, result: await (handlers.callTool?.(request.params) ?? toolResult(snapshot)) };
        } else if (request.method === 'ui/request-display-mode') {
          const mode = String(request.params.mode);
          reply = { id: request.id, result: { mode: handlers.displayMode?.(mode) ?? mode } };
        } else {
          reply = { id: request.id, error: { code: -32601, message: `Method not found: ${request.method}` } };
        }
      } catch (error) {
        reply = { id: request.id, error: { code: -32000, message: error instanceof Error ? error.message : String(error) } };
      }
      win.postMessage({ jsonrpc: '2.0', ...reply }, '*');
    })();
  };
  window.addEventListener('message', listener);
  // jsdom frames report themselves as their own parent, and leave
  // `MessageEvent.source` null; browsers set the parent and the sender. Restore
  // both, because the app posts to its parent and only accepts its parent's messages.
  Object.defineProperty(win, 'parent', { value: window, configurable: true });
  const restoreSource = (event: Event) => {
    Object.defineProperty(event, 'source', { value: window, configurable: true });
  };
  win.addEventListener('message', restoreSource, true);
  cleanups.push(() => {
    window.removeEventListener('message', listener);
    win.removeEventListener('message', restoreSource, true);
    frame.remove();
  });

  const host = {
    requests,
    notifications,
    replies,
    request: (method: string) => requests.find((request) => request.method === method),
    notify: (method: string, params: Json = {}) => win.postMessage({ jsonrpc: '2.0', method, params }, '*'),
    requestApp: (id: string, method: string, params: Json = {}) => win.postMessage({ jsonrpc: '2.0', id, method, params }, '*'),
  };

  const $ = <T extends Element>(selector: string) => doc.querySelector<T>(selector);
  const text = (selector: string) => $(selector)?.textContent?.trim() ?? '';
  const click = (selector: string) => {
    const node = $(selector);
    if (node === null) throw new Error(`missing element: ${selector}`);
    node.dispatchEvent(new win.MouseEvent('click', { bubbles: true }));
  };

  win.eval(script);

  return { win, doc, $, text, click, host };
}

describe('GPU Collab MCP app panel', () => {
  it('shows a loading state, then renders the tool result the host forwards', async () => {
    const app = mount();
    expect(app.$('.skeleton')).not.toBeNull();
    expect(app.$<HTMLButtonElement>('#refresh')?.disabled).toBe(true);
    expect(app.text('#health')).toBe('Connecting…');

    await vi.waitFor(() => expect(app.host.request('ui/initialize')).toBeDefined());
    app.host.notify('ui/notifications/tool-result', toolResult(snapshot));

    await vi.waitFor(() => expect(app.doc.querySelectorAll('.service')).toHaveLength(3));
    expect(app.$('.skeleton')).toBeNull();
    expect(app.text('#health')).toBe('1 service in error');
    expect(app.$('#alert')?.hasAttribute('hidden')).toBe(true);
    expect(app.$<HTMLButtonElement>('#refresh')?.disabled).toBe(false);
    expect(app.$('#content')?.getAttribute('aria-busy')).toBe('false');

    const cards = app.text('.cards');
    expect(cards).toContain('Tesla T4');
    expect(cards).toContain('1 of 3 runtimes active');
    expect(cards).toContain('12.5 GB / 15.0 GB');
    expect(cards).toContain('42.50 CU');
    expect(cards).toContain('Burn rate 1.25 CU/h');
    expect(app.doc.querySelector('.cards .meter')?.getAttribute('aria-valuenow')).toBe('83');

    const services = [...app.doc.querySelectorAll('.service')].map((node) => node.textContent ?? '');
    expect(services[0]).toContain('Chat & Vision');
    expect(services[0]).toContain('Running');
    expect(services[0]).toContain('huihui-qwen38-27b-abliterated');
    expect(services[0]).toContain('Tunnel connected');
    expect(services[0]).toContain('VRAM 12.5 GB / 15.0 GB');
    expect(services[0]).toContain('RAM 5.1 GB / 12.9 GB');
    expect(services[0]).toContain('Disk 20 GB / 78 GB');
    expect(services[0]).toContain('2 vCPU');
    expect(services[1]).toContain('Image generation');
    expect(services[1]).toContain('Error');
    expect(services[1]).toContain('VM failed to start');
    expect(services[2]).toContain('Turkish speech');
    expect(services[2]).toContain('Sleeping');

    const models = [...app.doc.querySelectorAll('.model')].map((node) => node.textContent ?? '');
    expect(models).toHaveLength(3);
    expect(models[0]).toContain('Huihui Qwen3.8 27B');
    expect(models[0]).toContain('Chat & Vision');
    expect(models[0]).toContain('A100');
    expect(models[0]).toContain('27 GB');
    expect(models[0]).toContain('Vision');
    expect(models[0]).toContain('Active');
    expect(models[2]).toContain('Voice clone');
    expect(models[2]).not.toContain('Active');
    expect(app.text('.count')).toBe('3');
  });

  it('reads the text block when the host omits structured content', async () => {
    const app = mount();
    await vi.waitFor(() => expect(app.host.request('ui/initialize')).toBeDefined());
    app.host.notify('ui/notifications/tool-result', toolResult(snapshot, false));
    await vi.waitFor(() => expect(app.doc.querySelectorAll('.service')).toHaveLength(3));
    expect(app.text('#health')).toBe('1 service in error');
  });

  it('fetches the snapshot itself when the host forwards no tool result', async () => {
    const app = mount();
    await vi.waitFor(() => expect(app.host.request('tools/call')).toBeDefined(), { timeout: 3000 });
    expect(app.host.request('tools/call')?.params).toEqual({ name: 'colab_gpu_panel', arguments: {} });
    await vi.waitFor(() => expect(app.doc.querySelectorAll('.service')).toHaveLength(3));
    expect(app.host.notifications.some((message) => message.method === 'ui/notifications/initialized')).toBe(true);
    expect(app.text('#updated')).toMatch(/^Updated \d/);
  });

  it('disables the refresh button while a refresh is in flight and renders the new snapshot', async () => {
    let release: (value: unknown) => void = () => {};
    let calls = 0;
    const app = mount({
      callTool: () => {
        calls += 1;
        if (calls === 1) return toolResult(snapshot);
        return new Promise((resolve) => {
          release = resolve;
        });
      },
    });
    await vi.waitFor(() => expect(app.doc.querySelectorAll('.service')).toHaveLength(3));

    app.click('#refresh');
    expect(app.$<HTMLButtonElement>('#refresh')?.disabled).toBe(true);
    expect(app.$('#refresh')?.classList.contains('spin')).toBe(true);
    expect(app.$('#content')?.getAttribute('aria-busy')).toBe('true');
    expect(app.text('#health')).toBe('1 service in error');

    await vi.waitFor(() =>
      expect(app.host.requests.filter((request) => request.method === 'tools/call')).toHaveLength(2)
    );
    release(toolResult(sleepingSnapshot));
    await vi.waitFor(() => expect(app.text('#health')).toBe('All sleeping'));
    expect(app.$<HTMLButtonElement>('#refresh')?.disabled).toBe(false);
    expect(app.$('#refresh')?.classList.contains('spin')).toBe(false);
    expect(app.doc.querySelectorAll('.service[data-tone="muted"]')).toHaveLength(3);
    expect(app.text('.cards')).toContain('No active GPU');
    expect(app.text('.cards')).toContain('—');
  });

  it('shows a failed refresh, then recovers through Retry', async () => {
    let fail = true;
    const app = mount({
      callTool: () => {
        if (fail) throw new Error('session-stopped');
        return toolResult(snapshot);
      },
    });

    await vi.waitFor(() => expect(app.text('#alert-text')).toBe('session-stopped'));
    expect(app.$('#alert')?.hasAttribute('hidden')).toBe(false);
    expect(app.$('.skeleton')).toBeNull();
    expect(app.text('.empty')).toContain('No GPU data yet');
    expect(app.text('#updated')).toBe('Not connected');

    fail = false;
    app.click('#retry');
    await vi.waitFor(() => expect(app.doc.querySelectorAll('.service')).toHaveLength(3));
    expect(app.$('#alert')?.hasAttribute('hidden')).toBe(true);
  });

  it('keeps the last data on a failed refresh and marks it stale', async () => {
    let calls = 0;
    const app = mount({
      callTool: () => {
        calls += 1;
        if (calls === 1) return toolResult(snapshot);
        throw new Error('request-failed');
      },
    });
    await vi.waitFor(() => expect(app.doc.querySelectorAll('.service')).toHaveLength(3));

    app.click('#refresh');
    await vi.waitFor(() => expect(app.text('#alert-text')).toBe('request-failed'));
    expect(app.doc.querySelectorAll('.service')).toHaveLength(3);
    expect(app.text('#updated')).toContain('showing last known data');
    expect(app.$('#app')?.getAttribute('data-state')).toBe('error');
  });

  it('surfaces an error result returned by the dashboard', async () => {
    const app = mount({
      callTool: () => ({
        isError: true,
        content: [{ type: 'text', text: 'MCP server is disabled in Colab Dashboard Settings.' }],
      }),
    });
    await vi.waitFor(() =>
      expect(app.text('#alert-text')).toBe('MCP server is disabled in Colab Dashboard Settings.')
    );
    expect(app.doc.querySelectorAll('.service')).toHaveLength(0);
  });

  it('reports a host that refuses the handshake', async () => {
    const app = mount({
      initialize: () => {
        throw new Error('not-an-app');
      },
    });
    await vi.waitFor(() => expect(app.text('#alert-text')).toContain('Could not reach the MCP app host.'));
    expect(app.text('#alert-text')).toContain('not-an-app');
    expect(app.$<HTMLButtonElement>('#refresh')?.disabled).toBe(true);
    expect(app.host.request('tools/call')).toBeUndefined();
  });

  it('reports its height and answers the teardown request', async () => {
    const app = mount();
    await vi.waitFor(() => expect(app.host.request('ui/initialize')).toBeDefined());
    // jsdom does not lay out; give the document a fixed height.
    vi.spyOn(app.doc.documentElement, 'getBoundingClientRect').mockReturnValue({ height: 480 } as DOMRect);

    app.host.notify('ui/notifications/tool-result', toolResult(snapshot));
    await vi.waitFor(() =>
      expect(
        app.host.notifications.some(
          (message) => message.method === 'ui/notifications/size-changed' && message.params?.height === 480
        )
      ).toBe(true)
    );

    app.host.requestApp('t3-host-0', 'ui/resource-teardown');
    await vi.waitFor(() =>
      expect(app.host.replies.some((reply) => reply.id === 't3-host-0' && reply.result !== undefined)).toBe(true)
    );
  });

  it('applies the host theme and toggles full screen through the host', async () => {
    const app = mount();
    await vi.waitFor(() => expect(app.doc.documentElement.style.colorScheme).toBe('dark'));
    expect(app.doc.documentElement.style.getPropertyValue('--color-background-primary')).toBe('oklch(0.2 0 0)');
    expect(app.$('#fullscreen')?.hasAttribute('hidden')).toBe(false);
    expect(app.doc.documentElement.dataset.mode).toBe('inline');

    app.click('#fullscreen');
    await vi.waitFor(() => expect(app.doc.documentElement.dataset.mode).toBe('fullscreen'));
    expect(app.host.request('ui/request-display-mode')?.params).toEqual({ mode: 'fullscreen' });
    expect(app.$('#fullscreen')?.getAttribute('aria-pressed')).toBe('true');

    app.host.notify('ui/notifications/host-context-changed', { theme: 'light', displayMode: 'inline' });
    await vi.waitFor(() => expect(app.doc.documentElement.style.colorScheme).toBe('light'));
    expect(app.doc.documentElement.dataset.mode).toBe('inline');
  });

  it('filters the model catalog by service', async () => {
    const app = mount();
    await vi.waitFor(() => expect(app.host.request('ui/initialize')).toBeDefined());
    app.host.notify('ui/notifications/tool-result', toolResult(snapshot));
    await vi.waitFor(() => expect(app.doc.querySelectorAll('.model')).toHaveLength(3));

    const chips = [...app.doc.querySelectorAll('.chip')];
    expect(chips.map((chip) => chip.textContent)).toEqual([
      'All',
      'Chat & Vision',
      'Image generation',
      'Turkish speech',
    ]);
    expect(chips.map((chip) => chip.getAttribute('aria-pressed'))).toEqual(['true', 'false', 'false', 'false']);

    chips[2]?.dispatchEvent(new app.win.MouseEvent('click', { bubbles: true }));
    expect(app.doc.querySelectorAll('.model')).toHaveLength(1);
    expect(app.text('.model')).toContain('Krea 2 Turbo');
    expect(app.text('.count')).toBe('1');
    expect([...app.doc.querySelectorAll('.chip')].map((chip) => chip.getAttribute('aria-pressed'))).toEqual([
      'false',
      'false',
      'true',
      'false',
    ]);
  });

  it('renders model names and error messages as text, never as markup', async () => {
    const app = mount();
    await vi.waitFor(() => expect(app.host.request('ui/initialize')).toBeDefined());
    app.host.notify(
      'ui/notifications/tool-result',
      toolResult({
        ...snapshot,
        services: [
          {
            id: 'flux',
            status: 'error',
            error_message: '<img src=x onerror="window.__pwned = true">',
            progress: { stage: 'error', percent: null, detail: null },
            resources: null,
          },
        ],
        models: [
          {
            id: 'x',
            service: 'flux',
            name: '<img src=y onerror="window.__pwned = true">',
            recommended_gpu: 'T4',
            vram_gb: 1,
            active: false,
          },
        ],
      })
    );

    await vi.waitFor(() => expect(app.doc.querySelectorAll('.model')).toHaveLength(1));
    expect(app.doc.querySelector('img')).toBeNull();
    expect(app.text('.model')).toContain('<img src=y');
    expect(app.text('.service-error')).toContain('<img src=x');
    expect((app.win as unknown as { __pwned?: boolean }).__pwned).toBeUndefined();
  });

  it('ships a self-contained document', () => {
    expect(panelHtml.startsWith('<!doctype html>')).toBe(true);
    for (const forbidden of ['http://', 'https://', '<link', '<img', '<iframe', 'fetch(', 'XMLHttpRequest', 'WebSocket', 'eval(', 'innerHTML', '@import']) {
      expect(panelHtml).not.toContain(forbidden);
    }
  });
});
