import { LogOut, Save } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Button, Card, ErrorBox, Field, PageTitle, useToast } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { hour, WEEKDAYS } from "../../lib/format";
import type { Gym } from "../../lib/types";
import { useForm } from "../../lib/useForm";

function Block({ title, hint, children }: { title: string; hint: string; children: ReactNode }) {
  return (
    <Card className="grid gap-6 p-6 lg:grid-cols-[16rem_1fr]">
      <div>
        <h2 className="font-semibold">{title}</h2>
        <p className="mt-1 text-sm text-muted">{hint}</p>
      </div>
      <div className="space-y-4">{children}</div>
    </Card>
  );
}

const NUMBERS: [keyof Gym, string, string, number, number][] = [
  ["days_before_expiry", "Start calling, days before the plan ends", "Nobody is called earlier than this.", 0, 60],
  ["days_after_expiry", "Keep trying, days after it ended", "After this, it's a win-back, not a renewal. For someone new, it counts from the day they asked to join.", 0, 60],
  ["min_gap_hours", "Hours between two contacts", "After a call they answered, or a WhatsApp message. A missed call can be made again the next day.", 0, 720],
  ["max_attempts", "Most tries per renewal", "Missed calls count too. Then it stops, whatever the result.", 1, 10],
  ["max_callbacks", "Callbacks a member can ask for", "Per renewal, when they say “call me later”.", 0, 10],
];

export default function Settings() {
  const { me, refreshMe, signOut } = useAuth();
  const gym = me!.gym!;
  const toast = useToast();
  const zones = useMemo(() => {
    const all = Intl.supportedValuesOf?.("timeZone") ?? [];
    return all.includes(gym.timezone) ? all : [gym.timezone, ...all];
  }, [gym.timezone]);
  const [form, setForm] = useState<Gym>(gym);
  const { busy, error, fields, run } = useForm("name", "timezone", "call_start_hour", "call_end_hour", "max_concurrent_calls", ...NUMBERS.map(([key]) => key));
  const set = (patch: Partial<Gym>) => setForm((f) => ({ ...f, ...patch }));
  const changed = JSON.stringify(form) !== JSON.stringify(gym);

  const save = run(async () => {
    const { id: _id, platform_max_concurrent_calls: _max, ...body } = form;
    await api("/gym", "PATCH", { ...body, name: body.name.trim() });
    await refreshMe();
    toast("Settings saved");
  });

  return (
    <form onSubmit={save}>
      <PageTitle
        title="Settings"
        action={
          <Button type="submit" busy={busy} disabled={!changed}>
            <Save className="size-4" /> Save changes
          </Button>
        }
      >
        Your gym's own rules. Every call is checked against them at the moment it goes out.
      </PageTitle>
      {error && (
        <div className="mb-4">
          <ErrorBox>{error}</ErrorBox>
        </div>
      )}

      <div className="space-y-4">
        <Block title="Your gym" hint="The agent says the name on every call.">
          <Field label="Gym name" error={fields.name}>
            <input className="field" required minLength={2} maxLength={80} value={form.name} onChange={(e) => set({ name: e.target.value })} />
          </Field>
          <Field label="Timezone" hint="Calling hours and dates follow this clock." error={fields.timezone}>
            <select className="field" value={form.timezone} onChange={(e) => set({ timezone: e.target.value })}>
              {zones.map((z) => (
                <option key={z} value={z}>
                  {z.replace(/_/g, " ")}
                </option>
              ))}
            </select>
          </Field>
        </Block>

        <Block title="Calling hours" hint="Nothing goes out outside these. Waiting calls go out when the hours open.">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="From" error={fields.call_start_hour}>
              <select className="field" value={form.call_start_hour} onChange={(e) => set({ call_start_hour: Number(e.target.value) })}>
                {Array.from({ length: 24 }, (_, h) => (
                  <option key={h} value={h}>
                    {hour(h)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Until" error={fields.call_end_hour}>
              <select className="field" value={form.call_end_hour} onChange={(e) => set({ call_end_hour: Number(e.target.value) })}>
                {Array.from({ length: 24 }, (_, i) => i + 1).map((h) => (
                  <option key={h} value={h} disabled={h <= form.call_start_hour}>
                    {h === 24 ? "midnight" : hour(h)}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <div>
            <span className="mb-2 block text-sm font-medium">Days</span>
            <div className="flex flex-wrap gap-2">
              {WEEKDAYS.map((label, d) => {
                const on = form.allowed_weekdays.includes(d);
                return (
                  <button
                    key={label}
                    type="button"
                    aria-pressed={on}
                    onClick={() =>
                      set({ allowed_weekdays: on ? form.allowed_weekdays.filter((x) => x !== d) : [...form.allowed_weekdays, d].sort() })
                    }
                    className={`w-14 cursor-pointer rounded-lg border py-2 text-sm font-semibold transition-all ${
                      on ? "border-accent bg-accent text-ink shadow-[0_0_20px_-6px_rgb(200_245_60/0.7)]" : "border-line text-muted hover:border-muted"
                    }`}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
            {!form.allowed_weekdays.length && <p className="mt-2 text-xs text-warn">Pick at least one day.</p>}
          </div>
        </Block>

        <Block title="Contact rules" hint="Limits that keep the calls polite. They apply to every campaign.">
          <div className="grid gap-4 sm:grid-cols-2">
            {NUMBERS.map(([key, label, hint, min, max]) => (
              <Field key={key} label={label} hint={hint} error={fields[key]}>
                <input
                  className="field"
                  type="number"
                  min={min}
                  max={max}
                  required
                  value={form[key] as number}
                  onChange={(e) => set({ [key]: Number(e.target.value) } as Partial<Gym>)}
                />
              </Field>
            ))}
            <Field label="Calls at the same time" hint={`Up to ${gym.platform_max_concurrent_calls}, shared by the whole platform.`} error={fields.max_concurrent_calls}>
              <input
                className="field"
                type="number"
                min={1}
                max={gym.platform_max_concurrent_calls}
                required
                value={form.max_concurrent_calls}
                onChange={(e) => set({ max_concurrent_calls: Number(e.target.value) })}
              />
            </Field>
          </div>
        </Block>

        <Block title="Your account" hint="You sign in with this email.">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-ink px-4 py-3">
            <span className="text-sm">{me!.user.email}</span>
            <Button size="sm" variant="secondary" onClick={signOut}>
              <LogOut className="size-4" /> Sign out
            </Button>
          </div>
        </Block>
      </div>
    </form>
  );
}
