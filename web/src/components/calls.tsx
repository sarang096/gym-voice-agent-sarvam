import { ChevronDown, MessageCircle, Phone } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { dateTime, OUTCOME, reasonText, STATUS, utc, why, type Tone } from "../lib/format";
import type { Contact } from "../lib/types";
import { Badge } from "./ui";

const LIVE = ["sending", "sent", "in_progress"];

/** A phone call that is ringing or under way. A WhatsApp message stays "sent" for good, so it never counts. */
export const isLive = (c: { channel: string; status: string }) => c.channel === "voice" && LIVE.includes(c.status);

const WHATSAPP: Record<string, [string, Tone]> = { sending: ["Sending", "info"], sent: ["Sent", "info"] };

export function StatusBadge({ status, channel }: { status: string; channel: string }) {
  const [label, tone] = (channel === "whatsapp" && WHATSAPP[status]) || STATUS[status] || [status, "muted"];
  return (
    <Badge tone={tone}>
      {isLive({ channel, status }) && <span className={`live-dot size-1.5 rounded-full ${status === "in_progress" ? "bg-accent" : "bg-info"}`} />}
      {label}
    </Badge>
  );
}

export function OutcomeBadge({ outcome }: { outcome: string | null }) {
  if (!outcome) return null;
  const [label, tone] = OUTCOME[outcome] ?? [outcome, "muted"];
  return <Badge tone={tone}>{label}</Badge>;
}

/** Bolna sends "assistant: …" and "user: …" lines; show them as a chat. */
export function Transcript({ text }: { text: string }) {
  if (text === "[deleted]") return <p className="text-sm text-muted">This transcript was deleted after the retention period.</p>;
  const lines = text
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean)
    .map((l) => {
      const m = l.match(/^(assistant|agent|bot|ai|user|human|customer|member)\s*:\s*(.*)$/i);
      if (!m) return { who: "note" as const, text: l };
      return { who: /^(user|human|customer|member)$/i.test(m[1]) ? ("member" as const) : ("agent" as const), text: m[2] };
    });
  return (
    <ol className="flex flex-col gap-2">
      {lines.map((l, i) =>
        l.who === "note" ? (
          <li key={i} className="text-xs text-muted">
            {l.text}
          </li>
        ) : (
          <li
            key={i}
            className={`max-w-[85%] rounded-2xl px-3.5 py-2 text-sm leading-snug ${
              l.who === "agent" ? "self-start rounded-tl-sm bg-raised" : "self-end rounded-tr-sm bg-accent/90 text-ink"
            }`}
          >
            <span className="mb-0.5 block text-[10px] font-semibold tracking-wide uppercase opacity-60">{l.who === "agent" ? "Agent" : "Member"}</span>
            {l.text}
          </li>
        ),
      )}
    </ol>
  );
}

/** One call or message: who, when, how it went. Opens to show the transcript. */
export function ContactRow({ c, showMember = true }: { c: Contact; showMember?: boolean }) {
  const { me } = useAuth();
  const [open, setOpen] = useState(false);
  const live = isLive(c);
  const followUp = c.purpose === "follow_up";
  const joining = c.purpose === "joining";
  const tz = me!.gym!.timezone;
  const later = c.status === "queued" && c.not_before && utc(c.not_before) > new Date() ? c.not_before : null;
  const tries = c.tries ?? 0;
  const tried = ["queued", "no_answer"].includes(c.status) ? tries > 0 && `${tries} missed call${tries === 1 ? "" : "s"}` : tries > 1 && `Call ${tries}`;
  const detail = [showMember && (followUp ? "Follow-up after a call" : joining && "About joining"), tried, c.reason && `Reason: ${reasonText[c.reason] ?? c.reason}`, c.note && why(c.note)].filter(Boolean).join(" · ");
  const Icon = c.channel === "voice" ? Phone : MessageCircle;

  return (
    <li className={`transition-colors ${live ? "bg-accent/4" : ""}`}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3.5">
        <span className={`grid size-9 shrink-0 place-items-center rounded-full ${live ? "bg-accent text-ink" : "bg-raised text-muted"}`}>
          <Icon className="size-4" aria-label={c.channel === "voice" ? "Phone call" : "WhatsApp"} />
        </span>
        <div className="min-w-36 flex-1">
          {showMember && c.member_name ? (
            <Link to={`/app/members/${c.member_id}`} className="font-medium hover:text-accent">
              {c.member_name}
            </Link>
          ) : (
            <span className="font-medium">{c.purpose === "requested_callback" ? "Callback they asked for" : followUp ? "Follow-up after a call" : joining ? "Call about joining" : "Renewal call"}</span>
          )}
          <p className="truncate text-xs text-muted">
            {later ? `${c.channel === "voice" ? "Next call" : "Goes out"} ${dateTime(later, tz)}` : dateTime(c.sent_at ?? c.created_at, tz)}
            {detail && ` · ${detail}`}
          </p>
        </div>
        {/* on a phone this drops to a second line, under the name */}
        <div className="flex items-center gap-4 max-sm:w-full max-sm:justify-between max-sm:pl-13">
          <div className="flex flex-wrap items-center gap-1.5 sm:justify-end">
            <OutcomeBadge outcome={c.outcome} />
            {/* once there's a result it says more than "Completed"; a call still going keeps its live badge */}
            {(!c.outcome || live || c.status === "ended") && <StatusBadge status={c.status} channel={c.channel} />}
          </div>
          {c.transcript ? (
            <button
              type="button"
              onClick={() => setOpen(!open)}
              aria-expanded={open}
              className="flex shrink-0 cursor-pointer items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium text-muted hover:bg-raised hover:text-text"
            >
              {followUp ? "Message" : "Transcript"} <ChevronDown className={`size-3.5 transition-transform ${open ? "rotate-180" : ""}`} />
            </button>
          ) : (
            <span className="w-22 max-sm:hidden" aria-hidden />
          )}
        </div>
      </div>
      {open && c.transcript && (
        <div className="animate-fade-up border-t border-line bg-ink/60 px-5 py-4">
          <Transcript text={c.transcript} />
        </div>
      )}
    </li>
  );
}
