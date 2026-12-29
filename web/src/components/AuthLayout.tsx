import { type ReactNode } from "react";
import photo from "../assets/photos/signin.webp";
import { UNREACHABLE } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Logo } from "./Logo";
import { ErrorBox } from "./ui";

/** Sign-in pages: the form on one side, the gym floor on the other. */
export function AuthLayout({ title, subtitle, children, footer }: { title: string; subtitle: string; children: ReactNode; footer?: ReactNode }) {
  const { ready, client, offline } = useAuth();
  return (
    <div className="grid min-h-dvh lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
      <aside className="grain relative isolate hidden overflow-hidden lg:block">
        <img src={photo} alt="A row of dumbbells on a rack" className="absolute inset-0 -z-20 size-full scale-105 animate-[zoom_24s_ease-in-out_infinite_alternate] object-cover" />
        <div className="absolute inset-0 -z-10 bg-linear-to-t from-ink via-ink/45 to-ink/20" />
        <div className="absolute -bottom-32 -left-32 -z-10 size-112 rounded-full bg-accent/15 blur-[110px]" />
        <div className="relative flex h-full flex-col justify-between p-12">
          <Logo />
          <div>
            <p className="headline max-w-lg text-6xl xl:text-7xl">
              Every member who <span className="text-accent">stays</span> is one you didn't have to find.
            </p>
            <ul className="mt-8 grid max-w-lg gap-3 text-sm text-text/85">
              {["Calls in the week a plan ends, inside your hours", "Offers only the prices you set", "Stops the moment someone says no"].map((t) => (
                <li key={t} className="flex items-center gap-3">
                  <span className="grid size-5 place-items-center rounded-full bg-accent text-[11px] font-bold text-ink">✓</span>
                  {t}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </aside>
      <main className="relative isolate flex items-center justify-center overflow-hidden px-5 py-12">
        <div className="grid-lines absolute inset-0 -z-10 opacity-60" />
        <div className="animate-fade-up w-full max-w-sm">
          <div className="mb-10 lg:hidden">
            <Logo />
          </div>
          <h1 className="headline text-5xl">{title}</h1>
          <p className="mt-3 text-sm text-muted">{subtitle}</p>
          {offline ? (
            <div className="mt-8">
              <ErrorBox retry={() => location.reload()}>{UNREACHABLE}</ErrorBox>
            </div>
          ) : ready && !client ? (
            <div className="mt-8 rounded-xl border border-warn/30 bg-warn/8 p-4 text-sm text-warn">
              Sign-in isn't set up on this server yet. Add <code>SUPABASE_URL</code> and <code>SUPABASE_ANON_KEY</code> to{" "}
              <code>.env</code>, then restart it.
            </div>
          ) : (
            <div className="mt-8">{children}</div>
          )}
          {footer && <p className="mt-6 text-sm text-muted">{footer}</p>}
        </div>
      </main>
    </div>
  );
}

export function GoogleButton({ label }: { label: string }) {
  const { client, settings } = useAuth();
  if (!client || !settings.google) return null; // shown only once Google is switched on in Supabase
  return (
    <>
      <button
        type="button"
        onClick={() => client.auth.signInWithOAuth({ provider: "google", options: { redirectTo: `${location.origin}/app` } })}
        className="flex w-full cursor-pointer items-center justify-center gap-3 rounded-lg bg-white px-4 py-2.5 text-sm font-semibold text-neutral-800 hover:bg-neutral-200"
      >
        <svg viewBox="0 0 48 48" className="size-4.5" aria-hidden>
          <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
          <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
          <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
          <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
        </svg>
        {label}
      </button>
      <div className="my-5 flex items-center gap-3 text-xs text-muted">
        <span className="h-px flex-1 bg-line" /> or with email <span className="h-px flex-1 bg-line" />
      </div>
    </>
  );
}
