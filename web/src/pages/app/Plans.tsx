import { Pencil, Plus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Badge, Button, Check, ErrorBox, Field, Loading, Modal, PageTitle, useToast } from "../../components/ui";
import { api } from "../../lib/api";
import { money } from "../../lib/format";
import type { Plan } from "../../lib/types";
import { useData } from "../../lib/useData";

type Draft = Omit<Plan, "id">;
const MAX_DESCRIPTION = 600; // the API's limit
const BLANK: Draft = {
  name: "",
  price: 1500,
  duration_days: 30,
  off_peak: false,
  max_discount_pct: 10,
  description:
    "Full use of the gym. There are dumbbells, barbells, squat racks, weight machines, treadmills and cycles. A trainer is on the floor to help with your form and your workout plan. Lockers and drinking water are included.",
  new_members_only: false,
};

export default function Plans() {
  const plans = useData<Plan[]>("/plans");
  const [editing, setEditing] = useState<Plan | "new" | null>(null);

  return (
    <>
      <PageTitle
        title="Plans"
        action={
          <Button onClick={() => setEditing("new")}>
            <Plus className="size-4" /> Add plan
          </Button>
        }
      >
        The only prices the agent may offer. It picks from these by the member's reason, and never goes past each plan's discount limit. When a
        member asks about a plan, it explains it from the description. Those start as examples, so change anything that isn't true for your gym.
      </PageTitle>

      {plans.error ? (
        <ErrorBox retry={plans.reload}>{plans.error}</ErrorBox>
      ) : !plans.data ? (
        <Loading />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {plans.data.map((p) => (
            <div key={p.id} className="spotlight group flex flex-col rounded-2xl border border-line bg-panel p-6">
              <h2 className="headline text-3xl">{p.name}</h2>
              <p className="mt-5 text-4xl font-semibold tracking-tight">
                {money(p.price)}
                <span className="ml-1.5 text-sm font-normal text-muted">/ {p.duration_days} days</span>
              </p>
              <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted">
                <span className="mr-auto">≈ {money(Math.round((p.price / p.duration_days) * 30))} a month</span>
                {p.new_members_only && <Badge tone="accent">New members</Badge>}
                {p.off_peak && <Badge tone="info">Off-peak</Badge>}
              </div>
              <p className="mt-5 line-clamp-5 text-sm whitespace-pre-line">
                {p.description || <span className="text-muted">No description yet. If a member asks what's included, the agent sends them to the front desk.</span>}
              </p>
              <p className="mt-4 flex-1 border-t border-line pt-4 text-sm text-muted">
                {p.max_discount_pct ? (
                  <>
                    The agent may take up to <span className="font-semibold text-text">{p.max_discount_pct}% off</span>, so at least{" "}
                    {money(Math.round(p.price * (1 - p.max_discount_pct / 100)))}.
                  </>
                ) : (
                  "Always offered at full price."
                )}
                {p.new_members_only && " Only for people who want to join. After it, they move to a regular plan."}
              </p>
              <Button size="sm" variant="secondary" className="mt-5 self-start" onClick={() => setEditing(p)}>
                <Pencil className="size-3.5" /> Edit
              </Button>
            </div>
          ))}
        </div>
      )}
      <p className="mt-6 text-xs text-muted">Changing a price affects offers made from now on. Offers members already accepted keep their price.</p>

      {editing && (
        <PlanForm
          plan={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            plans.reload();
          }}
        />
      )}
    </>
  );
}

function PlanForm({ plan, onClose, onSaved }: { plan: Plan | null; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [form, setForm] = useState<Draft>({ ...BLANK, ...plan });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (patch: Partial<Draft>) => setForm((f) => ({ ...f, ...patch }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const body = { name: form.name.trim(), price: form.price, duration_days: form.duration_days, off_peak: form.off_peak, max_discount_pct: form.max_discount_pct, description: form.description.trim(), new_members_only: form.new_members_only };
      await (plan ? api(`/plans/${plan.id}`, "PATCH", body) : api("/plans", "POST", body));
      toast(plan ? "Plan saved" : "Plan added");
      onSaved();
    } catch (err) {
      setError((err as Error).message);
    }
    setBusy(false);
  }

  return (
    <Modal title={plan ? "Edit plan" : "Add plan"} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Name" hint="The agent says this name on calls.">
          <input className="field" required autoFocus value={form.name} onChange={(e) => set({ name: e.target.value })} />
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Price (₹)">
            <input className="field" type="number" min={0} required value={form.price} onChange={(e) => set({ price: Number(e.target.value) })} />
          </Field>
          <Field label="Length (days)">
            <input className="field" type="number" min={1} required value={form.duration_days} onChange={(e) => set({ duration_days: Number(e.target.value) })} />
          </Field>
        </div>
        <Field
          label="Description"
          hint={`When a member asks the agent to explain this plan, it answers from this and adds nothing. Keep only what's true for your gym, and leave the price out: the agent already knows it. ${MAX_DESCRIPTION - form.description.length} characters left.`}
        >
          <textarea className="field" rows={6} maxLength={MAX_DESCRIPTION} value={form.description} onChange={(e) => set({ description: e.target.value })} />
        </Field>
        <Field label="Biggest discount the agent may give (%)" hint="0 means always full price.">
          <input className="field" type="number" min={0} max={100} value={form.max_discount_pct} onChange={(e) => set({ max_discount_pct: Number(e.target.value) })} />
        </Field>
        <Check label="Off-peak plan (offered first to members who say it's too expensive)" checked={form.off_peak} onChange={(v) => set({ off_peak: v })} />
        <Check label="Only for new members (offered to people who want to join, never to members)" checked={form.new_members_only} onChange={(v) => set({ new_members_only: v })} />
        {error && <ErrorBox>{error}</ErrorBox>}
        <div className="flex justify-end gap-3 pt-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" busy={busy}>
            {plan ? "Save plan" : "Add plan"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
