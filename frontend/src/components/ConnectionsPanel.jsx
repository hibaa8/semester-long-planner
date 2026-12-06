import React, { useEffect, useState } from 'react';
import { ChevronDown, Link2 } from 'lucide-react';

const SERVICES = [
  { id: 'calendar', name: 'Calendar availability', note: 'Checks busy times on your primary Google Calendar before proposing a schedule.' },
  { id: 'calendar/write', name: 'Calendar export', note: 'Adds and removes planner meetings you approve. You can also grant availability access during setup.' },
  { id: 'gmail', name: 'Gmail', note: 'Sends only emails you approve.' },
];

export default function ConnectionsPanel({ api, enabled, services }) {
  const [status, setStatus] = useState('');
  const [working, setWorking] = useState('');
  const [authorization, setAuthorization] = useState(null);
  const [connections, setConnections] = useState({});

  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    const refresh = async () => {
      try {
        const { data } = await api('/v1/connections', undefined, { signal: controller.signal });
        if (!controller.signal.aborted) setConnections(data);
      } catch {
        if (!controller.signal.aborted) setConnections({});
      }
    };
    refresh();
    window.addEventListener('focus', refresh);
    return () => {
      controller.abort();
      window.removeEventListener('focus', refresh);
    };
  }, [api, enabled]);

  async function connect(service) {
    setWorking(service); setStatus(''); setAuthorization(null);
    try {
      const { data } = await api(`/v1/${service}/connect`);
      setAuthorization({ service, url: data.authorization_url });
    } catch (err) { setStatus(err.message); }
    finally { setWorking(''); }
  }

  async function disconnect(service) {
    setWorking(service); setStatus(''); setAuthorization(null);
    try {
      await api(`/v1/${service}/connection`, {}, { method: 'DELETE' });
      const { data } = await api('/v1/connections');
      setConnections(data);
      setStatus('Disconnected.');
    }
    catch (err) { setStatus(err.message); }
    finally { setWorking(''); }
  }

  return <details className="panel connections-panel">
    <summary><Link2 size={18} aria-hidden="true" />Connected accounts<ChevronDown size={16} aria-hidden="true" /></summary>
    {!enabled && <p className="muted">Sign in to connect Google accounts. The local test server turns Google features off.</p>}
    {SERVICES.map(s => <div className="connection" key={s.id}>
      <div><strong>{s.name}</strong><p className="muted">{s.note}</p>
        {enabled && s.id in connections &&
          <p className={`connection-status${connections[s.id] ? ' is-connected' : ''}`}>
            {connections[s.id] ? 'Connected' : 'Not connected'}</p>}
      </div>
      <div className="connection-actions">
        {enabled && services[s.id] === false && <p className="muted">OAuth setup required on the server.</p>}
        <button className="secondary" type="button" disabled={!enabled || !services[s.id] || !!working} onClick={() => connect(s.id)}>Connect</button>
        <button className="text-button" type="button" disabled={!enabled || !!working} onClick={() => disconnect(s.id)}>Disconnect</button>
        {authorization?.service === s.id && <a href={authorization.url} target="_blank" rel="noreferrer">Continue to Google</a>}
      </div>
    </div>)}
    {status && <p role="status">{status}</p>}
  </details>;
}
