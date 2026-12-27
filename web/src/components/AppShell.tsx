import { FlaskConical, LayoutDashboard, LogOut, Megaphone, Menu, PhoneCall, Settings, Siren, Tags, Users, X } from "lucide-react";
import { Suspense, useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { isCallingTime } from "../lib/format";
import { connectLive } from "../lib/live";
import { Logo } from "./Logo";
import { Loading } from "./ui";

const NAV = [
  { to: "/app", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/app/members", label: "Members", icon: Users },
  { to: "/app/campaigns", label: "Campaigns", icon: Megaphone },
  { to: "/app/calls", label: "Calls", icon: PhoneCall },
  { to: "/app/attention", label: "Needs you", icon: Siren },
  { to: "/app/plans", label: "Plans", icon: Tags },
  { to: "/app/settings", label: "Settings", icon: Settings },
];

export function AppShell() {
  const { me, signOut } = useAuth();
  const [open, setOpen] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => setOpen(false), [pathname]);
  useEffect(connectLive, []);
  const gym = me!.gym!;
  const callingNow = isCallingTime(gym);

  return (
    <div className="min-h-dvh lg:pl-64">
      <header className="sticky top-0 z-20 flex items-center justify-between border-b border-line bg-ink/90 px-4 py-3 backdrop-blur lg:hidden">
        <Logo to="/app" />
        <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-label="Menu" className="cursor-pointer p-1">
          {open ? <X /> : <Menu />}
        </button>
      </header>

      {open && (
        <button type="button" aria-label="Close menu" onClick={() => setOpen(false)} className="fixed inset-0 top-14.25 z-20 bg-ink/70 backdrop-blur-sm lg:hidden" />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-30 w-64 flex-col border-r border-line bg-panel lg:flex ${open ? "flex" : "hidden"} max-lg:top-14.25`}
      >
        <div className="hidden px-5 py-5 lg:block">
          <Logo to="/app" />
        </div>
        <div className="mx-3 mb-3 rounded-xl border border-line bg-raised px-3 py-2.5 max-lg:mt-3">
          <p className="truncate text-sm font-semibold">{gym.name}</p>
          <p className="mt-0.5 flex items-center gap-1.5 text-xs text-muted">
            <span className={`size-2 rounded-full ${callingNow ? "bg-good" : "bg-muted/60"}`} aria-hidden />
            {callingNow ? "Calling hours are open" : "Outside calling hours"}
          </p>
        </div>
        <nav className="flex-1 space-y-1 overflow-y-auto px-3">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium ${isActive ? "bg-accent text-ink" : "text-muted hover:bg-raised hover:text-text"}`
              }
            >
              <Icon className="size-4.5" aria-hidden /> {label}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-line p-3">
          <p className="truncate px-3 text-xs text-muted">{me!.user.email}</p>
          <button type="button" onClick={signOut} className="mt-1 flex w-full cursor-pointer items-center gap-3 rounded-lg px-3 py-2 text-sm text-muted hover:bg-raised hover:text-text">
            <LogOut className="size-4.5" aria-hidden /> Sign out
          </button>
        </div>
      </aside>

      {me!.dry_run && (
        <div className="flex items-center gap-2 border-b border-warn/25 bg-warn/8 px-4 py-2 text-xs text-warn sm:px-8">
          <FlaskConical className="size-4 shrink-0" aria-hidden />
          Practice mode: calls and messages are only logged, nobody is contacted.
        </div>
      )}
      <main className="mx-auto max-w-6xl px-4 py-8 sm:px-8">
        <Suspense fallback={<Loading />}>
          <Outlet />
        </Suspense>
      </main>
    </div>
  );
}
