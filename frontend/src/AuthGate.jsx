import React, { useEffect, useState } from 'react';
import { authEnabled, supabase } from './auth.js';

// Shows a Google sign-in screen when signed-in mode is on; otherwise renders the app directly.
export function AuthGate({ children }) {
  const [session, setSession] = useState(null);
  const [loading, setLoading] = useState(authEnabled);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!authEnabled) return undefined;
    supabase.auth.getSession().then(({ data }) => { setSession(data.session); setLoading(false); });
    const { data } = supabase.auth.onAuthStateChange((_event, next) => setSession(next));
    return () => data.subscription.unsubscribe();
  }, []);

  if (!authEnabled) return children;
  if (loading) return <div className="auth-screen"><p className="muted">Loading…</p></div>;
  if (session) return children;

  async function signIn() {
    setError('');
    const { error: failure } = await supabase.auth.signInWithOAuth({
      provider: 'google', options: { redirectTo: window.location.origin },
    });
    if (failure) setError(failure.message);
  }

  return <div className="auth-screen">
    <div className="auth-card">
      <h1>Semester Planner</h1>
      <p>Plan a feasible Columbia schedule and keep it on track all semester.</p>
      <button className="primary" type="button" onClick={signIn}>Sign in with Google</button>
      {error && <p role="alert" className="error">{error}</p>}
    </div>
  </div>;
}

export function SignOutButton() {
  const [email, setEmail] = useState('');
  useEffect(() => {
    if (!authEnabled) return;
    supabase.auth.getUser().then(({ data }) => setEmail(data.user?.email || ''));
  }, []);
  if (!authEnabled) return null;
  return <span className="account">
    {email && <span className="muted">{email}</span>}
    <button className="secondary" type="button" onClick={() => supabase.auth.signOut()}>Sign out</button>
  </span>;
}
