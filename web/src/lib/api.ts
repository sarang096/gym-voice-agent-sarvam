import { signInProblem, supabase } from "./supabase";
import { midSentence, why } from "./format";

export const UNREACHABLE = "Can't reach the server. Check your connection, then try again.";
const BROKEN = "Something went wrong on our side. Try again, and if it keeps happening, refresh the page.";

/** A request that didn't work, in a sentence the owner can read. */
export class ApiError extends Error {
  constructor(
    message: string,
    /** what isn't right with each box of a form, by its name in the API */
    public fields: Record<string, string> = {},
  ) {
    super(message);
  }
}

/** The sentence to show for anything that went wrong. A mistake in our own code goes to the browser's console. */
export function errorText(e: unknown) {
  if (e instanceof ApiError) return e.message;
  console.error(e);
  return BROKEN;
}

type Detail = string | { blocked?: string; fields?: Record<string, string> } | null | undefined;

/** The backend writes whole sentences (app/errors.py). What it says about a fault of its own is for programmers,
 * and so is 405, which comes from the web framework: neither is shown. */
function problem(status: number, detail: Detail) {
  if (status >= 500 || status === 405 || !detail) return new ApiError(BROKEN);
  if (typeof detail === "string") return new ApiError(detail);
  if (detail.blocked) return new ApiError(`Can't contact them right now: ${midSentence(why(detail.blocked))}.`);
  if (detail.fields) return new ApiError(Object.values(detail.fields).join(" "), detail.fields);
  return new ApiError(BROKEN);
}

/** Calls the backend as the signed-in owner. */
export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const auth = supabase()?.auth;
  const signedIn = await auth?.getSession(); // renews the sign-in first if it has run out
  if (signedIn?.error) throw new ApiError(signInProblem(signedIn.error));
  const token = signedIn?.data.session?.access_token;
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(UNREACHABLE);
  }
  const data = await response.json().catch(() => undefined); // undefined: a page, not an answer from our API
  if (response.ok && data !== undefined) return data as T;
  if (response.status === 401) await auth?.signOut({ scope: "local" });
  throw problem(response.status, data?.detail);
}
