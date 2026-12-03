import React, { useState } from 'react';

// Connect Google Calendar (busy times only) and Gmail (send-only, for approved emails).
const SERVICES = [
  { id: 'calendar', name: 'Google Calendar', note: 'Reads busy times only, so the planner can avoid them.' },
  { id: 'gmail', name: 'Gmail', note: 'Sends only emails you approve.' },
];

export default function ConnectionsPanel({ api, enabled }) {
  const [status, setStatus] = useState('');
  const [working, setWorking] = useState('');

  async function connect(service) {
    setWorking(service); setStatus('');
    try {
      const { data } = await api(`/v1/${service}/connect`);
      window.open(data.authorization_url, '_blank', 'noopener,noreferrer');
      setStatus('Finish Google consent in the new tab, then come back here.');
    } catch (err) { setStatus(err.message); }
    finally { setWorking(''); }
  }

  async function disconnect(service) {
    setWorking(service); setStatus('');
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
        <button className="secondary" type="button" disabled={!enabled || !!working} onClick={() => connect(s.id)}>Connect</button>
        <button className="text-button" type="button" disabled={!enabled || !!working} onClick={() => disconnect(s.id)}>Disconnect</button>
      </div>
    </div>)}
    {status && <p role="status">{status}</p>}
  </details>;
}
