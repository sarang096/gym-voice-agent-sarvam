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
  ended: ["Ended, getting transcript", "info"],
  completed: ["Completed", "good"],
  no_answer: ["No answer", "warn"],
  failed: ["Failed", "bad"],
  skipped: ["Skipped", "muted"],
  not_sent: ["Not sent", "bad"],
};

export const OUTCOME: Record<string, [string, Tone]> = {
  accepted: ["Took an offer", "good"],
  frozen: ["Froze membership", "good"],
  trainer_session: ["Wants a trainer session", "good"],
  renewed: ["Paid and renewed", "accent"],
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
  max_attempts_reached: "Already tried the maximum times",
  max_callbacks_reached: "No callbacks left for this renewal",
  contacted_recently: "Contacted recently",
  outside_contact_hours: "Outside calling hours",
  outbound_disabled: "All sending is switched off",
  campaign_ended: "The campaign ended first",
  campaign_stopped: "The campaign was stopped",
  frozen: "Membership was frozen",
  awaiting_payment: "Waiting for payment",
  trainer_session: "Took a trainer session",
  declined: "Said no this time",
  moved_away: "Moved away",
  "no result received": "No result came back",
};

/** A rule code from the backend, in words. */
export const why = (code: string) => WHY[code] ?? (code.startsWith("retrying") ? "Will retry shortly" : code.replace(/_/g, " "));

export const reasonText: Record<string, string> = {
  price: "Price",
  no_time: "No time",
  travelling: "Travelling",
  no_results: "Not seeing results",
  happy: "Happy",
  other: "Other",
};
