import {
  ArrowRight,
  BadgeIndianRupee,
  CalendarClock,
  Check,
  Hand,
  Menu,
  MessageCircle,
  Plus,
  ShieldCheck,
  Wallet,
  X,
} from "lucide-react";
import { useEffect, useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import banner from "../assets/photos/banner.webp";
import barbell from "../assets/photos/barbell.webp";
import dumbbell from "../assets/photos/dumbbell.webp";
import hero from "../assets/photos/hero.webp";
import { Funnel } from "../components/charts";
import { LiveCallDemo, Marquee, SectionTitle, Wave, useReveal } from "../components/effects";
import { Logo } from "../components/Logo";
import { Badge, buttonClass } from "../components/ui";
import { BRAND } from "../lib/brand";
import { useAuth } from "../lib/auth";

const delay = (ms: number) => ({ "--delay": `${ms}ms` }) as CSSProperties;

const LINKS = [
  ["How it works", "#how"],
  ["Features", "#features"],
  ["Safety", "#rules"],
  ["FAQ", "#faq"],
];

const STEPS = [
  {
    title: "Add your members",
    text: "Name, phone, plan and end date, and whether they agreed to calls. Or start with sample members and watch it work.",
    extra: (
      <div className="mt-4 space-y-2">
        {[
          ["Rahul Sharma", "Monthly", "in 2 days"],
          ["Sneha Iyer", "Quarterly", "in 5 days"],
        ].map(([name, plan, due]) => (
          <div key={name} className="flex items-center justify-between rounded-xl border border-line bg-ink px-3.5 py-2.5 text-sm">
            <span className="font-medium">{name}</span>
            <span className="flex items-center gap-2 text-muted">
              {plan} <Badge tone="warn">{due}</Badge>
            </span>
          </div>
        ))}
      </div>
    ),
  },
  {
    title: "Preview, then start",
    text: "Pick who to reach. Before anything goes out, you see exactly who will get a call, who won't, and why.",
    extra: (
      <div className="mt-4 grid gap-2 text-sm sm:grid-cols-2">
        <div className="rounded-xl border border-accent/30 bg-accent/8 px-3.5 py-2.5">
          <span className="font-semibold text-accent">Will call 5</span>
          <p className="mt-0.5 text-xs text-muted">2 wait for calling hours</p>
        </div>
        <div className="rounded-xl border border-line bg-ink px-3.5 py-2.5">
          <span className="font-semibold">Won't call 2</span>
          <p className="mt-0.5 text-xs text-muted">Hasn't agreed to phone calls</p>
        </div>
      </div>
    ),
  },
  {
    title: "Read the results",
    text: "Every call lands with its outcome and transcript. A yes waits for payment, a complaint comes straight to you.",
    extra: (
      <div className="mt-4 flex flex-wrap gap-2">
        <Badge tone="good">Took an offer</Badge>
        <Badge tone="info">Asked for a callback</Badge>
        <Badge tone="warn">Wants the manager</Badge>
        <Badge tone="muted">Moved away</Badge>
      </div>
    ),
  },
];

const FEATURES = [
  {
    icon: CalendarClock,
    title: "Right on time",
    text: "Calls start in the week before a plan ends and stop a week after. You choose the window.",
  },
  {
    icon: BadgeIndianRupee,
    title: "Only offers you approved",
    text: "Too expensive? It offers a cheaper plan. Comes often? A longer plan, with your discount. Prices come from your plan list, never from the AI.",
  },
  {
    icon: ShieldCheck,
    title: "Takes no for an answer",
    text: "“Stop” or “call mat karo” ends it on every channel. If the agent misses it, a check of the transcript catches it.",
  },
  {
    icon: Hand,
    title: "Knows when to hand over",
    text: "A complaint, or “let me speak to the manager”, pauses that member until you've called them back.",
  },
  {
    icon: Wallet,
    title: "Payment comes first",
    text: "A yes on the phone changes nothing by itself. The new plan starts when you mark it paid.",
  },
  {
    icon: MessageCircle,
    title: "Calls and WhatsApp",
    text: "Phone calls first, WhatsApp when it's set up. Members can reply OFFERS, CALL ME or STOP.",
  },
];

const RULES = [
  { big: "10–7", title: "Your calling hours", text: "Set per gym, in your own timezone. Nothing goes out after hours." },
  { big: "48h", title: "Between contacts", text: "Once they've answered. A missed call is made again the next day, never twice in a day." },
  { big: "3", title: "Tries per renewal", text: "Then it stops, whatever happened on those calls." },
  { big: "0", title: "Calls after a no", text: "Stop, unsubscribe or “call mat karo” blocks every channel at once." },
];

const FAQ = [
  [
    "Will it call people who never agreed?",
    "No. It only calls people you've marked as agreeing to calls, only inside your calling hours, and at most three times per renewal.",
  ],
  [
    "Can it call people who haven't joined yet?",
    "Yes, if they asked you about joining and agreed to a call. It offers them your plans, and they become a member once you mark it paid.",
  ],
  [
    "What does the agent actually say?",
    "It introduces itself as your gym's assistant, mentions that their plan is ending, asks if anything's in the way, and offers only what your rules allow. You can read every transcript.",
  ],
  [
    "Can members say no?",
    "Any time. Saying stop on a call, or replying STOP on WhatsApp, blocks every channel for your gym straight away. Only the member can undo it, by sending START.",
  ],
  [
    "Can other gyms see my members?",
    "No. Each gym only ever sees its own members, calls and settings, and the database refuses anything else.",
  ],
  [
    "What language does it speak?",
    "It starts in English and follows the member: Hindi, Bengali, Gujarati, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil or Telugu. You read every transcript in English.",
  ],
  [
    "Can I try it without calling anyone?",
    "Yes. Add sample members with made-up numbers and run a campaign. In practice mode, calls are only logged.",
  ],
];

// One badge each, as in the real dashboard: the result once there is one, else where the call stands
const SAMPLE_CALLS = [
  { name: "Sneha Iyer", badge: ["On the call", "accent"] },
  { name: "Rahul Sharma", badge: ["Took an offer", "good"] },
  { name: "Meera Kapoor", badge: ["Asked for a callback", "info"] },
  { name: "Arjun Mehta", badge: ["No answer", "warn"] },
] as const;

function Nav() {
  const { session } = useAuth();
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header
      className={`fixed inset-x-0 top-0 z-40 transition-all duration-300 ${scrolled || open ? "border-b border-white/8 bg-ink/80 backdrop-blur-xl" : ""}`}
    >
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-6 px-5 py-4 sm:px-8">
        <Logo />
        <nav className="hidden items-center gap-8 text-sm text-muted md:flex">
          {LINKS.map(([label, href]) => (
            <a key={href} href={href} className="relative transition-colors hover:text-text after:absolute after:-bottom-1 after:left-0 after:h-px after:w-0 after:bg-accent after:transition-all hover:after:w-full">
              {label}
            </a>
          ))}
        </nav>
        <div className="hidden items-center gap-2 md:flex">
          {session ? (
            <Link to="/app" className={buttonClass("primary")}>
              Open dashboard <ArrowRight className="size-4" />
            </Link>
          ) : (
            <>
              <Link to="/login" className={buttonClass("ghost")}>
                Sign in
              </Link>
              <Link to="/signup" className={buttonClass("primary")}>
                Create your gym
              </Link>
            </>
          )}
        </div>
        <button type="button" className="cursor-pointer p-1 md:hidden" onClick={() => setOpen(!open)} aria-expanded={open} aria-label="Menu">
          {open ? <X /> : <Menu />}
        </button>
      </div>
      {open && (
        <div className="space-y-1 px-5 pb-5 md:hidden">
          {LINKS.map(([label, href]) => (
            <a key={href} href={href} onClick={() => setOpen(false)} className="block rounded-lg px-3 py-2.5 text-muted hover:bg-raised hover:text-text">
              {label}
            </a>
          ))}
          <div className="flex gap-2 pt-3">
            <Link to={session ? "/app" : "/login"} className={buttonClass("secondary") + " flex-1"}>
              {session ? "Dashboard" : "Sign in"}
            </Link>
            {!session && (
              <Link to="/signup" className={buttonClass("primary") + " flex-1"}>
                Create your gym
              </Link>
            )}
          </div>
        </div>
      )}
    </header>
  );
}

function Hero() {
  return (
    <section className="relative isolate overflow-hidden">
      {/* Phones and tablets: the photo sits behind the text */}
      <img src={hero} alt="" className="absolute inset-x-0 top-0 -z-20 h-[75svh] w-full object-cover object-[42%_center] lg:hidden" fetchPriority="high" />
      <div className="absolute inset-x-0 top-0 -z-10 h-[75svh] bg-linear-to-b from-ink/60 via-ink/80 to-ink lg:hidden" />
      {/* Wide screens: plain ink with a faint grid, the photo gets its own panel */}
      <div className="grid-lines absolute inset-0 -z-10 opacity-50 max-lg:hidden" />
      <div className="absolute -top-40 -left-40 -z-10 size-144 rounded-full bg-accent/10 blur-[140px]" />
      <div className="absolute top-1/4 -right-24 -z-10 size-120 rounded-full bg-accent/10 blur-[130px] max-lg:hidden" />

      <div className="mx-auto grid min-h-svh max-w-7xl items-center gap-14 px-5 pt-32 pb-20 sm:px-8 lg:grid-cols-[1.1fr_0.9fr] lg:pt-36">
        <div>
          <p className="animate-fade-up eyebrow flex items-center gap-3">
            <Wave bars={4} className="h-3.5" /> AI renewal calls for gyms
          </p>
          <h1 className="animate-fade-up headline mt-5 text-[clamp(3.5rem,7.6vw,6.5rem)]" style={{ animationDelay: "80ms" }}>
            Keep members
            <br />
            <span className="text-accent drop-shadow-[0_0_40px_rgb(200_245_60/0.35)]">coming back.</span>
          </h1>
          <p className="animate-fade-up mt-6 max-w-xl text-lg leading-relaxed text-text/80" style={{ animationDelay: "160ms" }}>
            {BRAND} calls members in the week their plan ends, asks what's in the way, and offers a deal you've already approved. You see every
            call, every transcript, every yes.
          </p>
          <div className="animate-fade-up mt-9 flex flex-wrap gap-3" style={{ animationDelay: "240ms" }}>
            <Link to="/signup" className={buttonClass("primary", "lg")}>
              Create your gym <ArrowRight className="size-5" />
            </Link>
            <a href="#how" className={buttonClass("secondary", "lg") + " bg-white/5 backdrop-blur"}>
              See how it works
            </a>
          </div>
          <ul className="animate-fade-up mt-8 flex flex-wrap gap-x-6 gap-y-2 text-sm text-muted" style={{ animationDelay: "320ms" }}>
            {["Free to set up", "Practice mode to try it safely", "Your plans, your prices"].map((t) => (
              <li key={t} className="flex items-center gap-2">
                <Check className="size-4 text-accent" aria-hidden /> {t}
              </li>
            ))}
          </ul>
        </div>
        <div className="animate-fade-up relative flex justify-center lg:block" style={{ animationDelay: "200ms" }}>
          <div className="grain absolute top-0 right-0 hidden h-136 w-[86%] overflow-hidden rounded-4xl shadow-2xl ring-1 shadow-black/60 ring-white/10 lg:block">
            {/* mirrored, so he faces the headline */}
            <img
              src={hero}
              alt="A member curling a dumbbell at the gym"
              className="size-full -scale-x-100 animate-[zoom_24s_ease-in-out_infinite_alternate] object-cover object-[28%_center]"
            />
            <div className="absolute inset-0 bg-linear-to-t from-ink/80 via-ink/5 to-transparent" />
          </div>
          <div className="animate-float relative w-full max-w-md lg:mt-64 lg:w-[86%]">
            <LiveCallDemo />
          </div>
        </div>
      </div>
    </section>
  );
}

function HowItWorks() {
  return (
    <section id="how" className="mx-auto max-w-7xl scroll-mt-24 px-5 py-28 sm:px-8">
      <SectionTitle eyebrow="How it works" intro="You set the rules once. It works through the renewal list every day, inside them.">
        Three steps. <span className="swipe">No cold calls.</span>
      </SectionTitle>
      <div className="mt-16 grid gap-8 lg:grid-cols-[0.95fr_1.05fr] lg:items-start">
        <div className="reveal grain relative overflow-hidden rounded-3xl border border-line lg:sticky lg:top-28">
          <img src={barbell} alt="A loaded barbell on a gym floor" loading="lazy" className="aspect-4/5 w-full object-cover" />
          <div className="absolute inset-0 bg-linear-to-t from-ink via-ink/25 to-transparent" />
          <p className="headline absolute inset-x-0 bottom-0 p-8 text-5xl">
            The renewal list, <span className="text-accent">worked for you.</span>
          </p>
        </div>
        <ol className="space-y-5">
          {STEPS.map((s, i) => (
            <li key={s.title} className="reveal spotlight rounded-3xl border border-line bg-panel p-6 sm:p-8" style={delay(i * 100)}>
              <div className="flex items-start gap-5 sm:gap-7">
                <span className="headline text-6xl text-accent">0{i + 1}</span>
                <div className="min-w-0 flex-1">
                  <h3 className="text-xl font-semibold">{s.title}</h3>
                  <p className="mt-2 leading-relaxed text-muted">{s.text}</p>
                  {s.extra}
                </div>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

function Features() {
  return (
    <section id="features" className="relative scroll-mt-24 border-y border-line bg-panel/40 py-28">
      <div className="mx-auto max-w-7xl px-5 sm:px-8">
        <SectionTitle center eyebrow="Features" intro="Everything a good front-desk call would do, minus the awkwardness and the forgetting.">
          Firm on rules. <span className="swipe">Friendly on calls.</span>
        </SectionTitle>
        <div className="mt-16 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map(({ icon: Icon, title, text }, i) => (
            <div key={title} className="reveal group spotlight rounded-3xl border border-line bg-ink p-7" style={delay((i % 3) * 90)}>
              <span className="grid size-12 place-items-center rounded-2xl bg-accent/10 text-accent transition-all duration-300 group-hover:bg-accent group-hover:text-ink group-hover:shadow-[0_0_30px_-4px_rgb(200_245_60/0.7)]">
                <Icon className="size-6" aria-hidden />
              </span>
              <h3 className="mt-6 text-lg font-semibold">{title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-muted">{text}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function DashboardPreview() {
  return (
    <section className="relative isolate overflow-hidden py-28">
      <div className="grid-lines absolute inset-0 -z-10" />
      <div className="absolute top-56 left-1/2 -z-10 h-104 w-208 -translate-x-1/2 rounded-full bg-accent/10 blur-[130px]" />
      <div className="mx-auto max-w-6xl px-5 sm:px-8">
        <SectionTitle center eyebrow="The dashboard" intro="Who's due, who's been called, who said yes, and who needs a word from you. Updated as calls happen.">
          Your front desk, <span className="swipe">on one screen.</span>
        </SectionTitle>

        <div className="reveal mt-14 rounded-3xl border border-line bg-panel/80 p-2 shadow-[0_40px_140px_-50px_rgb(200_245_60/0.45)] backdrop-blur">
          <div className="flex items-center gap-2 px-4 py-2.5">
            <span className="size-2.5 rounded-full bg-white/15" />
            <span className="size-2.5 rounded-full bg-white/15" />
            <span className="size-2.5 rounded-full bg-white/15" />
            <span className="ml-3 text-xs text-muted">Iron Temple · Overview</span>
          </div>
          <div className="rounded-2xl border border-line bg-ink p-4 sm:p-6">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              {[
                ["Members", "248", "and 9 who want to join"],
                ["Calls made", "64", "41 answered"],
                ["Said yes", "19", "to an offer"],
                ["Paid", "12", "9 renewed · 3 joined"],
              ].map(([label, value, sub]) => (
                <div key={label} className="spotlight rounded-2xl border border-line bg-panel p-4">
                  <p className="text-xs text-muted sm:text-sm">{label}</p>
                  <p className="mt-2 text-3xl font-semibold tracking-tight">{value}</p>
                  <p className="mt-1 text-xs text-muted">{sub}</p>
                </div>
              ))}
            </div>
            <div className="mt-3 grid gap-3 lg:grid-cols-[1fr_1.2fr]">
              <div className="rounded-2xl border border-line bg-panel p-5">
                <p className="text-sm font-semibold">From call to payment</p>
                <div className="mt-5">
                  <Funnel
                    steps={[
                      { label: "Calls made", value: 64 },
                      { label: "Answered", value: 41 },
                      { label: "Said yes", value: 19 },
                      { label: "Paid", value: 12 },
                    ]}
                  />
                </div>
              </div>
              <div className="rounded-2xl border border-line bg-panel p-5">
                <p className="text-sm font-semibold">Latest calls</p>
                <ul className="mt-3 divide-y divide-line">
                  {SAMPLE_CALLS.map((c) => (
                    <li key={c.name} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                      <span className="flex items-center gap-2.5">
                        <span className="grid size-8 place-items-center rounded-full bg-raised text-xs font-semibold text-muted">
                          {c.name
                            .split(" ")
                            .map((w) => w[0])
                            .join("")}
                        </span>
                        {c.name}
                      </span>
                      <span className="flex flex-wrap items-center justify-end gap-1.5">
                        <Badge tone={c.badge[1]}>
                          {c.badge[1] === "accent" && <span className="live-dot size-1.5 rounded-full bg-accent" />}
                          {c.badge[0]}
                        </Badge>
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        </div>
        <p className="mt-4 text-center text-xs text-muted">Preview with sample data</p>
      </div>
    </section>
  );
}

function Rules() {
  return (
    <section id="rules" className="grain relative isolate scroll-mt-24 overflow-hidden py-28">
      <img src={dumbbell} alt="" loading="lazy" className="absolute inset-0 -z-20 size-full object-cover opacity-45" />
      <div className="absolute inset-0 -z-10 bg-linear-to-b from-ink via-ink/70 to-ink" />
      <div className="mx-auto max-w-7xl px-5 sm:px-8">
        <SectionTitle eyebrow="Built with brakes" intro="Every call passes the same checks, at the moment it goes out. There's no button to skip them.">
          Polite <span className="swipe">by design.</span>
        </SectionTitle>
        <div className="mt-14 grid gap-px overflow-hidden rounded-3xl border border-line bg-line sm:grid-cols-2 lg:grid-cols-4">
          {RULES.map((r, i) => (
            <div key={r.title} className="reveal spotlight bg-ink/90 p-8 backdrop-blur" style={delay(i * 90)}>
              <p className="headline text-7xl text-accent">{r.big}</p>
              <p className="mt-4 font-semibold">{r.title}</p>
              <p className="mt-1.5 text-sm leading-relaxed text-muted">{r.text}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function Faq() {
  return (
    <section id="faq" className="mx-auto max-w-4xl scroll-mt-24 px-5 py-28 sm:px-8">
      <SectionTitle center eyebrow="Questions" intro="The things gym owners ask first.">
        Fair questions.
      </SectionTitle>
      <div className="reveal mt-12 divide-y divide-line rounded-3xl border border-line bg-panel">
        {FAQ.map(([q, a]) => (
          <details key={q} className="group px-6 py-1 [&_summary::-webkit-details-marker]:hidden">
            <summary className="flex cursor-pointer list-none items-center justify-between gap-6 py-5 text-left font-semibold transition-colors hover:text-accent">
              {q}
              <span className="grid size-8 shrink-0 place-items-center rounded-full border border-line transition-all duration-300 group-open:rotate-45 group-open:border-accent group-open:bg-accent group-open:text-ink">
                <Plus className="size-4" aria-hidden />
              </span>
            </summary>
            <p className="pb-6 leading-relaxed text-muted">{a}</p>
          </details>
        ))}
      </div>
    </section>
  );
}

function FinalCall() {
  return (
    <section className="px-5 pb-24 sm:px-8">
      <div className="reveal grain relative isolate mx-auto max-w-7xl overflow-hidden rounded-4xl border border-line">
        <img src={banner} alt="" loading="lazy" className="absolute inset-0 -z-20 size-full object-cover" />
        <div className="absolute inset-0 -z-10 bg-linear-to-r from-ink via-ink/85 to-ink/30" />
        <div className="absolute -right-24 -bottom-24 -z-10 size-96 rounded-full bg-accent/15 blur-[100px]" />
        <div className="px-8 py-20 sm:px-14 sm:py-24">
          <h2 className="headline max-w-3xl text-6xl sm:text-7xl">
            Your renewal list is <span className="text-accent">already waiting.</span>
          </h2>
          <p className="mt-5 max-w-lg text-lg text-text/80">
            Set up your gym in two minutes, and try it with sample members before anyone gets a real call.
          </p>
          <div className="mt-9 flex flex-wrap gap-3">
            <Link to="/signup" className={buttonClass("primary", "lg")}>
              Create your gym <ArrowRight className="size-5" />
            </Link>
            <Link to="/login" className={buttonClass("secondary", "lg") + " bg-white/5 backdrop-blur"}>
              Sign in
            </Link>
          </div>
        </div>
      </div>
    </section>
  );
}

function Footer() {
  return (
    <footer className="border-t border-line">
      <div className="mx-auto flex max-w-7xl flex-col gap-6 px-5 py-10 text-sm text-muted sm:flex-row sm:items-center sm:justify-between sm:px-8">
        <div className="flex items-center gap-4">
          <Logo />
          <span className="hidden sm:inline">Renewal calls that follow your rules.</span>
        </div>
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          {LINKS.map(([label, href]) => (
            <a key={href} href={href} className="hover:text-text">
              {label}
            </a>
          ))}
          <a href="https://unsplash.com/license" target="_blank" rel="noreferrer" className="hover:text-text">
            Photos: Unsplash
          </a>
          <span>© {new Date().getFullYear()} {BRAND}</span>
        </div>
      </div>
    </footer>
  );
}

export default function Landing() {
  useReveal();
  return (
    <div className="overflow-x-clip">
      <Nav />
      <Hero />
      <div className="relative z-10 -my-2 py-3">
        <div className="mx-[-5%] w-[110%] rotate-[-1.2deg] bg-accent py-4 text-ink shadow-[0_0_60px_-10px_rgb(200_245_60/0.6)]">
          <Marquee
            items={[
              "Calls only in your hours",
              "Stops the moment they say stop",
              "Offers only prices you set",
              "No plan changes until they pay",
              "Every call transcribed",
              "Your members stay yours",
            ]}
          />
        </div>
      </div>
      <HowItWorks />
      <Features />
      <DashboardPreview />
      <Rules />
      <Faq />
      <FinalCall />
      <Footer />
    </div>
  );
}
