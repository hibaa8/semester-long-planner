import { useState } from 'react'
import { supabase } from '../supabaseClient'

export default function Login() {
  const [error, setError] = useState(null)

  async function signIn() {
    setError(null)
    const { error } = await supabase.auth.signInWithOAuth({
      provider: 'google',
      options: { redirectTo: window.location.origin },
    })
    if (error) setError(error.message)
  }

  return (
    <div className="center">
      <div className="card login">
        <h1>Semester Planner</h1>
        <p>Plan a feasible Columbia schedule and keep it on track all semester.</p>
        <button onClick={signIn}>Sign in with Google</button>
        {error && <p className="error">{error}</p>}
      </div>
    </div>
  )
}
