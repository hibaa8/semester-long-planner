import React, { useState } from 'react';

const SERVICES = [
  { id: 'calendar', name: 'Calendar availability', note: 'Shares busy times with the planner.' },
  { id: 'calendar/write', name: 'Calendar export', note: 'Adds class meetings you approve.' },
  { id: 'gmail', name: 'Gmail', note: 'Sends only emails you approve.' },
];

export default function ConnectionsPanel({ api, enabled, services }) {
  const [status, setStatus] = useState('');
  const [working, setWorking] = useState('');
  const [authorization, setAuthorization] = useState(null);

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
    try { await api(`/v1/${service}/connection`, {}, { method: 'DELETE' }); setStatus('Disconnected.'); }
    catch (err) { setStatus(err.message); }
    finally { setWorking(''); }
  }

  return <details className="panel">
    <summary>Connected accounts</summary>
    {!enabled && <p className="muted">Sign in to connect Google accounts. The local test server turns Google features off.</p>}
    {SERVICES.map(s => <div className="connection" key={s.id}>
      <div><strong>{s.name}</strong><p className="muted">{s.note}</p></div>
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
