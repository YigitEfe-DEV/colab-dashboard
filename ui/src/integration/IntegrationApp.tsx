import { useCallback, useMemo, useState } from 'react';
import { Activity, Check, CircleAlert, Copy, Cpu, ExternalLink, KeyRound, RefreshCw } from 'lucide-react';
import { loadIntegrationSnapshot, type IntegrationSnapshot, type ServiceRuntime } from './api';

const DEFAULT_API_URL = 'http://127.0.0.1:8765';

function serviceLabel(id: string): string {
  if (id === 'qwen_vl') return 'Chat & Vision';
  if (id === 'flux') return 'Image generation';
  if (id === 'tts_tr') return 'Turkish speech';
  return id.replaceAll('_', ' ');
}

function statusLabel(status: ServiceRuntime['status']): string {
  return status.replaceAll('_', ' ');
}

export function IntegrationApp() {
  const [apiUrl, setApiUrl] = useState(DEFAULT_API_URL);
  const [apiKey, setApiKey] = useState('');
  const [snapshot, setSnapshot] = useState<IntegrationSnapshot | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const runningCount = useMemo(
    () => Object.values(snapshot?.services ?? {}).filter((service) => service.status === 'running').length,
    [snapshot]
  );

  const connect = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setSnapshot(await loadIntegrationSnapshot(apiUrl, apiKey));
    } catch (reason) {
      setSnapshot(null);
      setError(reason instanceof Error ? reason.message : 'Could not connect to Colab Dashboard.');
    } finally {
      setLoading(false);
    }
  }, [apiKey, apiUrl]);

  const copyProviderConfig = useCallback(async () => {
    const config = `OPENAI_BASE_URL=${apiUrl.replace(/\/$/, '')}/openai/v1\nOPENAI_API_KEY=<your-colab-dashboard-api-key>`;
    try {
      await navigator.clipboard.writeText(config);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setError('Clipboard access is unavailable. Copy the endpoint manually.');
    }
  }, [apiUrl]);

  return (
    <main className="integration-shell">
      <header className="integration-header">
        <div className="integration-brand">
          <div className="integration-mark"><Cpu size={18} /></div>
          <div>
            <p className="integration-kicker">COLAB DASHBOARD</p>
            <h1>GPU Control Panel</h1>
          </div>
        </div>
        <a className="integration-external" href="https://github.com/YigitEfe-DEV/colab-dashboard" target="_blank" rel="noreferrer" aria-label="Open Colab Dashboard repository">
          <ExternalLink size={16} />
        </a>
      </header>

      <section className="integration-intro">
        <div>
          <p className="integration-eyebrow">BROWSER INTEGRATION</p>
          <h2>Your GPU runtimes, at a glance.</h2>
          <p className="integration-description">Connect to the existing local API. The desktop app, Rust backend, API key authentication, and MCP server remain unchanged.</p>
        </div>
        <div className="integration-metric"><Activity size={15} /><strong>{snapshot ? `${runningCount} running` : 'Not connected'}</strong></div>
      </section>

      <form className="integration-connect" onSubmit={(event) => { event.preventDefault(); void connect(); }}>
        <label>
          <span>Dashboard API</span>
          <input value={apiUrl} onChange={(event) => setApiUrl(event.target.value)} inputMode="url" autoComplete="url" spellCheck={false} aria-label="Dashboard API URL" />
        </label>
        <label>
          <span><KeyRound size={13} /> API key <small>(optional if auth is disabled)</small></span>
          <input value={apiKey} onChange={(event) => setApiKey(event.target.value)} type="password" autoComplete="off" spellCheck={false} placeholder="Entered key stays in memory only" aria-label="Dashboard API key" />
        </label>
        <button className="integration-primary" type="submit" disabled={loading}>
          <RefreshCw size={15} className={loading ? 'integration-spin' : ''} />
          {loading ? 'Connecting…' : 'Connect'}
        </button>
      </form>

      {error && <div role="alert" className="integration-error"><CircleAlert size={17} /><span>{error}</span></div>}

      {snapshot ? (
        <section className="integration-results" aria-live="polite">
          <div className="integration-section-title">
            <div><p className="integration-eyebrow">LIVE STATUS</p><h3>Services</h3></div>
            <button className="integration-icon-button" type="button" onClick={() => void connect()} disabled={loading} aria-label="Refresh status"><RefreshCw size={15} /></button>
          </div>
          <div className="integration-services">
            {Object.entries(snapshot.services).map(([id, service]) => (
              <article className="integration-service" key={id}>
                <span className={`integration-status-dot ${service.status}`} />
                <div className="integration-service-copy">
                  <strong>{serviceLabel(id)}</strong>
                  <small>{service.active_model_id ?? service.progress.detail ?? 'No active model'}</small>
                </div>
                <span className={`integration-status-text ${service.status}`}>{statusLabel(service.status)}</span>
              </article>
            ))}
          </div>

          <div className="integration-section-title integration-model-heading">
            <div><p className="integration-eyebrow">AVAILABLE VIA OPENAI-COMPATIBLE API</p><h3>Models <span>{snapshot.models.length}</span></h3></div>
            <button className="integration-copy-button" type="button" onClick={() => void copyProviderConfig()}>
              {copied ? <Check size={14} /> : <Copy size={14} />}
              {copied ? 'Copied' : 'Copy endpoint'}
            </button>
          </div>
          <div className="integration-models">
            {snapshot.models.map((model) => (
              <div className="integration-model" key={model.id}>
                <div><strong>{model.name}</strong><small>{model.id}</small></div>
                <span>{serviceLabel(model.service)}</span>
              </div>
            ))}
          </div>
        </section>
      ) : (
        <section className="integration-empty">
          <div className="integration-empty-icon"><Activity size={21} /></div>
          <h3>Connect to your dashboard</h3>
          <p>Start Colab Dashboard and enter the API key from its Settings page. The key is sent only to the configured API origin and is never saved by this page.</p>
          <code>{apiUrl}/openai/v1</code>
        </section>
      )}

      <footer className="integration-footer">
        <span>Local-first · Existing API · No credential persistence</span>
        <a href="https://github.com/YigitEfe-DEV/colab-dashboard/blob/main/docs/external-api.md" target="_blank" rel="noreferrer">API contract <ExternalLink size={12} /></a>
      </footer>
    </main>
  );
}
