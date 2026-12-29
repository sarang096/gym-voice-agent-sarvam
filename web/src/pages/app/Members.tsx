import { Ban, LogOut, MessageCircle, Phone, PhoneCall, Plus, Search, Sparkles, Unlock } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ContactRow } from "../../components/calls";
import { Badge, Button, Card, Check, Chips, Confirm, Empty, ErrorBox, Field, Loading, Modal, PageTitle, useToast } from "../../components/ui";
import { api, errorText } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { addDays, agoText, day, daysUntil, dueText, midSentence, money, todayIn, why, type Tone } from "../../lib/format";
import type { Contact, Decision, Member, Plan } from "../../lib/types";
import { useData, useDebounced } from "../../lib/useData";
import { useForm } from "../../lib/useForm";

type Filter = "all" | "new" | "due" | "ended" | "hold" | "out" | "left";

const initials = (name: string) =>
  name
    .split(/\s+/)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join("");

export function Avatar({ name, big }: { name: string; big?: boolean }) {
  return (
    <span className={`grid shrink-0 place-items-center rounded-full bg-raised font-semibold text-muted ${big ? "size-14 text-lg" : "size-9 text-xs"}`}>
      {initials(name)}
    </span>
  );
}

function memberState(m: Member, days: number): [string, Tone] {
  if (m.opted_out) return ["Opted out", "bad"];
  if (m.status === "left") return ["Left", "muted"];
  if (m.on_hold) return ["On hold", "warn"];
  if (m.settled) return [why(m.settled), "good"];
  if (m.status === "new") return ["Wants to join", "accent"];
  if (days < 0) return ["Plan ended", "muted"];
  return ["Active", "good"];
}

/** What they agreed to be contacted about. Someone new can become a member, so theirs covers renewals too. */
const agreedTo = (isNew: boolean) => (isNew ? "about joining, and later about renewals" : "about renewals");

export default function Members() {
  const { me } = useAuth();
  const gym = me!.gym!;
  const { id } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState("");
  const query = useDebounced(q.trim());
  const [filter, setFilter] = useState<Filter>("all");
  const list = useData<Member[]>(`/members?limit=500${query ? `&q=${encodeURIComponent(query)}` : ""}`);
  const plans = useData<Plan[]>("/plans");
  const error = list.error || plans.error;
  const reload = () => {
    list.reload();
    plans.reload();
  };

  const rows = (list.data ?? []).map((m) => ({ m, days: daysUntil(m.expiry_date, gym.timezone) }));
  const test: Record<Filter, (r: { m: Member; days: number }) => boolean> = {
    all: () => true,
    new: ({ m }) => m.status === "new",
    due: ({ m, days }) => m.status === "active" && !m.opted_out && days >= 0 && days <= gym.days_before_expiry,
    ended: ({ m, days }) => m.status !== "new" && days < 0,
    hold: ({ m }) => Boolean(m.on_hold),
    out: ({ m }) => m.opted_out,
    left: ({ m }) => m.status === "left",
  };
  const shown = rows.filter(test[filter]);
  const count = (f: Filter) => rows.filter(test[f]).length;

  return (
    <>
      <PageTitle
        title="Members"
        action={
          <Button onClick={() => setParams({ add: "1" })}>
            <Plus className="size-4" /> Add member
          </Button>
        }
      >
        Everyone at {gym.name}, and people who want to join. Open someone to see their calls, change their plan, or call them now.
      </PageTitle>

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Chips
          value={filter}
          onChange={setFilter}
          options={[
            ["all", "All", count("all")],
            ["new", "Want to join", count("new")],
            ["due", "Ending soon", count("due")],
            ["ended", "Ended", count("ended")],
            ["hold", "On hold", count("hold")],
            ["out", "Opted out", count("out")],
            ["left", "Left", count("left")],
          ]}
        />
        <label className="relative w-full sm:w-64">
          <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" aria-hidden />
          <input className="field pl-9" type="search" placeholder="Search name or phone" aria-label="Search members" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
      </div>

      {error ? (
        <ErrorBox retry={reload}>{error}</ErrorBox>
      ) : !list.data ? (
        <Loading />
      ) : !list.data.length && !query ? (
        <Empty
          title="No members yet"
          action={
            <Button onClick={() => setParams({ add: "1" })}>
              <Plus className="size-4" /> Add your first member
            </Button>
          }
        >
          Add members with their plan's end date, or people who want to join, and whether they agreed to calls. Or add sample members from the Overview page.
        </Empty>
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-line text-xs text-muted">
                <tr>
                  <th className="px-4 py-3 font-medium sm:px-5">Member</th>
                  <th className="hidden px-5 py-3 font-medium md:table-cell">Plan</th>
                  <th className="hidden px-5 py-3 font-medium sm:table-cell">Plan ends</th>
                  <th className="hidden px-5 py-3 font-medium lg:table-cell">Visits (30 days)</th>
                  <th className="hidden px-5 py-3 font-medium sm:table-cell">Agreed to</th>
                  <th className="px-4 py-3 font-medium sm:px-5">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {shown.map(({ m, days }) => {
                  const [state, tone] = memberState(m, days);
                  const isNew = m.status === "new";
                  const dueTone = isNew ? (days >= -gym.days_after_expiry ? "text-accent" : "text-muted") : days < 0 ? "text-muted" : days <= 2 ? "text-warn" : days <= gym.days_before_expiry ? "text-accent" : "text-muted";
                  return (
                    <tr
                      key={m.id}
                      onClick={() => navigate(`/app/members/${m.id}`)}
                      className="group cursor-pointer transition-colors hover:bg-accent/4"
                    >
                      <td className="px-4 py-3 sm:px-5">
                        <div className="flex items-center gap-3">
                          <span className="max-sm:hidden">
                            <Avatar name={m.name} />
                          </span>
                          <div className="min-w-0">
                            <Link to={`/app/members/${m.id}`} className="block truncate font-medium group-hover:text-accent" onClick={(e) => e.stopPropagation()}>
                              {m.name}
                            </Link>
                            <span className="block text-xs text-muted">{m.phone}</span>
                            {/* phones have no room for the "Plan ends" column */}
                            <span className={`mt-0.5 block text-xs sm:hidden ${dueTone}`}>
                              {isNew ? `Asked ${agoText(days)}` : `Ends ${day(m.expiry_date)} · ${dueText(days)}`}
                            </span>
                          </div>
                        </div>
                      </td>
                      <td className="hidden px-5 py-3 text-muted md:table-cell">
                        {m.plan}
                        {isNew && <span className="block text-xs">to offer first</span>}
                      </td>
                      <td className="hidden px-5 py-3 whitespace-nowrap sm:table-cell">
                        <span className="block">{day(m.expiry_date)}</span>
                        <span className={`text-xs ${dueTone}`}>{isNew ? `asked ${agoText(days)}` : dueText(days)}</span>
                      </td>
                      <td className="hidden px-5 py-3 text-muted lg:table-cell">{isNew ? "–" : m.visits_last_30_days}</td>
                      <td className="hidden px-5 py-3 sm:table-cell">
                        <span className="flex gap-1.5">
                          <Phone className={`size-4 ${m.consent_voice ? "text-accent" : "text-muted/30"}`} aria-label={m.consent_voice ? "Calls: yes" : "Calls: no"} />
                          <MessageCircle className={`size-4 ${m.consent_whatsapp ? "text-accent" : "text-muted/30"}`} aria-label={m.consent_whatsapp ? "WhatsApp: yes" : "WhatsApp: no"} />
                        </span>
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap sm:px-5">
                        <Badge tone={tone}>{state}</Badge>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {!shown.length && <p className="px-5 py-10 text-center text-sm text-muted">Nobody matches. Try another filter or search.</p>}
        </Card>
      )}

      {id && <MemberPanel key={id} id={Number(id)} plans={plans.data ?? []} onChange={list.reload} onClose={() => navigate("/app/members")} />}
      {params.get("add") && plans.data && (
        <AddMember
          plans={plans.data}
          startNew={params.get("add") === "new"}
          onClose={() => setParams({})}
          onAdded={(m) => {
            list.reload();
            navigate(`/app/members/${m.id}`);
          }}
        />
      )}
    </>
  );
}

function MemberPanel({ id, plans, onChange, onClose }: { id: number; plans: Plan[]; onChange: () => void; onClose: () => void }) {
  const { me } = useAuth();
  const gym = me!.gym!;
  const toast = useToast();
  const member = useData<Member>(`/members/${id}`);
  const history = useData<Contact[]>(`/members/${id}/history`, 5_000);
  const can = useData<Record<string, Decision>>(`/members/${id}/can-contact`);
  const [confirm, setConfirm] = useState<"optout" | "left" | null>(null);
  const [busy, setBusy] = useState("");
  const [desk, setDesk] = useState(false);

  async function change(path: string, method: string, body?: unknown, done?: string) {
    await api(path, method, body);
    if (done) toast(done);
    member.reload();
    history.reload();
    can.reload();
    onChange();
  }

  /** For the buttons and boxes that save with one click. */
  async function act(name: string, ...what: Parameters<typeof change>) {
    setBusy(name);
    try {
      await change(...what);
    } catch (e) {
      toast(errorText(e), false);
      can.reload(); // the rules may have changed since the panel was opened
    }
    setBusy("");
  }

  async function remove(name: string) {
    try {
      await api(`/members/${id}/left`, "POST");
      toast(`${name} was removed`);
      onChange();
      onClose();
    } catch (e) {
      toast(errorText(e), false);
    }
  }

  const m = member.data;
  const days = m ? daysUntil(m.expiry_date, gym.timezone) : 0;
  const voice = can.data?.voice;
  const isNew = m?.status === "new";
  const firstName = m?.name.split(" ")[0];
  const today = todayIn(gym.timezone);
  const saidYes = m?.settled === "awaiting_payment";

  return (
    <Modal title={isNew ? "Wants to join" : "Member"} side onClose={onClose}>
      {member.error ? (
        <ErrorBox retry={member.reload}>{member.error}</ErrorBox>
      ) : !m ? (
        <Loading />
      ) : (
        <div className="space-y-6">
          <div className="flex items-center gap-4">
            <Avatar name={m.name} big />
            <div className="min-w-0">
              <h3 className="truncate text-xl font-semibold">{m.name}</h3>
              <p className="text-sm text-muted">
                {m.phone} · {isNew ? "not a member yet" : `${m.visits_last_30_days} visits in 30 days`}
              </p>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-xl border border-line bg-ink p-4">
              <p className="text-xs text-muted">{isNew ? "Plan to offer first" : "Plan"}</p>
              {isNew ? (
                <select
                  className="field mt-1.5 px-2 py-1.5 text-sm font-semibold"
                  aria-label="Plan to offer first"
                  value={m.plan_id}
                  onChange={(e) => act("plan", `/members/${id}`, "PATCH", { plan_id: Number(e.target.value) }, "Saved: the agent starts with this plan")}
                >
                  {plans.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              ) : (
                <p className="mt-1 font-semibold">{m.plan}</p>
              )}
            </div>
            <div className="rounded-xl border border-line bg-ink p-4">
              <p className="text-xs text-muted">{isNew ? "Asked about joining" : "Ends"}</p>
              <p className="mt-1 font-semibold">{day(m.expiry_date)}</p>
              <p className={`text-xs ${!isNew && days >= 0 && days <= 2 ? "text-warn" : "text-muted"}`}>{isNew ? agoText(days) : dueText(days)}</p>
            </div>
          </div>

          {m.opted_out && (
            <div className="rounded-xl border border-bad/30 bg-bad/8 p-4 text-sm text-bad">
              <p className="font-semibold">Asked not to be contacted</p>
              <p className="mt-1 text-bad/80">Nothing goes out on any channel. Only they can undo this, by sending START.</p>
            </div>
          )}
          {m.on_hold && (
            <div className="rounded-xl border border-warn/30 bg-warn/8 p-4 text-sm">
              <p className="font-semibold text-warn">On hold</p>
              <p className="mt-1 text-text/80">{m.on_hold}</p>
              <Button size="sm" variant="secondary" className="mt-3" busy={busy === "hold"} onClick={() => act("hold", `/members/${id}/release-hold`, "POST", undefined, "Hold released")}>
                <Unlock className="size-4" /> I've dealt with it, release the hold
              </Button>
            </div>
          )}
          {m.settled && !m.opted_out && (
            <div className="rounded-xl border border-good/25 bg-good/8 p-4 text-sm">
              <p className="font-semibold text-good">
                {isNew ? "They gave an answer" : "This renewal is settled"}: {midSentence(why(m.settled))}
              </p>
              <p className="mt-1 text-text/70">
                {!isNew ? (
                  "No more renewal calls until their plan has a new end date."
                ) : saidYes ? (
                  <>
                    Mark it paid under{" "}
                    <Link to="/app/attention" className="link">
                      Needs you
                    </Link>{" "}
                    once you have the money. That makes them a member.
                  </>
                ) : (
                  "No more calls about joining, unless they ask again."
                )}
              </p>
            </div>
          )}
          {isNew && !m.opted_out && !saidYes && (m.settled || days < -gym.days_after_expiry) && (
            <Button className="w-full" variant="secondary" busy={busy === "again"} onClick={() => act("again", `/members/${id}`, "PATCH", { expiry_date: today }, `${firstName} can be called about joining again`)}>
              They asked about joining again
            </Button>
          )}

          <div>
            <Button className="w-full" size="lg" disabled={!voice?.allowed} busy={busy === "call"} onClick={() => act("call", "/contacts", "POST", { member_id: id, channel: "voice" }, `Calling ${firstName} in a moment`)}>
              <PhoneCall className="size-4.5" /> Call now
            </Button>
            {voice && !voice.allowed && <p className="mt-2 text-center text-xs text-muted">Can't call right now: {midSentence(why(voice.code))}.</p>}
            {can.error && (
              <div className="mt-2">
                <ErrorBox retry={can.reload}>{can.error}</ErrorBox>
              </div>
            )}
          </div>

          <section className="rounded-xl border border-line p-4">
            <div className="flex items-center justify-between gap-3">
              <div>
                <h4 className="text-sm font-semibold">{isNew ? "Joined at the desk?" : "Renewed at the desk?"}</h4>
                <p className="text-xs text-muted">{isNew ? "Set their plan, and they become a member." : "Set the new end date, so the reminder calls stop."}</p>
              </div>
              {!desk && (
                <Button size="sm" variant="secondary" onClick={() => setDesk(true)}>
                  {isNew ? "They joined" : "Update"}
                </Button>
              )}
            </div>
            {desk && (
              <DeskForm
                m={m}
                plans={plans}
                onClose={() => setDesk(false)}
                onSave={async (paid) => {
                  await change(`/members/${id}`, "PATCH", isNew ? { ...paid, status: "active" } : paid, isNew ? `${firstName} is now a member` : "Plan updated");
                  setDesk(false);
                }}
              />
            )}
          </section>

          <section className="space-y-3 rounded-xl border border-line p-4">
            <h4 className="text-sm font-semibold">They agreed to</h4>
            <Check
              label={`Phone calls ${agreedTo(isNew)}`}
              checked={m.consent_voice}
              onChange={(v) => act("consent", `/members/${id}`, "PATCH", { consent_voice: v }, v ? "Saved: agreed to calls" : "Saved: no calls")}
            />
            <Check
              label={`WhatsApp messages ${agreedTo(isNew)}`}
              checked={m.consent_whatsapp}
              onChange={(v) => act("consent", `/members/${id}`, "PATCH", { consent_whatsapp: v }, v ? "Saved: agreed to WhatsApp" : "Saved: no WhatsApp")}
            />
            <p className="text-xs text-muted">Only tick these when {isNew ? "they have" : "the member has"} said yes. Each change is kept on record.</p>
          </section>

          <section>
            <h4 className="mb-3 text-sm font-semibold">Calls and messages</h4>
            {history.error ? (
              <ErrorBox retry={history.reload}>{history.error}</ErrorBox>
            ) : !history.data ? (
              <Loading />
            ) : history.data.length ? (
              <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line">
                {history.data.map((c) => (
                  <ContactRow key={c.id} c={c} showMember={false} />
                ))}
              </ul>
            ) : (
              <p className="rounded-xl border border-dashed border-line px-4 py-6 text-center text-sm text-muted">No calls or messages yet.</p>
            )}
          </section>

          <section className="flex flex-wrap gap-2 border-t border-line pt-5">
            {(!isNew || !m.settled || saidYes) && (
              <Button size="sm" variant="ghost" onClick={() => setConfirm("left")}>
                <LogOut className="size-4" /> {isNew ? "Not joining" : m.status === "left" ? "Remove from the list" : "They left"}
              </Button>
            )}
            {!m.opted_out && (
              <Button size="sm" variant="danger" onClick={() => setConfirm("optout")}>
                <Ban className="size-4" /> Never contact again
              </Button>
            )}
          </section>
        </div>
      )}

      {confirm === "optout" && m && (
        <Confirm
          title="Never contact again?"
          confirm="Yes, opt them out"
          onClose={() => setConfirm(null)}
          onConfirm={() => act("optout", `/members/${id}/opt-out`, "POST", undefined, `${m.name} won't be contacted again`)}
        >
          {m.name} will get no more calls or messages from {gym.name}, on any channel. Only they can undo this, by sending START.
        </Confirm>
      )}
      {confirm === "left" && m && (
        <Confirm
          title={isNew ? "Not joining?" : `Remove ${m.name}?`}
          confirm={isNew ? "Yes, stop calling" : "Yes, remove them"}
          onClose={() => setConfirm(null)}
          onConfirm={() => (isNew ? act("left", `/members/${id}/left`, "POST", undefined, `No more calls to ${firstName} about joining`) : remove(m.name))}
        >
          {isNew
            ? `Any waiting calls for ${m.name} are cancelled, and no new ones are made. If they ask again later, you can restart it here.`
            : `${m.name} is deleted with their calls, transcripts, offers and payments, and this can't be undone. After that, the number can be used for someone else.`}
        </Confirm>
      )}
    </Modal>
  );
}

/** They paid at the front desk: a member's new end date, or the first plan of someone new. */
function DeskForm({ m, plans, onSave, onClose }: { m: Member; plans: Plan[]; onSave: (paid: { plan_id: number; expiry_date: string }) => Promise<void>; onClose: () => void }) {
  const { me } = useAuth();
  const isNew = m.status === "new";
  const firstEnd = (planId: number) => addDays(todayIn(me!.gym!.timezone), plans.find((p) => p.id === planId)?.duration_days ?? 30);
  const [paid, setPaid] = useState({ plan_id: m.plan_id, expiry_date: isNew ? firstEnd(m.plan_id) : m.expiry_date });
  const { busy, error, fields, run } = useForm("plan_id", "expiry_date");

  return (
    <form className="mt-4 grid gap-3 sm:grid-cols-2" onSubmit={run(() => onSave(paid))}>
      <Field label="Plan" error={fields.plan_id}>
        <select
          className="field"
          value={paid.plan_id}
          onChange={(e) => setPaid({ plan_id: Number(e.target.value), expiry_date: isNew ? firstEnd(Number(e.target.value)) : paid.expiry_date })}
        >
          {plans.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} · {money(p.price)}
            </option>
          ))}
        </select>
      </Field>
      <Field label={isNew ? "Ends on" : "New end date"} error={fields.expiry_date}>
        <input className="field" type="date" required value={paid.expiry_date} onChange={(e) => setPaid({ ...paid, expiry_date: e.target.value })} />
      </Field>
      {error && (
        <div className="sm:col-span-2">
          <ErrorBox>{error}</ErrorBox>
        </div>
      )}
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" size="sm" busy={busy}>
          {isNew ? "Make them a member" : "Save"}
        </Button>
        <Button size="sm" variant="ghost" onClick={onClose}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function AddMember({ plans, startNew, onClose, onAdded }: { plans: Plan[]; startNew: boolean; onClose: () => void; onAdded: (m: Member) => void }) {
  const { me } = useAuth();
  const toast = useToast();
  const [isNew, setIsNew] = useState(startNew);
  const [form, setForm] = useState({
    name: "",
    phone: "",
    plan_id: 0,
    expiry_date: todayIn(me!.gym!.timezone),
    visits_last_30_days: 0,
    consent_voice: false,
    consent_whatsapp: false,
  });
  const { busy, error, fields, run } = useForm("name", "phone", "plan_id", "expiry_date", "visits_last_30_days");
  const set = (patch: Partial<typeof form>) => setForm((f) => ({ ...f, ...patch }));
  // someone new is offered a plan for the whole day first, not the off-peak one
  const planId = form.plan_id || ((isNew && plans.find((p) => !p.off_peak)) || plans[0])?.id || 0;

  const submit = run(async () => {
    const { expiry_date, visits_last_30_days, ...person } = { ...form, name: form.name.trim(), plan_id: planId };
    const m = await api<Member>("/members", "POST", isNew ? { ...person, status: "new" } : { ...person, expiry_date, visits_last_30_days });
    toast(`${m.name} added`);
    onAdded(m);
  });

  return (
    <Modal title={isNew ? "Add someone who wants to join" : "Add member"} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <Chips
          value={isNew ? "new" : "active"}
          onChange={(v) => {
            setIsNew(v === "new");
            set({ plan_id: 0 });
          }}
          options={[
            ["active", "Already a member"],
            ["new", "Wants to join"],
          ]}
        />
        {isNew && <p className="text-sm text-muted">For someone who asked about joining. The agent calls them about it, and they become a member once you mark their plan as paid.</p>}
        <Field label="Name" error={fields.name}>
          <input className="field" required autoFocus value={form.name} onChange={(e) => set({ name: e.target.value })} />
        </Field>
        <Field label="Mobile number" hint="Ten digits are taken as an Indian number. Otherwise start with + and the country code." error={fields.phone}>
          <input className="field" type="tel" required inputMode="tel" placeholder="98765 43210" value={form.phone} onChange={(e) => set({ phone: e.target.value })} />
        </Field>
        <div className={isNew ? "" : "grid gap-4 sm:grid-cols-2"}>
          <Field label={isNew ? "Plan to offer first" : "Plan"} hint={isNew && "The agent can tell them about your other plans too, if they ask."} error={fields.plan_id}>
            <select className="field" value={planId} onChange={(e) => set({ plan_id: Number(e.target.value) })}>
              {plans.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                  {isNew && ` · ${money(p.price)}`}
                </option>
              ))}
            </select>
          </Field>
          {!isNew && (
            <Field label="Plan ends on" error={fields.expiry_date}>
              <input className="field" type="date" required value={form.expiry_date} onChange={(e) => set({ expiry_date: e.target.value })} />
            </Field>
          )}
        </div>
        {!isNew && (
          <Field label="Visits in the last 30 days" hint="Regulars can be offered a longer plan." error={fields.visits_last_30_days}>
            <input className="field" type="number" min={0} max={60} value={form.visits_last_30_days} onChange={(e) => set({ visits_last_30_days: Number(e.target.value) })} />
          </Field>
        )}
        <div className="space-y-2.5 rounded-xl border border-line p-4">
          <p className="text-sm font-medium">They agreed to</p>
          <Check label={`Phone calls ${agreedTo(isNew)}`} checked={form.consent_voice} onChange={(v) => set({ consent_voice: v })} />
          <Check label={`WhatsApp messages ${agreedTo(isNew)}`} checked={form.consent_whatsapp} onChange={(v) => set({ consent_whatsapp: v })} />
        </div>
        {error && <ErrorBox>{error}</ErrorBox>}
        <div className="flex justify-end gap-3 pt-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" busy={busy}>
            <Sparkles className="size-4" /> {isNew ? "Add them" : "Add member"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
