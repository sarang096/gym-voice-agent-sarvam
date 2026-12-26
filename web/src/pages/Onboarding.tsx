import { ArrowRight, Sparkles, UserPlus } from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import photo from "../assets/photos/kit.webp";
import { Logo } from "../components/Logo";
import { Button, ErrorBox, Field } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";

function timezones() {
  const all = Intl.supportedValuesOf?.("timeZone") ?? [];
  return ["Asia/Kolkata", ...all.filter((z) => z !== "Asia/Kolkata" && z !== "Asia/Calcutta")];
}

function guessTimezone(list: string[]) {
  const mine = Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (mine === "Asia/Calcutta") return "Asia/Kolkata";
  return list.includes(mine) ? mine : "Asia/Kolkata";
}

export default function Onboarding() {
  const { me, refreshMe, signOut } = useAuth();
  const zones = useMemo(timezones, []);
  const [step, setStep] = useState<1 | 2>(1);
  const [name, setName] = useState("");
  const [timezone, setTimezone] = useState(() => guessTimezone(zones));
  const [sample, setSample] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function attempt(work: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await work();
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  const createGym = (e: FormEvent) => {
    e.preventDefault();
    attempt(async () => {
      await api("/gym", "POST", { name: name.trim(), timezone });
      setStep(2);
    });
  };

  // Loading the owner again shows they now have a gym, and the app opens the dashboard
  const finish = () =>
    attempt(async () => {
      if (sample) await api("/gym/sample-members", "POST");
      await refreshMe();
    });

  return (
    <div className="grid min-h-dvh lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <main className="relative isolate flex flex-col px-5 py-8 sm:px-10">
        <div className="grid-lines absolute inset-0 -z-10 opacity-50" />
        <div className="flex items-center justify-between">
          <Logo to="/" />
          <button type="button" onClick={signOut} className="cursor-pointer text-sm text-muted hover:text-text">
            Sign out
          </button>
        </div>

        <div className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center py-12">
          <ol className="mb-10 flex items-center gap-3 text-xs font-medium" aria-label="Steps">
            {["Your gym", "Members"].map((label, i) => (
              <li key={label} className="flex items-center gap-3" aria-current={step === i + 1 ? "step" : undefined}>
                <span
                  className={`grid size-7 place-items-center rounded-full border transition-all ${
                    step > i + 1 ? "border-accent bg-accent text-ink" : step === i + 1 ? "border-accent text-accent shadow-[0_0_20px_-4px_rgb(200_245_60/0.6)]" : "border-line text-muted"
                  }`}
                >
                  {step > i + 1 ? "✓" : i + 1}
                </span>
                <span className={step === i + 1 ? "text-text" : "text-muted"}>{label}</span>
                {i === 0 && <span className="h-px w-10 bg-line" />}
              </li>
            ))}
          </ol>

          {step === 1 ? (
            <form key="gym" onSubmit={createGym} className="animate-fade-up">
              <h1 className="headline text-5xl">Name your gym</h1>
              <p className="mt-3 text-sm text-muted">
                Signed in as {me?.user.email}. The agent says this name when it calls, so use the one members know.
              </p>
              <div className="mt-8 space-y-5">
                <Field label="Gym name">
                  <input
                    className="field"
                    required
                    minLength={2}
                    maxLength={80}
                    autoFocus
                    placeholder="Iron Temple Fitness"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                  />
                </Field>
                <Field label="Timezone" hint="Calling hours follow this clock.">
                  <select className="field" value={timezone} onChange={(e) => setTimezone(e.target.value)}>
                    {zones.map((z) => (
                      <option key={z} value={z}>
                        {z.replace(/_/g, " ")}
                      </option>
                    ))}
                  </select>
                </Field>
                {error && <ErrorBox>{error}</ErrorBox>}
                <Button type="submit" size="lg" busy={busy} className="w-full">
                  Continue <ArrowRight className="size-4" />
                </Button>
              </div>
            </form>
          ) : (
            <div key="members" className="animate-fade-up">
              <h1 className="headline text-5xl">Add members</h1>
              <p className="mt-3 text-sm text-muted">
                {name} is ready, with six starter plans you can edit later. How do you want to begin?
              </p>
              <div className="mt-8 space-y-3" role="radiogroup">
                {[
                  {
                    on: true,
                    icon: Sparkles,
                    title: "Try it with sample members",
                    text: "Nine made-up people with fake numbers: a few plans end this week, and two want to join. Nobody real can be called.",
                  },
                  { on: false, icon: UserPlus, title: "Start with an empty gym", text: "Add your own members one at a time." },
                ].map(({ on, icon: Icon, title, text }) => (
                  <button
                    key={title}
                    type="button"
                    role="radio"
                    aria-checked={sample === on}
                    onClick={() => setSample(on)}
                    className={`spotlight flex w-full cursor-pointer items-start gap-4 rounded-2xl border p-5 text-left transition-colors ${
                      sample === on ? "border-accent bg-accent/6" : "border-line bg-panel hover:border-muted"
                    }`}
                  >
                    <span className={`grid size-10 shrink-0 place-items-center rounded-xl ${sample === on ? "bg-accent text-ink" : "bg-raised text-muted"}`}>
                      <Icon className="size-5" aria-hidden />
                    </span>
                    <span>
                      <span className="flex items-center gap-2 font-semibold">
                        {title}
                        {on && <span className="rounded-full bg-accent/15 px-2 py-0.5 text-[11px] font-medium text-accent">Recommended</span>}
                      </span>
                      <span className="mt-1 block text-sm text-muted">{text}</span>
                    </span>
                  </button>
                ))}
              </div>
              {error && (
                <div className="mt-4">
                  <ErrorBox>{error}</ErrorBox>
                </div>
              )}
              <Button size="lg" busy={busy} className="mt-6 w-full" onClick={finish}>
                Open my dashboard <ArrowRight className="size-4" />
              </Button>
            </div>
          )}
        </div>
      </main>

      <aside className="grain relative isolate hidden overflow-hidden lg:block">
        <img src={photo} alt="Running shoes and dumbbells on a wooden floor" className="absolute inset-0 -z-20 size-full object-cover" />
        <div className="absolute inset-0 -z-10 bg-linear-to-t from-ink via-ink/30 to-ink/10" />
        <div className="flex h-full items-end p-12">
          <p className="headline max-w-md text-6xl">
            Warm up done. <span className="text-accent">Let's get to work.</span>
          </p>
        </div>
      </aside>
    </div>
  );
}
