/** The API sends UTC times without a "Z", so add it, or the browser would read them as local time. */
export const utc = (s: string) => new Date(/[zZ]|[+-]\d\d:\d\d$/.test(s) ? s : `${s}Z`);

export const dateTime = (s: string, timeZone: string) =>
  utc(s).toLocaleString("en-IN", { timeZone, day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

/** A plain calendar date such as "2026-12-28", shown without any timezone shifting. */
export const day = (s: string) =>
  new Date(`${s}T00:00:00Z`).toLocaleDateString("en-IN", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" });

export const todayIn = (timeZone: string) => new Intl.DateTimeFormat("en-CA", { timeZone }).format(new Date());

export const daysUntil = (date: string, timeZone: string) =>
  Math.round((Date.parse(date) - Date.parse(todayIn(timeZone))) / 86_400_000);

export const dueText = (days: number) =>
  days === 0 ? "ends today" : days > 0 ? `in ${days} day${days === 1 ? "" : "s"}` : `${-days} day${days === -1 ? "" : "s"} ago`;

/** For someone who wants to join: when they asked, from the days until their date. */
export const agoText = (days: number) => (days >= 0 ? "today" : days === -1 ? "yesterday" : `${-days} days ago`);

export const addDays = (date: string, days: number) => new Date(Date.parse(date) + days * 86_400_000).toISOString().slice(0, 10);

export const money = (n: number) => `₹${n.toLocaleString("en-IN")}`;

export const hour = (h: number) => `${h % 12 || 12} ${h < 12 || h === 24 ? "am" : "pm"}`;

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]; // 0 is Monday, as in the backend

/** Whether this gym may call right now, by its own hours and days. */
export function isCallingTime(g: { timezone: string; call_start_hour: number; call_end_hour: number; allowed_weekdays: number[] }) {
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: g.timezone, weekday: "short", hour: "2-digit", hourCycle: "h23" })
    .formatToParts(new Date());
  const weekday = WEEKDAYS.indexOf(parts.find((p) => p.type === "weekday")!.value);
  const now = Number(parts.find((p) => p.type === "hour")!.value);
  return g.allowed_weekdays.includes(weekday) && now >= g.call_start_hour && now < g.call_end_hour;
}

export type Tone = "good" | "warn" | "bad" | "info" | "muted" | "accent";

export const STATUS: Record<string, [string, Tone]> = {
  queued: ["Waiting", "muted"],
  sending: ["Dialling", "info"],
  sent: ["Ringing", "info"],
  in_progress: ["On the call", "accent"],
  completed: ["Completed", "good"],
  no_answer: ["No answer", "warn"],
  failed: ["Failed", "bad"],
  skipped: ["Skipped", "muted"],
  not_sent: ["Not sent", "bad"],
};

export const OUTCOME: Record<string, [string, Tone]> = {
  accepted: ["Took an offer", "good"],
  renewed: ["Paid and renewed", "accent"],
  joined: ["Paid and joined", "accent"],
  declined: ["Declined", "muted"],
  moved_away: ["Moved away", "muted"],
  callback: ["Asked for a callback", "info"],
  complaint: ["Complaint", "bad"],
  wants_manager: ["Wants the manager", "warn"],
  do_not_contact: ["Asked not to be called", "bad"],
  undecided: ["Undecided", "muted"],
};

const WHY: Record<string, string> = {
  opted_out: "Asked not to be contacted",
  member_left: "No longer a member",
  on_hold: "On hold until someone checks",
  no_voice_consent: "Hasn't agreed to phone calls",
  no_whatsapp_consent: "Hasn't agreed to WhatsApp",
  renewal_already_settled: "This renewal is already settled",
  not_due_yet: "Plan isn't ending soon",
  service_over: "Plan ended too long ago",
  already_joined: "Already a member",
  not_a_member_yet: "Not a member yet",
  already_answered: "Already gave an answer",
  asked_too_long_ago: "Asked too long ago",
  calls_only: "People who want to join only get phone calls",
  max_attempts_reached: "Already tried the maximum times",
  max_callbacks_reached: "No callbacks left this time",
  contacted_recently: "Contacted recently",
  called_today: "Already called today",
  outside_contact_hours: "Outside calling hours",
  outbound_disabled: "All sending is switched off",
  campaign_ended: "The campaign ended first",
  campaign_stopped: "The campaign was stopped",
  awaiting_payment: "Waiting for payment",
  declined: "Said no this time",
  moved_away: "Moved away",
  "no result received": "No result came back",
};

/** Notes from the phone company, WhatsApp or our own set-up. Those are written for programmers (the server's log has
 * them in full), so the owner reads only what they mean. */
const TECHNICAL: [RegExp, string][] = [
  [/^retrying/, "Will retry shortly"],
  [/^unconfirmed/, "The connection dropped while sending, so it may not have gone out"],
  [/^HTTP/, "Refused before it went out"],
  [/ is missing|must start with|has no phone number/, "Not set up on this server yet"],
  [/NDNC|DND/, "Their number is on the national Do Not Disturb list"],
  [/rate limit/i, "Too many calls at the same moment"],
  [/switched off/i, "Their phone was switched off"],
];

/** A rule code or a note from the backend, in words. */
export function why(code: string) {
  const known = WHY[code] ?? TECHNICAL.find(([pattern]) => pattern.test(code))?.[1];
  return known ?? (/^\w+$/.test(code) ? code.replace(/_/g, " ") : "The call couldn't be connected");
}

/** The same words, inside a sentence. */
export const midSentence = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);

export const reasonText: Record<string, string> = {
  price: "Price",
  no_time: "No time",
  travelling: "Travelling",
  no_results: "Not seeing results",
  happy: "Happy",
  other: "Other",
};
