import React, { useState } from 'react';

export default function Login({ client, ready, startupError }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function signIn() {
    setBusy(true);
    setError('');
    try {
      const { error: issue } = await client.auth.signInWithOAuth({
        provider: 'google',
        options: { redirectTo: new URL('/', window.location.origin).toString() },
      });
      if (issue) throw issue;
    } catch (issue) {
      setError(issue.message);
      setBusy(false);
    }
  }

  const message = startupError || error;
  return <main className="shell sign-in">
    <h1>Semester Planner</h1>
    {ready
      ? <button className="primary" type="button" onClick={signIn} disabled={busy}>
        {busy ? 'Connecting…' : 'Sign in with Google'}
      </button>
      : !message && <p role="status">Loading planner…</p>}
    {message && <p role="alert" className="error">{message}</p>}
  </main>;
}
