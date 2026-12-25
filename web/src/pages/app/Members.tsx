import { Ban, LogOut, MessageCircle, Phone, PhoneCall, Plus, Search, Sparkles, Unlock } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ContactRow } from "../../components/calls";
import { Badge, Button, Card, Check, Chips, Confirm, Empty, ErrorBox, Field, Loading, Modal, PageTitle, useToast } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { day, daysUntil, dueText, money, todayIn, why, type Tone } from "../../lib/format";
import type { Contact, Decision, Member, Plan } from "../../lib/types";
import { useData, useDebounced } from "../../lib/useData";

type Filter = "all" | "due" | "ended" | "hold" | "out" | "left";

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

/** "9876543210" and "91 98765 43210" both become +919876543210. */
const normalPhone = (v: string) => {
  const d = v.replace(/[\s()-]/g, "");
  if (/^\d{10}$/.test(d)) return `+91${d}`;
  if (/^91\d{10}$/.test(d)) return `+${d}`;
  return d;
};

function memberState(m: Member, days: number): [string, Tone] {
  if (m.opted_out) return ["Opted out", "bad"];
  if (m.status === "left") return ["Left", "muted"];
  if (m.on_hold) return ["On hold", "warn"];
  if (m.settled) return [why(m.settled), "good"];
  if (days < 0) return ["Plan ended", "muted"];
  return ["Active", "good"];
}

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

  const rows = (list.data ?? []).map((m) => ({ m, days: daysUntil(m.expiry_date, gym.timezone) }));
  const test: Record<Filter, (r: { m: Member; days: number }) => boolean> = {
    all: () => true,
    due: ({ m, days }) => m.status === "active" && !m.opted_out && days >= 0 && days <= gym.days_before_expiry,
    ended: ({ days }) => days < 0,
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
        Everyone at {gym.name}. Open a member to see their calls, change their plan, or call them now.
      </PageTitle>

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Chips
          value={filter}
          onChange={setFilter}
          options={[
            ["all", "All", count("all")],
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

      {list.error ? (
        <ErrorBox retry={list.reload}>{list.error}</ErrorBox>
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
          Add members with their plan's end date, and whether they agreed to calls. Or add sample members from the Overview page.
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
                  const dueTone = days < 0 ? "text-muted" : days <= 2 ? "text-warn" : days <= gym.days_before_expiry ? "text-accent" : "text-muted";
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
                              Ends {day(m.expiry_date)} · {dueText(days)}
                            </span>
                          </div>
                        </div>
                      </td>
                      <td className="hidden px-5 py-3 text-muted md:table-cell">{m.plan}</td>
                      <td className="hidden px-5 py-3 whitespace-nowrap sm:table-cell">
                        <span className="block">{day(m.expiry_date)}</span>
                        <span className={`text-xs ${dueTone}`}>{dueText(days)}</span>
                      </td>
                      <td className="hidden px-5 py-3 text-muted lg:table-cell">{m.visits_last_30_days}</td>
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
      {params.get("add") === "1" && (
        <AddMember
          plans={plans.data ?? []}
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
  const [renewal, setRenewal] = useState<{ expiry_date: string; plan_id: number } | null>(null);

  async function act(name: string, path: string, method: string, body?: unknown, done?: string) {
    setBusy(name);
    try {
      await api(path, method, body);
      if (done) toast(done);
      member.reload();
      history.reload();
      can.reload();
      onChange();
    } catch (e) {
      toast((e as Error).message, false);
    }
    setBusy("");
  }

  const m = member.data;
  const days = m ? daysUntil(m.expiry_date, gym.timezone) : 0;
  const voice = can.data?.voice;

  return (
    <Modal title="Member" side onClose={onClose}>
      {member.error ? (
        <ErrorBox>{member.error}</ErrorBox>
      ) : !m ? (
        <Loading />
      ) : (
        <div className="space-y-6">
          <div className="flex items-center gap-4">
            <Avatar name={m.name} big />
            <div className="min-w-0">
              <h3 className="truncate text-xl font-semibold">{m.name}</h3>
              <p className="text-sm text-muted">
                {m.phone} · {m.visits_last_30_days} visits in 30 days
              </p>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-xl border border-line bg-ink p-4">
              <p className="text-xs text-muted">Plan</p>
              <p className="mt-1 font-semibold">{m.plan}</p>
            </div>
            <div className="rounded-xl border border-line bg-ink p-4">
              <p className="text-xs text-muted">Ends</p>
              <p className="mt-1 font-semibold">{day(m.expiry_date)}</p>
              <p className={`text-xs ${days < 0 ? "text-muted" : days <= 2 ? "text-warn" : "text-muted"}`}>{dueText(days)}</p>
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
              <p className="font-semibold text-good">This renewal is settled: {why(m.settled).toLowerCase()}</p>
              <p className="mt-1 text-text/70">No more renewal calls until their plan has a new end date.</p>
            </div>
          )}

          <div>
            <Button className="w-full" size="lg" disabled={!voice?.allowed} busy={busy === "call"} onClick={() => act("call", "/contacts", "POST", { member_id: id, channel: "voice" }, `Calling ${m.name.split(" ")[0]} in a moment`)}>
              <PhoneCall className="size-4.5" /> Call now
            </Button>
            {voice && !voice.allowed && <p className="mt-2 text-center text-xs text-muted">Can't call right now: {why(voice.code).toLowerCase()}.</p>}
          </div>

          <section className="rounded-xl border border-line p-4">
            <div className="flex items-center justify-between gap-3">
              <div>
                <h4 className="text-sm font-semibold">Renewed at the desk?</h4>
                <p className="text-xs text-muted">Set the new end date, so the reminder calls stop.</p>
              </div>
              {!renewal && (
                <Button size="sm" variant="secondary" onClick={() => setRenewal({ expiry_date: m.expiry_date, plan_id: m.plan_id })}>
                  Update
                </Button>
              )}
            </div>
            {renewal && (
              <form
                className="mt-4 grid gap-3 sm:grid-cols-2"
                onSubmit={async (e) => {
                  e.preventDefault();
                  await act("renew", `/members/${id}`, "PATCH", renewal, "Plan updated");
                  setRenewal(null);
                }}
              >
                <Field label="New end date">
                  <input className="field" type="date" required value={renewal.expiry_date} onChange={(e) => setRenewal({ ...renewal, expiry_date: e.target.value })} />
                </Field>
                <Field label="Plan">
                  <select className="field" value={renewal.plan_id} onChange={(e) => setRenewal({ ...renewal, plan_id: Number(e.target.value) })}>
                    {plans.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} · {money(p.price)}
                      </option>
                    ))}
                  </select>
                </Field>
                <div className="flex gap-2 sm:col-span-2">
                  <Button type="submit" size="sm" busy={busy === "renew"}>
                    Save
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setRenewal(null)}>
                    Cancel
                  </Button>
                </div>
              </form>
            )}
          </section>

          <section className="space-y-3 rounded-xl border border-line p-4">
            <h4 className="text-sm font-semibold">They agreed to</h4>
            <Check
              label="Phone calls about renewals"
              checked={m.consent_voice}
              onChange={(v) => act("consent", `/members/${id}`, "PATCH", { consent_voice: v }, v ? "Saved: agreed to calls" : "Saved: no calls")}
            />
            <Check
              label="WhatsApp messages about renewals"
              checked={m.consent_whatsapp}
              onChange={(v) => act("consent", `/members/${id}`, "PATCH", { consent_whatsapp: v }, v ? "Saved: agreed to WhatsApp" : "Saved: no WhatsApp")}
            />
            <p className="text-xs text-muted">Only tick these when the member has said yes. Each change is kept on record.</p>
          </section>

          <section>
            <h4 className="mb-3 text-sm font-semibold">Calls and messages</h4>
            {history.data?.length ? (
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
            {m.status !== "left" && (
              <Button size="sm" variant="ghost" onClick={() => setConfirm("left")}>
                <LogOut className="size-4" /> Mark as left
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
          title="Mark as left?"
          confirm="Mark as left"
          onClose={() => setConfirm(null)}
          onConfirm={() => act("left", `/members/${id}/left`, "POST", undefined, `${m.name} marked as left`)}
        >
          Any waiting calls for {m.name} are cancelled, and no new ones are made.
        </Confirm>
      )}
    </Modal>
  );
}

function AddMember({ plans, onClose, onAdded }: { plans: Plan[]; onClose: () => void; onAdded: (m: Member) => void }) {
  const { me } = useAuth();
  const toast = useToast();
  const [form, setForm] = useState({
    name: "",
    phone: "",
    plan_id: 0,
    expiry_date: todayIn(me!.gym!.timezone),
    visits_last_30_days: 0,
    consent_voice: false,
    consent_whatsapp: false,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (patch: Partial<typeof form>) => setForm((f) => ({ ...f, ...patch }));
  const planId = form.plan_id || plans[0]?.id || 0;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const m = await api<Member>("/members", "POST", { ...form, name: form.name.trim(), phone: normalPhone(form.phone), plan_id: planId });
      toast(`${m.name} added`);
      onAdded(m);
    } catch (err) {
      setError((err as Error).message);
    }
    setBusy(false);
  }

  return (
    <Modal title="Add member" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Name">
          <input className="field" required autoFocus value={form.name} onChange={(e) => set({ name: e.target.value })} />
        </Field>
        <Field label="Mobile number" hint="Ten digits are taken as an Indian number. Otherwise start with + and the country code.">
          <input className="field" type="tel" required inputMode="tel" placeholder="98765 43210" value={form.phone} onChange={(e) => set({ phone: e.target.value })} />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Plan">
            <select className="field" value={planId} onChange={(e) => set({ plan_id: Number(e.target.value) })}>
              {plans.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Plan ends on">
            <input className="field" type="date" required value={form.expiry_date} onChange={(e) => set({ expiry_date: e.target.value })} />
          </Field>
        </div>
        <Field label="Visits in the last 30 days" hint="Regulars can be offered a longer plan.">
          <input className="field" type="number" min={0} max={60} value={form.visits_last_30_days} onChange={(e) => set({ visits_last_30_days: Number(e.target.value) })} />
        </Field>
        <div className="space-y-2.5 rounded-xl border border-line p-4">
          <p className="text-sm font-medium">They agreed to</p>
          <Check label="Phone calls about renewals" checked={form.consent_voice} onChange={(v) => set({ consent_voice: v })} />
          <Check label="WhatsApp messages about renewals" checked={form.consent_whatsapp} onChange={(v) => set({ consent_whatsapp: v })} />
        </div>
        {error && <ErrorBox>{error}</ErrorBox>}
        <div className="flex justify-end gap-3 pt-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" busy={busy}>
            <Sparkles className="size-4" /> Add member
          </Button>
        </div>
      </form>
    </Modal>
  );
}
