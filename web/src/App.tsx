import { lazy, Suspense, type ReactNode } from "react";
import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { useSpotlight } from "./components/effects";
import { Button, buttonClass, ErrorBox } from "./components/ui";
import { useAuth } from "./lib/auth";
import { ForgotPassword, Login, ResetPassword, Signup } from "./pages/Auth";
import Landing from "./pages/Landing";

// The dashboard is fetched only when an owner opens it, so the home page loads fast.
const Onboarding = lazy(() => import("./pages/Onboarding"));
const Overview = lazy(() => import("./pages/app/Overview"));
const Members = lazy(() => import("./pages/app/Members"));
const Campaigns = lazy(() => import("./pages/app/Campaigns"));
const CampaignPage = lazy(() => import("./pages/app/Campaigns").then((m) => ({ default: m.CampaignPage })));
const Calls = lazy(() => import("./pages/app/Calls"));
const Attention = lazy(() => import("./pages/app/Attention"));
const Plans = lazy(() => import("./pages/app/Plans"));
const Settings = lazy(() => import("./pages/app/Settings"));

function Splash() {
  return (
    <div className="grid min-h-dvh place-items-center" role="status" aria-label="Loading">
      <img src="/favicon.svg" alt="" className="size-12 animate-pulse rounded-xl shadow-[0_0_60px_-10px_rgb(200_245_60/0.8)]" />
    </div>
  );
}

/** Sign-in pages: someone already signed in goes on to where they were heading. */
function GuestOnly({ children }: { children: ReactNode }) {
  const { ready, session } = useAuth();
  const from = (useLocation().state as { from?: string } | null)?.from;
  if (!ready) return <Splash />;
  if (session) return <Navigate to={from ?? "/app"} replace />;
  return children;
}

/** The owner's pages. needGym: the dashboard (else onboarding). */
function SignedIn({ needGym, children }: { needGym: boolean; children: ReactNode }) {
  const { ready, client, session, me, meError, refreshMe, signOut } = useAuth();
  const { pathname } = useLocation();
  if (!ready) return <Splash />;
  if (!client || !session) return <Navigate to="/login" replace state={{ from: pathname }} />;
  if (meError)
    return (
      <div className="mx-auto grid min-h-dvh max-w-md place-content-center gap-4 px-5">
        <ErrorBox retry={refreshMe}>{meError}</ErrorBox>
        <Button variant="ghost" onClick={signOut}>
          Sign out
        </Button>
      </div>
    );
  if (!me) return <Splash />;
  if (needGym && !me.gym) return <Navigate to="/onboarding" replace />;
  if (!needGym && me.gym) return <Navigate to="/app" replace />;
  return children;
}

function NotFound() {
  return (
    <div className="relative isolate grid min-h-dvh place-content-center overflow-hidden px-5 text-center">
      <div className="grid-lines absolute inset-0 -z-10 opacity-60" />
      <div className="absolute top-1/2 left-1/2 -z-10 size-120 -translate-1/2 rounded-full bg-accent/10 blur-[120px]" />
      <p className="headline text-[9rem] leading-none text-accent drop-shadow-[0_0_40px_rgb(200_245_60/0.35)]">404</p>
      <h1 className="headline mt-2 text-4xl">This page skipped leg day</h1>
      <p className="mt-3 text-muted">There's nothing at this address.</p>
      <div className="mt-8 flex justify-center gap-3">
        <Link to="/" className={buttonClass("secondary")}>
          Home
        </Link>
        <Link to="/app" className={buttonClass("primary")}>
          Dashboard
        </Link>
      </div>
    </div>
  );
}

export default function App() {
  useSpotlight();
  return (
    <Suspense fallback={<Splash />}>
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<GuestOnly><Login /></GuestOnly>} />
      <Route path="/signup" element={<GuestOnly><Signup /></GuestOnly>} />
      <Route path="/forgot-password" element={<GuestOnly><ForgotPassword /></GuestOnly>} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route path="/onboarding" element={<SignedIn needGym={false}><Onboarding /></SignedIn>} />
      <Route path="/app" element={<SignedIn needGym><AppShell /></SignedIn>}>
        <Route index element={<Overview />} />
        <Route path="members" element={<Members />} />
        <Route path="members/:id" element={<Members />} />
        <Route path="campaigns" element={<Campaigns />} />
        <Route path="campaigns/:id" element={<CampaignPage />} />
        <Route path="calls" element={<Calls />} />
        <Route path="attention" element={<Attention />} />
        <Route path="plans" element={<Plans />} />
        <Route path="settings" element={<Settings />} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
    </Suspense>
  );
}
