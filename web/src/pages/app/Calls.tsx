import { Megaphone } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ContactRow, isLive } from "../../components/calls";
import { buttonClass, Card, Chips, Empty, ErrorBox, Loading, PageTitle } from "../../components/ui";
import type { Contact } from "../../lib/types";
import { useData } from "../../lib/useData";

type Filter = "all" | "live" | "done" | "missed" | "waiting";

const TEST: Record<Filter, (c: Contact) => boolean> = {
  all: () => true,
  live: (c) => isLive(c) || (c.channel === "voice" && c.status === "ended"),
  done: (c) => c.status === "completed" || (c.channel === "whatsapp" && c.status === "sent"),
  missed: (c) => ["no_answer", "failed", "not_sent"].includes(c.status),
  waiting: (c) => c.status === "queued",
};

export default function Calls() {
  const calls = useData<Contact[]>("/calls?limit=200", 5_000);
  const [filter, setFilter] = useState<Filter>("all");
  const rows = calls.data ?? [];
  const shown = rows.filter(TEST[filter]);
  const count = (f: Filter) => rows.filter(TEST[f]).length;

  return (
    <>
      <PageTitle title="Calls">Every call and message, newest first. Open one to read what was said. This page updates by itself.</PageTitle>
      {calls.error ? (
        <ErrorBox retry={calls.reload}>{calls.error}</ErrorBox>
      ) : !calls.data ? (
        <Loading />
      ) : !rows.length ? (
        <Empty
          title="No calls yet"
          action={
            <Link to="/app/campaigns?new=1" className={buttonClass("primary")}>
              <Megaphone className="size-4" /> Start a campaign
            </Link>
          }
        >
          Calls show up here the moment they start, then fill in with the outcome and transcript.
        </Empty>
      ) : (
        <>
          <div className="mb-4">
            <Chips
              value={filter}
              onChange={setFilter}
              options={[
                ["all", "All", count("all")],
                ["live", "Happening now", count("live")],
                ["done", "Completed", count("done")],
                ["missed", "Didn't connect", count("missed")],
                ["waiting", "Waiting", count("waiting")],
              ]}
            />
          </div>
          <Card className="overflow-hidden">
            {shown.length ? (
              <ul className="divide-y divide-line">
                {shown.map((c) => (
                  <ContactRow key={c.id} c={c} />
                ))}
              </ul>
            ) : (
              <p className="px-5 py-10 text-center text-sm text-muted">Nothing here right now.</p>
            )}
          </Card>
        </>
      )}
    </>
  );
}
