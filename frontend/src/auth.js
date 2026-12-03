// Optional Supabase sign-in.
// - Local test mode (python -m planner.webdev): leave VITE_SUPABASE_* empty. No login.
// - Signed-in mode (uvicorn planner.api:app): fill them in. Students sign in with Google,
//   and every API request carries their Supabase access token.
import { createClient } from '@supabase/supabase-js';

const url = import.meta.env.VITE_SUPABASE_URL;
const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY;

export const authEnabled = Boolean(url && key);
export const supabase = authEnabled ? createClient(url, key) : null;

export async function accessToken() {
  if (!supabase) return null;
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token ?? null;
}
