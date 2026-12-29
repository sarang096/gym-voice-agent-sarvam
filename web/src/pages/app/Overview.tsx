import { ArrowRight, CircleDollarSign, Megaphone, PhoneCall, Siren, Sparkles, ThumbsUp, UserPlus, Users } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import banner from "../../assets/photos/banner.webp";
import { ContactRow } from "../../components/calls";
import { Funnel } from "../../components/charts";
import { Badge, Button, buttonClass, Card, Empty, ErrorBox, Loading, Stat, useToast } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { agoText, day, daysUntil, dueText, hour, isCallingTime, WEEKDAYS } from "../../lib/format";
import type { Contact, Member, Stats } from "../../lib/types";
import { useData } from "../../lib/useData";

function greeting(timeZone: string) {
  const h = Number(new Intl.DateTimeFormat("en-GB", { timeZone, hour: "2-digit", hourCycle: "h23" }).format(new Date()));
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export function daysText(days: number[]) {
  const sorted = [...days].sort();
  const run = sorted.every((d, i) => i === 0 || d === sorted[i - 1] + 1);
  return run && sorted.length > 2 ? `${WEEKDAYS[sorted[0]]}–${WEEKDAYS[sorted.at(-1)!]}` : sorted.map((d) => WEEKDAYS[d]).join(", ");
}

function EmptyGym({ onFilled }: { onFilled: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  return (
    <Empty
      image={banner}
      title="Your gym is empty"
      action={
        <>
          <Button
            busy={busy}
            onClick={async () => {
              setBusy(true);
              try {
                const r = await api<{ added: number }>("/gym/sample-members", "POST");
                toast(`Added ${r.added} sample members. Their numbers are made up.`);
                onFilled();
              } catch (e) {
                toast(errorText(e), false);
              }
              setBusy(false);
            }}
          >
            <Sparkles className="size-4" /> Add sample members
          </Button>
          <Link to="/app/members?add=1" className={buttonClass("secondary")}>
            <UserPlus className="size-4" /> Add a member
          </Link>
        </>
      }
    >
      Add a few members to see who's due and run your first campaign. Sample members have made-up numbers, so nobody real gets called.
    </Empty>
  );
}

export default function Overview() {
  const { me } = useAuth();
  const gym = me!.gym!;
  const stats = useData<Stats>("/stats", 10_000);
  const calls = useData<Contact[]>("/calls?limit=6", 5_000);
  const members = useData<Member[]>("/members?limit=500", 30_000);

  const reloadAll = () => {
    stats.reload();
    members.reload();
    calls.reload();
  };

  const header = (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div>
        <p className="eyebrow">{greeting(gym.timezone)}</p>
        <h1 className="headline mt-2 text-5xl sm:text-6xl">{gym.name}</h1>
        <p className="mt-2 flex items-center gap-2 text-sm text-muted">
          <span className={`size-2 rounded-full ${isCallingTime(gym) ? "live-dot bg-good" : "bg-muted/50"}`} aria-hidden />
          Calls go out {hour(gym.call_start_hour)}–{hour(gym.call_end_hour)}, {daysText(gym.allowed_weekdays)}
        </p>
      </div>
      <div className="flex gap-2">
        <Link to="/app/members?add=1" className={buttonClass("secondary")}>
          <UserPlus className="size-4" /> Add member
        </Link>
        <Link to="/app/campaigns?new=1" className={buttonClass("primary")}>
          <Megaphone className="size-4" /> New campaign
        </Link>
      </div>
    </div>
  );

  if (stats.error) return <ErrorBox retry={stats.reload}>{stats.error}</ErrorBox>;
  if (!stats.data) return <Loading />;
  const s = stats.data;

  const newPeople = s.new_people ?? 0;
  const joined = s.joined ?? 0;
  if (s.members + newPeople === 0)
    return (
      <>
        {header}
        <EmptyGym onFilled={reloadAll} />
      </>
    );

  const due = (members.data ?? [])
    .map((m) => ({ m, days: daysUntil(m.expiry_date, gym.timezone) }))
    .filter(({ m, days }) => m.status !== "left" && !m.opted_out && !m.settled && !m.taken_care_of && days >= -gym.days_after_expiry && days <= gym.days_before_expiry)
    .sort((a, b) => a.days - b.days);
  const needs = s.on_hold + s.awaiting_payment;

  return (
    <div className="animate-fade-up">
      {header}

      {needs > 0 && (
        <Link
          to="/app/attention"
          className="spotlight group mb-6 flex items-center gap-4 rounded-2xl border border-accent/40 bg-accent/6 px-5 py-4 shadow-[0_0_50px_-20px_rgb(200_245_60/0.6)] transition-colors hover:bg-accent/10"
        >
          <span className="grid size-10 place-items-center rounded-xl bg-accent text-ink">
            <Siren className="size-5" aria-hidden />
          </span>
          <span className="flex-1">
            <span className="font-semibold">
              {needs} {needs === 1 ? "thing needs" : "things need"} you
            </span>
            <span className="block text-sm text-muted">
              {[s.awaiting_payment && `${s.awaiting_payment} waiting for payment`, s.on_hold && `${s.on_hold} on hold until you check`]
                .filter(Boolean)
                .join(" · ")}
            </span>
          </span>
          <ArrowRight className="size-5 text-accent transition-transform group-hover:translate-x-1" aria-hidden />
        </Link>
      )}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Members" value={s.members.toLocaleString("en-IN")} sub={newPeople ? `and ${newPeople} who ${newPeople === 1 ? "wants" : "want"} to join` : `${due.length} due for a call`} icon={<Users className="size-4.5" />} to="/app/members" />
        <Stat label="Calls made" value={s.calls_made} sub={`${s.calls_answered} answered`} icon={<PhoneCall className="size-4.5" />} to="/app/calls" />
        <Stat label="Said yes" value={s.said_yes} sub="to an offer on a call" icon={<ThumbsUp className="size-4.5" />} />
        <Stat
          label="Paid"
          value={s.renewed + joined}
          sub={joined ? `${s.renewed} renewed · ${joined} joined` : s.awaiting_payment ? `${s.awaiting_payment} waiting for payment` : "renewed or joined"}
          icon={<CircleDollarSign className="size-4.5" />}
          lit={s.renewed + joined > 0}
        />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-[1fr_1.15fr]">
        <Card className="p-6">
          <h2 className="font-semibold">From call to payment</h2>
          <p className="mt-1 text-xs text-muted">Every phone call so far, and how far it got.</p>
          <div className="mt-7">
            <Funnel
              steps={[
                { label: "Calls made", value: s.calls_made },
                { label: "Answered", value: s.calls_answered },
                { label: "Said yes", value: s.said_yes },
                { label: "Paid", value: s.renewed + joined },
              ]}
            />
          </div>
          {s.calls_made === 0 && <p className="mt-6 text-sm text-muted">No calls yet. Start a campaign and this fills in as calls finish.</p>}
        </Card>

        <Card className="flex flex-col">
          <div className="flex items-center justify-between px-6 pt-6">
            <div>
              <h2 className="font-semibold">Due for a call</h2>
              <p className="mt-1 text-xs text-muted">Plans that end soon or just ended, and people who want to join. Anyone just called is left out.</p>
            </div>
            <Link to="/app/members" className="shrink-0 text-sm whitespace-nowrap text-muted hover:text-accent">
              All members
            </Link>
          </div>
          {members.error ? (
            <div className="p-6">
              <ErrorBox retry={members.reload}>{members.error}</ErrorBox>
            </div>
          ) : !members.data ? (
            <Loading />
          ) : due.length ? (
            <ul className="mt-3 divide-y divide-line">
              {due.slice(0, 6).map(({ m, days }) => (
                <li key={m.id}>
                  <Link to={`/app/members/${m.id}`} className="flex items-center justify-between gap-3 px-6 py-3 transition-colors hover:bg-raised/60">
                    <span className="min-w-0">
                      <span className="block truncate font-medium">{m.name}</span>
                      <span className="text-xs text-muted">
                        {m.status === "new" ? `Wants to join · ${m.plan}` : `${m.plan} · ${day(m.expiry_date)}`}
                      </span>
                    </span>
                    <span className="flex shrink-0 items-center gap-1.5">
                      {m.on_hold && <Badge tone="warn">On hold</Badge>}
                      {!m.consent_voice && <Badge>No call consent</Badge>}
                      {m.status === "new" ? (
                        <Badge tone="accent">asked {agoText(days)}</Badge>
                      ) : (
                        <Badge tone={days < 0 ? "bad" : days <= 2 ? "warn" : "muted"}>{dueText(days)}</Badge>
                      )}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-6 py-10 text-center text-sm text-muted">Nobody to call right now. Enjoy the quiet.</p>
          )}
        </Card>
      </div>

      <Card className="mt-4 overflow-hidden">
        <div className="flex items-center justify-between px-6 pt-6 pb-3">
          <div>
            <h2 className="font-semibold">Latest calls</h2>
            <p className="mt-1 text-xs text-muted">Updates by itself while calls are happening.</p>
          </div>
          <Link to="/app/calls" className="shrink-0 text-sm whitespace-nowrap text-muted hover:text-accent">
            All calls
          </Link>
        </div>
        {calls.error ? (
          <div className="border-t border-line p-6">
            <ErrorBox retry={calls.reload}>{calls.error}</ErrorBox>
          </div>
        ) : !calls.data ? (
          <Loading />
        ) : calls.data.length ? (
          <ul className="divide-y divide-line border-t border-line">
            {calls.data.map((c) => (
              <ContactRow key={c.id} c={c} />
            ))}
          </ul>
        ) : (
          <div className="border-t border-line px-6 py-10 text-center text-sm text-muted">
            No calls yet.{" "}
            <Link to="/app/campaigns?new=1" className="link">
              Start a campaign
            </Link>
          </div>
        )}
      </Card>
    </div>
  );
}
