import { supabase } from "./supabase";
import { why } from "./format";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public detail: unknown,
  ) {
    super(message);
  }
}

function describe(status: number, detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail))
    return detail.map((e) => `${String(e.loc?.at(-1) ?? "").replace(/_/g, " ")}: ${e.msg}`).join("; ");
  if (detail && typeof detail === "object" && "blocked" in detail) return why(String(detail.blocked));
  return `Something went wrong (${status})`;
}

/** Calls the backend as the signed-in owner. */
export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const token = (await supabase()?.auth.getSession())?.data.session?.access_token;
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
    throw new ApiError(0, "Can't reach the server. Check your connection.", null);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401) await supabase()?.auth.signOut({ scope: "local" });
    throw new ApiError(response.status, describe(response.status, data?.detail), data?.detail);
  }
  return data as T;
}
