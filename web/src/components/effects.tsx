import { PhoneCall } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

/** Keeps the pointer position on whichever .spotlight element it is over, for the glow. */
export function useSpotlight() {
  useEffect(() => {
    const move = (e: PointerEvent) => {
      const el = (e.target as Element | null)?.closest?.<HTMLElement>(".spotlight");
      if (!el) return;
      const r = el.getBoundingClientRect();
      el.style.setProperty("--x", `${e.clientX - r.left}px`);
      el.style.setProperty("--y", `${e.clientY - r.top}px`);
    };
    document.addEventListener("pointermove", move, { passive: true });
    return () => document.removeEventListener("pointermove", move);
  }, []);
}

/** Adds .in to every .reveal (and .swipe) element once it scrolls into view. */
export function useReveal() {
  useEffect(() => {
    const seen = new IntersectionObserver(
      (entries) =>
        entries.forEach((e) => {
          if (e.isIntersecting) {
            e.target.classList.add("in");
            seen.unobserve(e.target);
          }
        }),
      { rootMargin: "0px 0px -8% 0px", threshold: 0.12 },
    );
    document.querySelectorAll(".reveal, .swipe").forEach((el) => seen.observe(el));
    return () => seen.disconnect();
  }, []);
}

export function Marquee({ items }: { items: string[] }) {
  const row = (hidden: boolean) => (
    <div className="flex shrink-0 items-center" aria-hidden={hidden || undefined}>
      {items.map((item) => (
        <span key={item} className="headline flex items-center gap-8 px-8 text-2xl sm:text-3xl">
          {item}
          <span className="text-xl text-ink/40">✦</span>
        </span>
      ))}
    </div>
  );
  return (
    <div className="overflow-hidden">
      <div className="marquee">
        {row(false)}
        {row(true)}
      </div>
    </div>
  );
}

export function Wave({ bars = 5, className = "h-4" }: { bars?: number; className?: string }) {
  return (
    <span className={`wave flex items-center gap-0.75 ${className}`} aria-hidden>
      {Array.from({ length: bars }, (_, i) => (
        <span key={i} className="h-full" style={{ animationDelay: `${(i * 137) % 600}ms` }} />
      ))}
    </span>
  );
}

// An example of a renewal call, written to match what the real offer rules do:
// a price objection gets the cheaper off-peak plan first, and nothing changes until they pay.
const SCRIPT: { who: "agent" | "member"; text: string }[] = [
  { who: "agent", text: "Hi Priya, this is Iron Temple's assistant. Your Monthly plan ends this Friday. Got a minute?" },
  { who: "member", text: "Honestly, I was going to stop. It's getting a bit expensive." },
  { who: "agent", text: "That's fair. We have Off-peak Monthly for ₹1,200. Same gym, quieter hours." },
  { who: "member", text: "Oh, that's less than I pay now. Okay, let's do that." },
  { who: "agent", text: "Done. Pay at the front desk and it starts straight away." },
];

/** The hero's sample call: lines appear one by one, then the result. */
export function LiveCallDemo() {
  const [shown, setShown] = useState(0);
  const finished = shown > SCRIPT.length;
  useEffect(() => {
    const t = setTimeout(() => setShown((n) => (n > SCRIPT.length + 2 ? 0 : n + 1)), shown === 0 ? 700 : finished ? 2600 : 1900);
    return () => clearTimeout(t);
  }, [shown, finished]);

  return (
    <div className="ring-run w-full max-w-md rounded-3xl bg-ink/75 p-5 shadow-2xl shadow-black/60 backdrop-blur-xl">
      <div className="flex items-center justify-between gap-3 border-b border-white/8 pb-4">
        <div className="flex items-center gap-3">
          <span className="grid size-10 place-items-center rounded-full bg-accent text-ink">
            <PhoneCall className="size-5" aria-hidden />
          </span>
          <div>
            <p className="text-sm font-semibold">Priya Nair</p>
            <p className="text-xs text-muted">Monthly plan · ends Friday</p>
          </div>
        </div>
        <span className="flex items-center gap-2 rounded-full bg-white/6 px-3 py-1 text-xs font-medium text-muted">
          {finished ? (
            "Call ended"
          ) : (
            <>
              <span className="live-dot size-2 rounded-full bg-accent" /> Live <Wave bars={4} className="h-3" />
            </>
          )}
        </span>
      </div>

      <ol className="mt-4 flex min-h-70 flex-col gap-2.5" aria-label="Sample call transcript">
        {SCRIPT.slice(0, shown).map((line, i) => (
          <li
            key={i}
            className={`animate-fade-up max-w-[85%] rounded-2xl px-3.5 py-2 text-[13px] leading-snug ${
              line.who === "agent" ? "self-start rounded-tl-sm bg-white/8 text-text" : "self-end rounded-tr-sm bg-accent text-ink"
            }`}
          >
            {line.text}
          </li>
        ))}
      </ol>

      <div className={`mt-3 flex items-center justify-between rounded-xl border border-good/25 bg-good/8 px-3.5 py-2.5 text-xs transition-opacity duration-500 ${finished ? "opacity-100" : "opacity-0"}`}>
        <span className="font-semibold text-good">✓ Took an offer</span>
        <span className="text-muted">Off-peak Monthly · ₹1,200 · waiting for payment</span>
      </div>
      <p className="mt-3 text-center text-[11px] text-muted/70">Sample call</p>
    </div>
  );
}

/** A heading's eyebrow, title and intro, in the site's style. */
export function SectionTitle({ eyebrow, children, intro, center }: { eyebrow: string; children: ReactNode; intro?: ReactNode; center?: boolean }) {
  return (
    <div className={`reveal ${center ? "mx-auto text-center" : ""} max-w-2xl`}>
      <p className="eyebrow">{eyebrow}</p>
      <h2 className="headline mt-3 text-5xl sm:text-6xl">{children}</h2>
      {intro && <p className="mt-4 text-base leading-relaxed text-muted sm:text-lg">{intro}</p>}
    </div>
  );
}
