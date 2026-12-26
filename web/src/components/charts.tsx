/** A meter list of parts of one total: one row per part, a name, its count, and a bar of its share. */
export function Meters({ rows, total }: { rows: { label: string; value: number }[]; total: number }) {
  return (
    <ol className="space-y-3.5">
      {rows.map((r) => {
        const pct = total ? Math.round((r.value / total) * 100) : 0;
        return (
          <li key={r.label} className="group" title={`${r.value} of ${total} · ${pct}%`}>
            <div className="mb-1.5 flex items-baseline justify-between gap-3 text-sm">
              <span className="text-muted group-hover:text-text">{r.label}</span>
              <span className="font-semibold">{r.value}</span>
            </div>
            <div className="h-2 rounded-sm bg-accent/12">
              <div className="h-full rounded-r-sm bg-accent transition-[width] duration-700" style={{ width: `${total ? (r.value / total) * 100 : 0}%` }} />
            </div>
          </li>
        );
      })}
    </ol>
  );
}

/** The funnel from call to payment as a meter list: one row per step, a name, one number, and a bar.
 * Each bar is that step's share of the first step. Hover a row for the exact share. */
export function Funnel({ steps }: { steps: { label: string; value: number }[] }) {
  const base = steps[0]?.value ?? 0;
  return (
    <ol className="space-y-4">
      {steps.map((s, i) => {
        const share = base ? s.value / base : 0;
        const pct = Math.round(share * 100);
        const of = i === 0 ? `${s.value} in total` : `${s.value} of ${base} · ${pct}%`;
        return (
          <li key={s.label} className="group relative" title={of}>
            <div className="mb-1.5 flex items-baseline justify-between gap-3 text-sm">
              <span className="text-muted transition-colors group-hover:text-text">{s.label}</span>
              <span className="font-semibold">{s.value.toLocaleString("en-IN")}</span>
            </div>
            <div className="h-2.5 rounded-sm bg-accent/12">
              <div
                className="h-full rounded-r-sm bg-accent transition-[width,background-color] duration-700 group-hover:bg-[#dcff66]"
                style={{ width: `${Math.max(share * 100, s.value ? 1.5 : 0)}%` }}
              />
            </div>
            <span className="pointer-events-none absolute -top-8 right-0 rounded-md border border-line bg-raised px-2 py-1 text-xs whitespace-nowrap text-text opacity-0 shadow-lg transition-opacity group-hover:opacity-100">
              {of}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
