import React, { useEffect, useState } from 'react';

const SERVICES = [
  { id: 'calendar', name: 'Calendar availability', note: 'Checks busy times on your primary Google Calendar before proposing a schedule. Calendar export is a separate connection.' },
  { id: 'calendar/write', name: 'Calendar export', note: 'Adds class meetings you approve.' },
  { id: 'gmail', name: 'Gmail', note: 'Sends only emails you approve.' },
];

export default function ConnectionsPanel({ api, enabled, services }) {
  const [status, setStatus] = useState('');
  const [working, setWorking] = useState('');
  const [authorization, setAuthorization] = useState(null);
  const [availabilityConnected, setAvailabilityConnected] = useState(null);

  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    const refresh = async () => {
      try {
        const { data } = await api('/v1/calendar/connection', undefined, { signal: controller.signal });
        if (!controller.signal.aborted) setAvailabilityConnected(data.connected);
      } catch {
        if (!controller.signal.aborted) setAvailabilityConnected(null);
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
      if (service === 'calendar') setAvailabilityConnected(false);
      setStatus('Disconnected.');
    }
    catch (err) { setStatus(err.message); }
    finally { setWorking(''); }
  }

  return <details className="panel">
    <summary>Connected accounts</summary>
    {!enabled && <p className="muted">Sign in to connect Google accounts. The local test server turns Google features off.</p>}
    {SERVICES.map(s => <div className="connection" key={s.id}>
      <div><strong>{s.name}</strong><p className="muted">{s.note}</p>
        {s.id === 'calendar' && enabled && availabilityConnected !== null &&
          <p>{availabilityConnected ? 'Connected' : 'Not connected'}</p>}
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
