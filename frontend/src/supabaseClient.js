export async function createAuthClient({ supabase_url, supabase_key }) {
  const { createClient } = await import('@supabase/supabase-js');
  return createClient(supabase_url, supabase_key, { auth: { flowType: 'pkce' } });
}
