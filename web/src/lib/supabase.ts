import { createClient, type SupabaseClient } from "@supabase/supabase-js";

let client: SupabaseClient | null = null;

export type AuthSettings = { google: boolean; confirmEmail: boolean };

/** Set up once, with the public values the backend hands out. */
export async function initSupabase(): Promise<{ client: SupabaseClient; settings: AuthSettings } | null> {
  const config = await fetch("/api/config").then((r) => (r.ok ? r.json() : null)).catch(() => null);
  if (!config?.supabase_url || !config?.supabase_anon_key) return null;
  client ??= createClient(config.supabase_url, config.supabase_anon_key);
  // Which sign-in methods are switched on, so we only show buttons that work
  const s = await fetch(`${config.supabase_url.replace(/\/$/, "")}/auth/v1/settings`, {
    headers: { apikey: config.supabase_anon_key },
  })
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null);
  return { client, settings: { google: Boolean(s?.external?.google), confirmEmail: s?.mailer_autoconfirm === false } };
}

export const supabase = () => client;
