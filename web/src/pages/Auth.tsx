import { Eye, EyeOff, MailCheck } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AuthLayout, GoogleButton } from "../components/AuthLayout";
import { Button, ErrorBox, Field, Loading, useToast } from "../components/ui";
import { useAuth } from "../lib/auth";

/** Supabase's messages, in plainer words. */
function plain(message: string) {
  const m = message.toLowerCase();
  if (m.includes("invalid login credentials")) return "That email and password don't match. Try again, or reset your password.";
  if (m.includes("already registered")) return "There's already an account with this email. Sign in instead.";
  if (m.includes("email not confirmed")) return "Confirm your email first: open the link we sent you.";
  if (m.includes("rate limit") || m.includes("for security purposes")) return "Too many tries. Wait a minute, then try again.";
  if (m.includes("weak") || m.includes("at least")) return "Choose a longer password, with at least 8 characters.";
  return message;
}

function PasswordInput({ value, onChange, autoComplete }: { value: string; onChange: (v: string) => void; autoComplete: string }) {
  const [show, setShow] = useState(false);
  return (
    <div className="relative">
      <input
        className="field pr-11"
        type={show ? "text" : "password"}
        autoComplete={autoComplete}
        required
        minLength={autoComplete === "new-password" ? 8 : undefined}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
      <button
        type="button"
        onClick={() => setShow(!show)}
        aria-label={show ? "Hide password" : "Show password"}
        className="absolute inset-y-0 right-0 grid w-11 cursor-pointer place-items-center text-muted hover:text-text"
      >
        {show ? <EyeOff className="size-4.5" /> : <Eye className="size-4.5" />}
      </button>
    </div>
  );
}

function Sent({ children }: { children: ReactNode }) {
  return (
    <div className="animate-fade-up rounded-2xl border border-accent/30 bg-accent/8 p-5 text-sm">
      <MailCheck className="size-6 text-accent" aria-hidden />
      <p className="mt-3 leading-relaxed">{children}</p>
    </div>
  );
}

function useForm() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = (work: () => Promise<string | null | undefined>) => async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const problem = await work();
      if (problem) setError(plain(problem));
    } catch {
      setError("Can't reach the sign-in service. Check your connection.");
    }
    setBusy(false);
  };
  return { busy, error, run };
}

export function Login() {
  const { client } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, error, run } = useForm();

  // Once signed in, the page swaps itself for the dashboard (see GuestOnly in App)
  const submit = run(async () => (await client!.auth.signInWithPassword({ email, password })).error?.message);

  return (
    <AuthLayout
      title="Welcome back"
      subtitle="Sign in to see today's renewals."
      footer={
        <>
          New here?{" "}
          <Link to="/signup" className="link">
            Create your gym
          </Link>
        </>
      }
    >
      <GoogleButton label="Continue with Google" />
      <form onSubmit={submit} className="space-y-4">
        <Field label="Email">
          <input className="field" type="email" autoComplete="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <div>
          <div className="mb-1.5 flex items-center justify-between text-sm">
            <span className="font-medium">Password</span>
            <Link to="/forgot-password" className="text-muted hover:text-accent">
              Forgot password?
            </Link>
          </div>
          <PasswordInput value={password} onChange={setPassword} autoComplete="current-password" />
        </div>
        {error && <ErrorBox>{error}</ErrorBox>}
        <Button type="submit" size="lg" busy={busy} className="w-full">
          Sign in
        </Button>
      </form>
    </AuthLayout>
  );
}

export function Signup() {
  const { client } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [checkInbox, setCheckInbox] = useState(false);
  const { busy, error, run } = useForm();

  const submit = run(async () => {
    const { data, error } = await client!.auth.signUp({
      email,
      password,
      options: { emailRedirectTo: `${location.origin}/onboarding` },
    });
    if (error) return error.message;
    if (!data.session) setCheckInbox(true); // the project asks new users to confirm their email first
    return null;
  });

  return (
    <AuthLayout
      title="Create your gym"
      subtitle="Two minutes to set up. Try it with sample members before anyone gets a real call."
      footer={
        <>
          Already have an account?{" "}
          <Link to="/login" className="link">
            Sign in
          </Link>
        </>
      }
    >
      {checkInbox ? (
        <Sent>
          We sent a link to <strong>{email}</strong>. Open it to confirm your email, and you'll come straight back here to name your gym.
        </Sent>
      ) : (
        <>
          <GoogleButton label="Sign up with Google" />
          <form onSubmit={submit} className="space-y-4">
            <Field label="Work email">
              <input className="field" type="email" autoComplete="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
            </Field>
            <Field label="Password" hint="At least 8 characters.">
              <PasswordInput value={password} onChange={setPassword} autoComplete="new-password" />
            </Field>
            {error && <ErrorBox>{error}</ErrorBox>}
            <Button type="submit" size="lg" busy={busy} className="w-full">
              Create account
            </Button>
          </form>
        </>
      )}
    </AuthLayout>
  );
}

export function ForgotPassword() {
  const { client } = useAuth();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const { busy, error, run } = useForm();

  const submit = run(async () => {
    const { error } = await client!.auth.resetPasswordForEmail(email, { redirectTo: `${location.origin}/reset-password` });
    if (error) return error.message;
    setSent(true);
    return null;
  });

  return (
    <AuthLayout
      title="Reset password"
      subtitle="We'll email you a link to choose a new one."
      footer={
        <>
          Remembered it?{" "}
          <Link to="/login" className="link">
            Sign in
          </Link>
        </>
      }
    >
      {sent ? (
        <Sent>
          If there's an account for <strong>{email}</strong>, a reset link is on its way. It works once, so use the newest email if you asked
          more than once.
        </Sent>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          <Field label="Email">
            <input className="field" type="email" autoComplete="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          {error && <ErrorBox>{error}</ErrorBox>}
          <Button type="submit" size="lg" busy={busy} className="w-full">
            Send reset link
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}

export function ResetPassword() {
  const { client, ready, session } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const { busy, error, run } = useForm();

  // The link in the email signs the person in for this one purpose, so a session means it worked
  const submit = run(async () => {
    if (password !== again) return "The two passwords don't match.";
    const { error } = await client!.auth.updateUser({ password });
    if (error) return error.message;
    toast("Password changed. You're signed in.");
    navigate("/app", { replace: true });
    return null;
  });

  return (
    <AuthLayout title="New password" subtitle="Choose a new password for your account.">
      {!ready ? (
        <Loading />
      ) : !session ? (
        <ErrorBox>
          This reset link has expired or was already used.{" "}
          <Link to="/forgot-password" className="font-semibold underline">
            Send a new one
          </Link>
          .
        </ErrorBox>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          <Field label="New password" hint="At least 8 characters.">
            <PasswordInput value={password} onChange={setPassword} autoComplete="new-password" />
          </Field>
          <Field label="Type it again">
            <PasswordInput value={again} onChange={setAgain} autoComplete="new-password" />
          </Field>
          {error && <ErrorBox>{error}</ErrorBox>}
          <Button type="submit" size="lg" busy={busy} className="w-full">
            Save password
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
