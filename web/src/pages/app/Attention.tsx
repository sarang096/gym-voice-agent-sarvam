import { CircleDollarSign, MessageCircle, PauseCircle, Unlock } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import dumbbell from "../../assets/photos/dumbbell.webp";
import { Badge, Button, Card, Confirm, Empty, ErrorBox, Loading, PageTitle, useToast } from "../../components/ui";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { dateTime, day, money } from "../../lib/format";
import type { Attention as Data, Member } from "../../lib/types";
import { useData } from "../../lib/useData";

function Section({ icon, title, count, hint, children }: { icon: ReactNode; title: string; count: number; hint: string; children: ReactNode }) {
  return (
    <Card className="overflow-hidden">
      <div className="flex items-start gap-3 px-6 pt-6 pb-4">
        <span className="grid size-9 place-items-center rounded-xl bg-accent/10 text-accent">{icon}</span>
        <div>
          <h2 className="flex items-center gap-2 font-semibold">
            {title} <Badge tone={count ? "accent" : "muted"}>{count}</Badge>
          </h2>
          <p className="mt-0.5 text-xs text-muted">{hint}</p>
        </div>
      </div>
      {children}
    </Card>
  );
}

export default function Attention() {
  const { me } = useAuth();
  const tz = me!.gym!.timezone;
  const toast = useToast();
  const data = useData<Data>("/needs-attention", 10_000);
  const [paying, setPaying] = useState<Data["awaiting_payment"][number] | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  if (data.error) return <ErrorBox retry={data.reload}>{data.error}</ErrorBox>;
  if (!data.data) return <Loading />;
  const d = data.data;
  const clear = !d.on_hold.length && !d.awaiting_payment.length;

  return (
    <>
      <PageTitle title="Needs you">What the agent can't finish alone: payments to confirm, and members waiting for a person.</PageTitle>

      {clear && (
        <div className="mb-6">
          <Empty image={dumbbell} title="All clear">
            Nothing is waiting for you. New payments and holds show up here, and on the Overview.
          </Empty>
        </div>
      )}

      <div className="space-y-5">
        {d.awaiting_payment.length > 0 && (
          <Section icon={<CircleDollarSign className="size-5" />} title="Waiting for payment" count={d.awaiting_payment.length} hint="They said yes on a call. Mark it paid once the money is in, and their new plan starts.">
            <ul className="divide-y divide-line border-t border-line">
              {d.awaiting_payment.map((o) => (
                <li key={o.offer_id} className="flex flex-wrap items-center gap-4 px-6 py-4">
                  <div className="min-w-0 flex-1">
                    <Link to={`/app/members/${o.member_id}`} className="font-medium hover:text-accent">
                      {o.member_name}
                    </Link>
                    <p className="text-sm text-muted">{o.offer}</p>
                    <p className="text-xs text-muted/70">Said yes {dateTime(o.accepted_at, tz)}</p>
                  </div>
                  <span className="text-lg font-semibold">{money(o.amount)}</span>
                  <Button size="sm" onClick={() => setPaying(o)}>
                    Mark as paid
                  </Button>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {d.on_hold.length > 0 && (
          <Section icon={<PauseCircle className="size-5" />} title="On hold" count={d.on_hold.length} hint="No calls go to these members until you release them. Usually: call them back yourself first.">
            <ul className="divide-y divide-line border-t border-line">
              {d.on_hold.map((m) => (
                <li key={m.id} className="flex flex-wrap items-center gap-4 px-6 py-4">
                  <div className="min-w-0 flex-1">
                    <Link to={`/app/members/${m.id}`} className="font-medium hover:text-accent">
                      {m.name}
                    </Link>
                    <p className="text-sm text-muted">{m.on_hold}</p>
                    <p className="text-xs text-muted/70">{m.phone}</p>
                  </div>
                  <Button
                    size="sm"
                    variant="secondary"
                    busy={busy === m.id}
                    onClick={async () => {
                      setBusy(m.id);
                      try {
                        await api(`/members/${m.id}/release-hold`, "POST");
                        toast(`${m.name} can be called again`);
                        data.reload();
                      } catch (e) {
                        toast((e as Error).message, false);
                      }
                      setBusy(null);
                    }}
                  >
                    <Unlock className="size-4" /> Release hold
                  </Button>
                </li>
              ))}
            </ul>
          </Section>
        )}

        {d.recent_messages.length > 0 && (
          <Section icon={<MessageCircle className="size-5" />} title="Latest messages" count={d.recent_messages.length} hint="What members sent on WhatsApp. STOP and CALL ME are handled automatically.">
            <ul className="divide-y divide-line border-t border-line">
              {d.recent_messages.map((msg, i) => (
                <li key={i} className="flex items-start justify-between gap-4 px-6 py-3.5 text-sm">
                  <p className="min-w-0 flex-1 wrap-break-word">“{msg.text}”</p>
                  <span className="shrink-0 text-xs text-muted">
                    {msg.member_id ? (
                      <Link to={`/app/members/${msg.member_id}`} className="hover:text-accent">
                        Open member
                      </Link>
                    ) : (
                      "Not a member"
                    )}{" "}
                    · {dateTime(msg.at, tz)}
                  </span>
                </li>
              ))}
            </ul>
          </Section>
        )}
      </div>

      {paying && (
        <Confirm
          title="Mark as paid?"
          confirm={`Yes, ${money(paying.amount)} received`}
          onClose={() => setPaying(null)}
          onConfirm={async () => {
            try {
              const m = await api<Member>(`/offers/${paying.offer_id}/mark-paid`, "POST");
              toast(`${m.name} is paid up until ${day(m.expiry_date)}`);
              data.reload();
            } catch (e) {
              toast((e as Error).message, false);
            }
          }}
        >
          {paying.member_name}'s plan becomes “{paying.offer}”, and its end date is worked out for you. Only do this once the gym has the money.
        </Confirm>
      )}
    </>
  );
}
