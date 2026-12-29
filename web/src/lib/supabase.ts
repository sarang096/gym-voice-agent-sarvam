import {
  createClient,
  isAuthImplicitGrantRedirectError,
  isAuthRetryableFetchError,
  isAuthWeakPasswordError,
  type AuthError,
  type SupabaseClient,
} from "@supabase/supabase-js";

let client: SupabaseClient | null = null;

export type AuthSettings = { google: boolean; confirmEmail: boolean };

/** Set up once, with the public values the backend hands out. Gives null when sign-in isn't set up on this server,
 * and fails when the server can't be reached. */
export async function initSupabase(): Promise<{ client: SupabaseClient; settings: AuthSettings } | null> {
  const response = await fetch("/api/config");
  if (!response.ok) throw new Error(`/api/config answered ${response.status}`);
  const config = await response.json();
  if (!config.supabase_url || !config.supabase_anon_key) return null;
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

/** The browser's own check lets "name@f" through. A real address ends in a domain, such as gmail.com. */
export const looksLikeEmail = (email: string) =>
  /^(?!\.)(?!.*\.[.@])[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]$/i.test(email);

export const TAKEN = "There's already an account with this email. Sign in instead.";
/** By the code Supabase gives (https://supabase.com/docs/guides/auth/debugging/error-codes). Its own sentences are
 * written for programmers. */
const PROBLEMS: Record<string, string> = {
  invalid_credentials: "That email and password don't match. Check both, then try again.",
  email_not_confirmed: "Confirm your email first: open the link we sent you. For a new link, sign up again with the same email.",
  user_already_exists: TAKEN,
  email_exists: TAKEN,
  email_address_invalid: "Check the email address, then try again.",
  validation_failed: "Check the email address, then try again.",
  email_address_not_authorized: "We can't send email to that address. Try a different one.",
  over_request_rate_limit: "Too many tries. Wait a few minutes, then try again.",
  over_email_send_rate_limit: "We can't send another email yet. Wait a few minutes, then try again.",
  signup_disabled: "New accounts can't be created right now.",
  user_banned: "This account has been blocked.",
  otp_expired: "That link has expired or was already used. Try signing in, or sign up again for a new link.",
  access_denied: "Signing in with Google was cancelled. Try again, or use your email.",
};

/** What went wrong while signing in or up, in a sentence the owner can read. */
export function signInProblem(error: AuthError): string {
  if (isAuthRetryableFetchError(error))
    return error.status
      ? "The sign-in service has a problem. Try again in a minute."
      : "Can't reach the sign-in service. Check your connection, then try again.";
  if (isAuthWeakPasswordError(error))
    return error.reasons.includes("pwned")
      ? "That password has leaked from another website, so it isn't safe. Choose a different one."
      : "Choose a stronger password: longer, with small and capital letters, numbers and symbols.";
  // A link from an email, and the way back from Google, bring their problem along in the page's address
  const link = isAuthImplicitGrantRedirectError(error) ? error.details : null;
  const known = [link?.code, link?.error, error.code, error.name].find((name) => name && name in PROBLEMS);
  return known ? PROBLEMS[known] : "That didn't work. Try again in a minute.";
}
