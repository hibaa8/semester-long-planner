import React, { useState } from 'react';
import { api } from './api.js';
import { authEnabled } from './auth.js';

// Draft an email with AI, review the exact text, then approve to send through Gmail.
export default function EmailPanel() {
  const [to, setTo] = useState('');
  const [purpose, setPurpose] = useState('');
  const [draft, setDraft] = useState(null);
  const [working, setWorking] = useState(false);
  const [status, setStatus] = useState('');

  async function createDraft(event) {
    event.preventDefault();
    setWorking(true); setStatus('');
    try {
      const recipients = to.split(',').map(a => a.trim()).filter(Boolean);
      const { data } = await api('/v1/email-drafts', { to: recipients, purpose });
      setDraft(data);
    } catch (err) { setStatus(err.message); }
    finally { setWorking(false); }
  }

  async function approve() {
    setWorking(true); setStatus('');
    try {
      const { data } = await api(`/v1/email-drafts/${draft.id}/approve`, { approval_digest: draft.approval_digest });
      setDraft(data);
      setStatus(data.status === 'sent' ? 'Sent.' : data.status === 'delivery_unknown'
        ? 'Gmail did not confirm delivery. Check your Sent folder before trying again.' : `Status: ${data.status}`);
    } catch (err) { setStatus(err.message); }
    finally { setWorking(false); }
  }

  function startOver() { setDraft(null); setStatus(''); }

  return <details className="panel">
    <summary>Email a professor or TA</summary>
    {!authEnabled && <p className="muted">Available in the signed-in app with Gmail connected.</p>}
    {!draft && <form className="email-form" onSubmit={createDraft}>
      <label>To (comma-separated)
        <input value={to} onChange={e => setTo(e.target.value)} placeholder="professor@columbia.edu" required disabled={!authEnabled} />
      </label>
      <label>What should it say?
        <textarea value={purpose} onChange={e => setPurpose(e.target.value)} maxLength={1200} rows={4} required
          placeholder="Ask if I can attend Thursday office hours instead of Tuesday." disabled={!authEnabled} />
      </label>
      <button className="primary" disabled={!authEnabled || working || !to.trim() || !purpose.trim()}>
        {working ? 'Drafting…' : 'Draft email'}</button>
    </form>}
    {draft && <div className="email-draft">
      <p><strong>To:</strong> {draft.to.join(', ')}</p>
      <p><strong>Subject:</strong> {draft.content.subject}</p>
      <pre>{draft.content.body}</pre>
      {draft.status === 'draft'
        ? <div className="connection-actions">
            <button className="primary" type="button" disabled={working} onClick={approve}>{working ? 'Sending…' : 'Approve and send'}</button>
            <button className="text-button" type="button" disabled={working} onClick={startOver}>Discard</button>
          </div>
        : <button className="secondary" type="button" onClick={startOver}>Write another</button>}
      <p className="muted">Nothing is sent until you click Approve and send.</p>
    </div>}
    {status && <p role="status">{status}</p>}
  </details>;
}
