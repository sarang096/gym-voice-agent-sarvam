import { Eye, EyeOff, MailCheck } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { AuthLayout, GoogleButton } from "../components/AuthLayout";
import { Button, ErrorBox, Field } from "../components/ui";
import { useAuth } from "../lib/auth";
import { ApiError } from "../lib/api";
import { looksLikeEmail, signInProblem, TAKEN } from "../lib/supabase";
import { useForm } from "../lib/useForm";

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

export function Login() {
  const { client, notice } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, error, run } = useForm();

  // Once signed in, the page swaps itself for the dashboard (see GuestOnly in App)
  const submit = run(async () => {
    const { error } = await client!.auth.signInWithPassword({ email, password });
    if (error) return signInProblem(error);
  });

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
      {notice && !error && (
        <p role="status" className="mb-6 rounded-xl border border-warn/30 bg-warn/8 px-4 py-3 text-sm text-warn">
          {notice}
        </p>
      )}
      <GoogleButton label="Continue with Google" />
      <form onSubmit={submit} className="space-y-4">
        <Field label="Email">
          <input className="field" type="email" autoComplete="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password">
          <PasswordInput value={password} onChange={setPassword} autoComplete="current-password" />
        </Field>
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
  const { busy, error, fields, run } = useForm("email");

  const submit = run(async () => {
    if (!looksLikeEmail(email)) throw new ApiError("", { email: "Enter your full email address, such as name@gmail.com." });
    const { data, error } = await client!.auth.signUp({
      email,
      password,
      options: { emailRedirectTo: `${location.origin}/onboarding` },
    });
    if (error) return signInProblem(error);
    // For an address that already has an account, Supabase sends nothing and only shows it by an empty list
    if (data.user?.identities?.length === 0) throw new ApiError("", { email: TAKEN });
    if (!data.session) setCheckInbox(true); // the project asks new users to confirm their email first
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
            <Field label="Work email" error={fields.email}>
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
