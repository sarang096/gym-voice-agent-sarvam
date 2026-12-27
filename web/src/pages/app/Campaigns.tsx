import { ArrowLeft, ArrowRight, Clock, Megaphone, MessageCircle, Phone, Plus, Shuffle, Square } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ContactRow, isLive } from "../../components/calls";
import { Meters } from "../../components/charts";
import { Badge, Button, Card, Confirm, Empty, ErrorBox, Field, Loading, Modal, PageTitle, Stat, useToast } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { dateTime, OUTCOME, utc, why } from "../../lib/format";
import type { Campaign, CampaignDetail, CampaignPreview } from "../../lib/types";
import { useData } from "../../lib/useData";

const YES = ["accepted", "frozen", "trainer_session", "renewed", "joined"];
const CHANNELS = {
  voice: { label: "Phone calls", icon: Phone },
  whatsapp: { label: "WhatsApp", icon: MessageCircle },
  auto: { label: "Whichever works", icon: Shuffle },
} as const;

export default function Campaigns() {
  const { me } = useAuth();
  const tz = me!.gym!.timezone;
  const list = useData<Campaign[]>("/campaigns", 8_000);
  const [params, setParams] = useSearchParams();

  return (
    <>
      <PageTitle
        title="Campaigns"
        action={
          <Button onClick={() => setParams({ new: "1" })}>
            <Plus className="size-4" /> New campaign
          </Button>
        }
      >
        A campaign works through everyone whose plan is ending, or everyone who wants to join, at the pace your rules allow. You see who'll be called before it starts.
      </PageTitle>

      {list.error ? (
        <ErrorBox retry={list.reload}>{list.error}</ErrorBox>
      ) : !list.data ? (
        <Loading />
      ) : !list.data.length ? (
        <Empty
          title="No campaigns yet"
          action={
            <Button onClick={() => setParams({ new: "1" })}>
              <Megaphone className="size-4" /> Start your first campaign
            </Button>
          }
        >
          Pick who to reach, preview the list, then let it run. Calls only go out inside your calling hours.
        </Empty>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {list.data.map((c) => {
            const live = c.live ?? 0;
            const running = live > 0 || (c.queued > 0 && utc(c.ends_at) > new Date());
            const done = c.total - c.queued - live;
            const Icon = CHANNELS[c.channel as keyof typeof CHANNELS]?.icon ?? Phone;
            return (
              <Link key={c.id} to={`/app/campaigns/${c.id}`} className="spotlight group block rounded-2xl border border-line bg-panel p-6 transition-transform hover:-translate-y-0.5">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="truncate text-lg font-semibold group-hover:text-accent">{c.name}</h2>
                    <p className="mt-1 flex items-center gap-1.5 text-xs text-muted">
                      <Icon className="size-3.5" aria-hidden /> Started {dateTime(c.created_at, tz)}
                    </p>
                  </div>
                  {running ? (
                    <Badge tone="accent">
                      <span className="live-dot size-1.5 rounded-full bg-accent" /> Running
                    </Badge>
                  ) : (
                    <Badge>Finished</Badge>
                  )}
                </div>
                <div className="mt-6 h-2 overflow-hidden rounded-full bg-white/6" title={`${done} of ${c.total} done`}>
                  <div className="h-full rounded-full bg-accent transition-[width] duration-700" style={{ width: `${c.total ? (done / c.total) * 100 : 0}%` }} />
                </div>
                <div className="mt-4 grid grid-cols-3 gap-3 text-sm">
                  <div>
                    <p className="text-xs text-muted">People</p>
                    <p className="mt-0.5 font-semibold">{c.total}</p>
                  </div>
                  <div>
                    <p className="text-xs text-muted">Still waiting</p>
                    <p className="mt-0.5 font-semibold">{c.queued}</p>
                  </div>
                  <div>
                    <p className="text-xs text-muted">Said yes</p>
                    <p className="mt-0.5 font-semibold text-accent">{c.said_yes}</p>
                  </div>
                </div>
              </Link>
            );
          })}
        </div>
      )}

      {params.get("new") === "1" && <NewCampaign onClose={() => setParams({})} />}
    </>
  );
}

/** What the number of days means, for the way they are contacted and this gym's own limit. */
function daysHint(days: number, channel: string, maxTries: number) {
  if (channel === "whatsapp") return "Each person gets one message. Anyone still waiting after this is skipped.";
  if (days === 1) return "Everyone is called once. Anyone who doesn't pick up isn't called again.";
  const limit = days > maxTries ? ` Your limit is ${maxTries} ${maxTries === 1 ? "try" : "tries"} per person, which you can change in Settings.` : "";
  return `Anyone who doesn't pick up is called again at the same time the next day you're open.${limit}`;
}

function NewCampaign({ onClose }: { onClose: () => void }) {
  const { me } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const today = new Date().toLocaleDateString("en-IN", { day: "numeric", month: "short" });
  const nameFor = (segment: string) => `${segment === "new" ? "Joining" : "Renewals"} ${today}`;
  const [form, setForm] = useState({ name: nameFor("both"), segment: "both", channel: "voice", runs_for_days: 3 });
  const [preview, setPreview] = useState<CampaignPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function send(isPreview: boolean) {
    setBusy(true);
    setError("");
    try {
      const r = await api<CampaignPreview>("/campaigns", "POST", { ...form, preview: isPreview });
      if (isPreview) setPreview(r);
      else {
        toast(`Campaign started: ${r.contacting.length} ${r.contacting.length === 1 ? "person" : "people"} in the queue`);
        navigate(`/app/campaigns/${r.campaign_id}`);
      }
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  return (
    <Modal title={preview ? "Check the list" : "New campaign"} onClose={onClose}>
      {!preview ? (
        <form
          className="space-y-5"
          onSubmit={(e) => {
            e.preventDefault();
            send(true);
          }}
        >
          <Field label="Name">
            <input className="field" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <fieldset>
            <legend className="mb-2 text-sm font-medium">Who to reach</legend>
            <div className="grid gap-2 sm:grid-cols-2">
              {[
                ["expiring", "Ending soon", "Plan ends in the coming days"],
                ["expired", "Just ended", "Ended in the last few days"],
                ["both", "Both", "Everyone around their end date"],
                ["new", "Want to join", "Asked about joining lately"],
              ].map(([value, label, hint]) => (
                <label
                  key={value}
                  className={`cursor-pointer rounded-xl border p-3 text-sm transition-colors ${form.segment === value ? "border-accent bg-accent/8" : "border-line hover:border-muted"}`}
                >
                  <input type="radio" name="segment" className="sr-only" checked={form.segment === value} onChange={() => setForm({ ...form, segment: value, name: form.name === nameFor(form.segment) ? nameFor(value) : form.name })} />
                  <span className="font-semibold">{label}</span>
                  <span className="mt-0.5 block text-xs text-muted">{hint}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset>
            <legend className="mb-2 text-sm font-medium">How</legend>
            <div className="grid gap-2 sm:grid-cols-3">
              {Object.entries(CHANNELS).map(([value, { label, icon: Icon }]) => (
                <label
                  key={value}
                  className={`flex cursor-pointer items-center gap-2 rounded-xl border p-3 text-sm font-semibold transition-colors ${form.channel === value ? "border-accent bg-accent/8" : "border-line hover:border-muted"}`}
                >
                  <input type="radio" name="channel" className="sr-only" checked={form.channel === value} onChange={() => setForm({ ...form, channel: value })} />
                  <Icon className={`size-4 ${form.channel === value ? "text-accent" : "text-muted"}`} aria-hidden /> {label}
                </label>
              ))}
            </div>
          </fieldset>
          <Field label="Keep trying for" hint={daysHint(form.runs_for_days, form.channel, me!.gym!.max_attempts)}>
            <select className="field" value={form.runs_for_days} onChange={(e) => setForm({ ...form, runs_for_days: Number(e.target.value) })}>
              {[1, 2, 3, 5, 7, 14].map((d) => (
                <option key={d} value={d}>
                  {d} day{d > 1 ? "s" : ""}
                </option>
              ))}
            </select>
          </Field>
          {error && <ErrorBox>{error}</ErrorBox>}
          <div className="flex justify-end gap-3 pt-1">
            <Button variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" busy={busy}>
              See who'll be contacted <ArrowRight className="size-4" />
            </Button>
          </div>
        </form>
      ) : (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-xl border border-accent/30 bg-accent/8 p-4">
              <p className="text-3xl font-semibold text-accent">{preview.contacting.length}</p>
              <p className="text-sm text-muted">will be contacted</p>
            </div>
            <div className="rounded-xl border border-line bg-ink p-4">
              <p className="text-3xl font-semibold">{preview.blocked.length}</p>
              <p className="text-sm text-muted">won't, by your rules</p>
            </div>
          </div>
          {preview.contacting.length > 0 && (
            <div>
              <h3 className="mb-2 text-sm font-semibold">Will be contacted</h3>
              <ul className="max-h-48 divide-y divide-line overflow-y-auto rounded-xl border border-line text-sm">
                {preview.contacting.map((c) => (
                  <li key={c.member_id} className="flex items-center justify-between gap-3 px-4 py-2.5">
                    <span>{c.name}</span>
                    {c.waiting_for ? (
                      <span className="flex items-center gap-1.5 text-xs text-muted">
                        <Clock className="size-3.5" aria-hidden /> {why(c.waiting_for)}, will wait
                      </span>
                    ) : (
                      <Badge tone="accent">{c.channel === "voice" ? "Call" : "WhatsApp"}</Badge>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {preview.blocked.length > 0 && (
            <div>
              <h3 className="mb-2 text-sm font-semibold">Won't be contacted</h3>
              <ul className="max-h-40 divide-y divide-line overflow-y-auto rounded-xl border border-line text-sm">
                {preview.blocked.map((b) => (
                  <li key={b.member_id} className="flex items-center justify-between gap-3 px-4 py-2.5">
                    <span>{b.name}</span>
                    <span className="text-right text-xs text-muted">{why(b.why)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {!preview.contacting.length && (
            <p className="rounded-xl border border-dashed border-line p-4 text-sm text-muted">
              Nobody can be contacted right now.{" "}
              {form.segment === "new" ? (
                <>
                  <Link to="/app/members?add=new" className="link">
                    Add someone who asked about joining
                  </Link>
                  , and tick that they agreed to calls.
                </>
              ) : (
                "Try “Both”, or check that members have agreed to calls."
              )}
            </p>
          )}
          {error && <ErrorBox>{error}</ErrorBox>}
          <div className="flex justify-between gap-3 pt-1">
            <Button variant="ghost" onClick={() => setPreview(null)}>
              <ArrowLeft className="size-4" /> Back
            </Button>
            <Button busy={busy} disabled={!preview.contacting.length} onClick={() => send(false)}>
              <Megaphone className="size-4" /> Start campaign
            </Button>
          </div>
        </div>
      )}
    </Modal>
  );
}

export function CampaignPage() {
  const { id } = useParams();
  const { me } = useAuth();
  const tz = me!.gym!.timezone;
  const toast = useToast();
  const detail = useData<CampaignDetail>(`/campaigns/${id}`, 4_000);
  const [stopping, setStopping] = useState(false);

  if (detail.error) return <ErrorBox retry={detail.reload}>{detail.error}</ErrorBox>;
  if (!detail.data) return <Loading />;
  const d = detail.data;
  const total = d.contacts.length;
  const waiting = d.status.queued ?? 0;
  const live = d.contacts.filter(isLive).length;
  const active = waiting + live > 0 && utc(d.ends_at) > new Date();
  const due = Math.min(...d.contacts.filter((c) => c.status === "queued").map((c) => (c.not_before ? utc(c.not_before).getTime() : 0)));
  const nextCall = waiting > 0 && due > Date.now() ? `next one ${dateTime(new Date(due).toISOString(), tz)}` : null;
  const yes = YES.reduce((n, o) => n + (d.outcomes[o] ?? 0), 0);
  const outcomes = Object.entries(d.outcomes)
    .sort((a, b) => b[1] - a[1])
    .map(([o, n]) => ({ label: OUTCOME[o]?.[0] ?? o, value: n }));

  return (
    <div className="animate-fade-up">
      <Link to="/app/campaigns" className="mb-4 inline-flex items-center gap-1.5 text-sm text-muted hover:text-accent">
        <ArrowLeft className="size-4" /> All campaigns
      </Link>
      <PageTitle
        title={d.name}
        action={
          active && (
            <Button variant="danger" onClick={() => setStopping(true)}>
              <Square className="size-4" /> Stop campaign
            </Button>
          )
        }
      >
        {CHANNELS[d.channel as keyof typeof CHANNELS]?.label ?? d.channel} · started {dateTime(d.created_at, tz)} ·{" "}
        {active ? `keeps trying until ${dateTime(d.ends_at, tz)}` : "finished"}
      </PageTitle>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="People" value={total} />
        <Stat label="Still waiting" value={waiting} sub={nextCall ?? (waiting ? "goes out as lines and hours allow" : "nobody left in the queue")} />
        <Stat label="On the line now" value={live} lit={live > 0} />
        <Stat label="Said yes" value={yes} lit={yes > 0} />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-[0.8fr_1.2fr]">
        <Card className="p-6">
          <h2 className="font-semibold">How calls ended</h2>
          <p className="mt-1 text-xs text-muted">Out of {total} {total === 1 ? "person" : "people"} in this campaign.</p>
          <div className="mt-6">
            {outcomes.length ? <Meters rows={outcomes} total={total} /> : <p className="text-sm text-muted">No results yet. They appear here as calls finish.</p>}
          </div>
        </Card>
        <Card className="overflow-hidden">
          <h2 className="px-6 pt-6 pb-3 font-semibold">Everyone in this campaign</h2>
          <ul className="divide-y divide-line border-t border-line">
            {d.contacts.map((c) => (
              <ContactRow key={c.id} c={c} />
            ))}
          </ul>
        </Card>
      </div>

      {stopping && (
        <Confirm
          title="Stop this campaign?"
          confirm="Stop it"
          onClose={() => setStopping(false)}
          onConfirm={async () => {
            try {
              const r = await api<{ cancelled: number }>(`/campaigns/${id}/stop`, "POST");
              toast(`Stopped. ${r.cancelled} waiting ${r.cancelled === 1 ? "call was" : "calls were"} cancelled.`);
              detail.reload();
            } catch (e) {
              toast((e as Error).message, false);
            }
          }}
        >
          Anyone still waiting won't be contacted by this campaign, and missed calls aren't made again. Calls already on the line finish normally.
        </Confirm>
      )}
    </div>
  );
}
