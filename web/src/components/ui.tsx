import { CircleAlert, CircleCheck, LoaderCircle, X } from "lucide-react";
import { Link } from "react-router-dom";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type ReactNode,
} from "react";
import type { Tone } from "../lib/format";

const cx = (...c: (string | false | undefined)[]) => c.filter(Boolean).join(" ");

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md" | "lg";
  busy?: boolean;
};

export const buttonClass = (variant: ButtonProps["variant"] = "primary", size: ButtonProps["size"] = "md") =>
  cx(
    "inline-flex items-center justify-center gap-2 rounded-lg font-semibold transition-colors cursor-pointer",
    "disabled:cursor-not-allowed",
    size === "sm" && "px-3 py-1.5 text-sm",
    size === "md" && "px-4 py-2.5 text-sm",
    size === "lg" && "px-6 py-3.5 text-base",
    // Switched off: plain grey, not faded lime. Busy (waiting on the server): stays lime with a spinner.
    variant === "primary" &&
      "glow bg-accent text-ink hover:bg-[#d4fb55] disabled:bg-raised disabled:text-muted aria-busy:disabled:bg-accent aria-busy:disabled:text-ink aria-busy:disabled:opacity-80",
    variant !== "primary" && "disabled:opacity-50",
    variant === "secondary" && "border border-line bg-raised text-text hover:border-accent/50 hover:text-white",
    variant === "ghost" && "text-muted hover:bg-raised hover:text-text",
    variant === "danger" && "border border-bad/40 text-bad hover:bg-bad/10",
  );

export function Button({ variant, size, busy, className, children, disabled, type = "button", ...rest }: ButtonProps) {
  return (
    <button type={type} className={cx(buttonClass(variant, size), className)} disabled={disabled || busy} aria-busy={busy || undefined} {...rest}>
      {busy && <LoaderCircle className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

/** error: what isn't right in this box. It takes the hint's place, and the cursor goes to the first box that has one. */
export function Field({ label, hint, error, children }: { label: string; hint?: ReactNode; error?: string; children: ReactNode }) {
  const ref = useRef<HTMLLabelElement>(null);
  useEffect(() => {
    if (error && !document.activeElement?.closest("[data-invalid]")) ref.current!.querySelector<HTMLElement>("input, select, textarea")?.focus();
  }, [error]);
  return (
    <label ref={ref} className="block" data-invalid={error ? true : undefined}>
      <span className="mb-1.5 block text-sm font-medium">{label}</span>
      {children}
      {error ? (
        <span role="alert" className="mt-1 block text-xs text-bad">
          {error}
        </span>
      ) : (
        hint && <span className="mt-1 block text-xs text-muted">{hint}</span>
      )}
    </label>
  );
}

export function Check({ label, checked, onChange }: { label: ReactNode; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex cursor-pointer items-start gap-3 text-sm">
      <input type="checkbox" className="mt-0.5 size-4 accent-accent" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  );
}

const TONES: Record<Tone, string> = {
  good: "bg-good/12 text-good",
  warn: "bg-warn/12 text-warn",
  bad: "bg-bad/12 text-bad",
  info: "bg-info/12 text-info",
  accent: "bg-accent/15 text-accent",
  muted: "bg-white/6 text-muted",
};

export function Badge({ tone = "muted", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={cx("inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap", TONES[tone])}>{children}</span>;
}

/** spot: the pointer-following glow, for cards you can click or that you want to stand out */
export function Card({ className, spot, children }: { className?: string; spot?: boolean; children: ReactNode }) {
  return <div className={cx("rounded-2xl border border-line bg-panel", spot && "spotlight", className)}>{children}</div>;
}

/** A row of filter buttons; the chosen one is lit. */
export function Chips<T extends string>({ value, onChange, options }: { value: T; onChange: (v: T) => void; options: [T, string, number?][] }) {
  return (
    <div className="flex flex-wrap gap-2" role="radiogroup">
      {options.map(([key, label, count]) => (
        <button
          key={key}
          type="button"
          role="radio"
          aria-checked={value === key}
          onClick={() => onChange(key)}
          className={cx(
            "cursor-pointer rounded-full border px-3.5 py-1.5 text-sm font-medium transition-colors",
            value === key ? "border-accent bg-accent text-ink" : "border-line text-muted hover:border-accent/40 hover:text-text",
          )}
        >
          {label}
          {count !== undefined && <span className={cx("ml-1.5 text-xs", value === key ? "text-ink/70" : "text-muted/70")}>{count}</span>}
        </button>
      ))}
    </div>
  );
}

/** A headline number: label, value, and an optional line under it. */
export function Stat({ label, value, sub, icon, lit, to }: { label: string; value: ReactNode; sub?: ReactNode; icon?: ReactNode; lit?: boolean; to?: string }) {
  const body = (
    <>
      <div className="flex items-center justify-between gap-2 text-sm text-muted">
        <span>{label}</span>
        {icon && <span className={lit ? "text-accent" : "text-muted/70"}>{icon}</span>}
      </div>
      <p className={cx("mt-3 text-4xl font-semibold tracking-tight", lit && "text-accent")}>{value}</p>
      {sub && <p className="mt-1.5 text-xs text-muted">{sub}</p>}
    </>
  );
  const box = cx("spotlight block rounded-2xl border bg-panel p-5", lit ? "border-accent/40" : "border-line");
  return to ? (
    <Link to={to} className={cx(box, "transition-transform hover:-translate-y-0.5")}>
      {body}
    </Link>
  ) : (
    <div className={box}>{body}</div>
  );
}

export function PageTitle({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="headline text-4xl sm:text-5xl">{title}</h1>
        {children && <p className="mt-2 max-w-2xl text-sm text-muted">{children}</p>}
      </div>
      {action}
    </div>
  );
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-16 text-sm text-muted" role="status">
      <LoaderCircle className="size-5 animate-spin" aria-hidden /> {label}
    </div>
  );
}

export function ErrorBox({ children, retry }: { children: ReactNode; retry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 rounded-xl border border-bad/30 bg-bad/8 px-4 py-3 text-sm text-bad">
      <CircleAlert className="size-4 shrink-0" aria-hidden />
      <span className="flex-1">{children}</span>
      {retry && (
        <Button size="sm" variant="secondary" onClick={retry}>
          Try again
        </Button>
      )}
    </div>
  );
}

export function Empty({ image, title, children, action }: { image?: string; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="relative overflow-hidden rounded-2xl border border-line bg-panel px-6 py-14 text-center">
      {image && <img src={image} alt="" className="absolute inset-0 size-full object-cover opacity-20" />}
      <div className="relative mx-auto max-w-md">
        <h2 className="headline text-3xl">{title}</h2>
        {children && <p className="mt-2 text-sm text-muted">{children}</p>}
        {action && <div className="mt-5 flex justify-center gap-3">{action}</div>}
      </div>
    </div>
  );
}

/** A native dialog: the browser traps focus and closes it on Escape for us. */
export function Modal({ title, onClose, side, children }: { title: string; onClose: () => void; side?: boolean; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    if (!dialog.open) dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onMouseDown={(e) => e.target === ref.current && onClose()}
      className={cx(
        "border-line bg-panel text-text backdrop:bg-black/70",
        side
          ? "animate-slide-in mr-0 ml-auto h-dvh max-h-dvh w-full max-w-xl border-l"
          : "animate-fade-up m-auto w-[min(32rem,calc(100vw-2rem))] rounded-2xl border",
      )}
    >
      <div className={cx("flex max-h-full flex-col", side && "h-full")}>
        <div className="flex items-center justify-between gap-3 border-b border-line px-6 py-4">
          <h2 className="headline text-2xl">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="cursor-pointer rounded-md p-1 text-muted hover:text-text">
            <X className="size-5" />
          </button>
        </div>
        <div className="overflow-y-auto px-6 py-5">{children}</div>
      </div>
    </dialog>
  );
}

export function Confirm({ title, confirm, onConfirm, onClose, children }: { title: string; confirm: string; onConfirm: () => Promise<void> | void; onClose: () => void; children: ReactNode }) {
  const [busy, setBusy] = useState(false);
  return (
    <Modal title={title} onClose={onClose}>
      <p className="text-sm text-muted">{children}</p>
      <div className="mt-6 flex justify-end gap-3">
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
        <Button
          variant="danger"
          busy={busy}
          onClick={async () => {
            setBusy(true);
            await onConfirm();
            onClose();
          }}
        >
          {confirm}
        </Button>
      </div>
    </Modal>
  );
}

// --- short messages at the bottom of the screen
type Toast = { id: number; text: string; ok: boolean };
const ToastContext = createContext<(text: string, ok?: boolean) => void>(() => {});
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const next = useRef(0);
  const show = useCallback((text: string, ok = true) => {
    const id = ++next.current;
    setToasts((t) => [...t, { id, text, ok }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), ok ? 4500 : 8000); // a problem takes longer to read
  }, []);
  return (
    <ToastContext.Provider value={show}>
      {children}
      {/* a popover sits above open dialogs, so messages stay visible over the member panel */}
      <Toasts toasts={toasts} />
    </ToastContext.Provider>
  );
}

function Toasts({ toasts }: { toasts: Toast[] }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const box = ref.current!;
    if (box.matches(":popover-open")) box.hidePopover();
    if (toasts.length) box.showPopover();
  }, [toasts]);
  return (
    <div ref={ref} popover="manual" role="status" className="fixed inset-auto right-4 bottom-4 m-0 flex-col gap-2 overflow-visible bg-transparent p-0 open:flex">
      {toasts.map((t) => (
        <div key={t.id} className="animate-fade-up flex max-w-sm items-start gap-2.5 rounded-xl border border-line bg-raised px-4 py-3 text-sm text-text shadow-2xl">
          {t.ok ? <CircleCheck className="size-4 shrink-0 text-good" aria-hidden /> : <CircleAlert className="size-4 shrink-0 text-bad" aria-hidden />}
          {t.text}
        </div>
      ))}
    </div>
  );
}
