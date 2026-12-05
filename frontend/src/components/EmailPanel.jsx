import React, { useEffect, useState } from 'react';

const sendErrors = {
  api_disabled: 'Gmail blocked the send because the Gmail API is disabled for the planner’s Google Cloud project.',
  permission_denied: 'Gmail denied sending access. Check the connected account and its send permission before retrying.',
  rate_limited: 'Gmail declined the send because it reached a sending limit. Try again later.',
  rejected: 'Gmail rejected the message. Review the recipient and text before trying again.',
};

export function emailSendStatus(draft) {
  if (draft.status === 'sent') return 'Accepted by Gmail.';
  if (draft.status === 'delivery_unknown') return 'Gmail acceptance is unknown. Check Sent before creating another draft.';
  if (draft.send_error) return sendErrors[draft.send_error] || sendErrors.rejected;
  if (draft.status === 'sending') return 'Gmail is still processing this draft.';
  return '';
}

// Draft an email with AI, review the exact text, then approve to send through Gmail.
export default function EmailPanel({ api, enabled, draftId = null, initialPurpose = '', example = null, context = null, suggestedTo = '', onReview, onSend, sentDraft = null }) {
  const [to, setTo] = useState(suggestedTo);
  const [purpose, setPurpose] = useState(initialPurpose);
  const [draft, setDraft] = useState(null);
  const [working, setWorking] = useState(false);
  const [status, setStatus] = useState('');
  const [manual, setManual] = useState(Boolean(example));
  const [subject, setSubject] = useState(example?.subject || '');
  const [body, setBody] = useState(example?.body || '');

  useEffect(() => {
    if (!draftId) return;
    const controller = new AbortController();
    api(`/v1/email-drafts/${draftId}`, undefined, { signal: controller.signal })
      .then(({ data }) => { setDraft(data); if (data.status === 'draft') onReview?.(data); })
      .catch(err => { if (!controller.signal.aborted) setStatus(err.message); });
    return () => controller.abort();
  }, [api, draftId]);

  async function createDraft(event) {
    event.preventDefault();
    if (!enabled) return;
    setWorking(true); setStatus('');
    try {
      const recipients = to.split(',').map(a => a.trim()).filter(Boolean);
      const { data } = await api('/v1/email-drafts', manual
        ? { to: recipients, content: { subject, body } } : { to: recipients, purpose, context });
      setDraft(data);
      onReview?.(data);
    } catch (err) { setStatus(err.message); }
    finally { setWorking(false); }
  }

  useEffect(() => {
    if (sentDraft?.id === draft?.id && sentDraft) setDraft(sentDraft);
  }, [sentDraft]);

  async function approve() {
    setWorking(true); setStatus('');
    try {
      const data = await onSend(draft);
      setDraft(data);
      setStatus('');
    } catch (err) { setStatus(err.message); }
    finally { setWorking(false); }
  }

  function editDraft() {
    setTo(draft.to.join(', '));
    setSubject(draft.content.subject);
    setBody(draft.content.body);
    setManual(true);
    setDraft(null);
    setStatus('');
    onReview?.(null);
  }

  function startOver() { setDraft(null); setStatus(''); onReview?.(null); }

  return <section className="inline-email" aria-label="Email a professor or TA">
    {!enabled && !example && <p className="muted">Available in the signed-in app with Gmail connected.</p>}
    {!draft && <form className="email-form" onSubmit={createDraft}>
      {context && <p className="muted">{context.course_id} · {context.title} · {context.instructor || 'Instructor pending'}{context.action === 'drop' ? ' · Planned drop' : ''}</p>}
      {(enabled || !example) && <><label>To (comma-separated)
        <input value={to} onChange={e => setTo(e.target.value)} placeholder="professor@columbia.edu" autoComplete="off" required disabled={!enabled} />
      </label>
      <button className="text-button" type="button" disabled={!enabled || working} onClick={() => { setManual(!manual); setStatus(''); }}>
        {manual ? 'Use AI draft' : 'Write manually'}</button></>}
      {manual ? <><label>Subject
        <input value={subject} onChange={e => setSubject(e.target.value)} maxLength={180} required />
      </label><label>Message
        <textarea value={body} onChange={e => setBody(e.target.value)} maxLength={4000} rows={5} required />
      </label></> : <label>What should it say?
        <textarea value={purpose} onChange={e => setPurpose(e.target.value)} maxLength={1200} rows={4} required
          placeholder="Tell the professor what you want to say before drafting." disabled={!enabled} />
      </label>}
      {(enabled || !example) && <button className="primary" disabled={!enabled || working || !to.trim() || (manual ? !subject.trim() || !body.trim() : !purpose.trim())}>
        {manual ? 'Review draft' : working ? 'Drafting…' : 'Draft email'}</button>}
    </form>}
    {draft && <div className="email-draft">
      <p><strong>To:</strong> {draft.to.join(', ')}</p>
      <p><strong>Subject:</strong> {draft.content.subject}</p>
      <pre>{draft.content.body}</pre>
      {draft.status === 'draft'
        ? <div className="connection-actions">
            <button className="primary" type="button" disabled={working} onClick={approve}>{working ? 'Sending…' : draft.send_error ? 'Retry send' : 'Approve and send'}</button>
            <button className="text-button" type="button" disabled={working} onClick={editDraft}>Edit draft</button>
          </div>
        : !draftId && <button className="secondary" type="button" onClick={startOver}>Write another</button>}
      {draft.status === 'draft' && <p className="muted">Review the recipient and text, then choose Approve and send or type “Send this draft” in chat.</p>}
    </div>}
    {(status || (draft && !working && emailSendStatus(draft))) &&
      <p role="status">{status || emailSendStatus(draft)}</p>}
  </section>;
}
