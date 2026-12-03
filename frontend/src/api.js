import { accessToken } from './auth.js';

// Shared request helper (moved out of main.jsx so other files can use it).
// Adds the student's Supabase token when signed-in mode is on.
export async function api(path, body, { method = 'POST', raw = false, signal } = {}) {
  const token = await accessToken();
  const auth = token ? { Authorization: `Bearer ${token}` } : {};
  const response = await fetch(path, body === undefined ? { headers: auth, signal } : {
    method,
    signal,
    headers: { ...auth, 'Content-Type': raw ? 'application/octet-stream' : 'application/json' },
    body: raw ? body : JSON.stringify(body),
  });
  const content = await response.text();
  let data;
  try { data = JSON.parse(content); }
  catch { data = { detail: content || 'The server returned an empty response.' }; }
  const runId = response.headers.get('X-Planner-Run-ID');
  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map(item => `${item.loc?.slice(1).join('.')}: ${item.msg}`).join('; ')
      : data.detail;
    throw Object.assign(new Error(detail || 'The request failed.'), { runId, status: response.status });
  }
  return { data, runId };
}
