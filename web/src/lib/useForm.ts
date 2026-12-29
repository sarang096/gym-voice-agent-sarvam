import { useState, type SyntheticEvent } from "react";
import { ApiError, errorText } from "./api";

const FINE = { error: "", fields: {} as Record<string, string> };

/** Sends a form and keeps what went wrong. A problem with one of the named boxes is in `fields`, to show right under
 * that box. Anything else is in `error`, to show next to the button. */
export function useForm(...boxes: string[]) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(FINE);

  /** work: does the sending. It may throw, or return a sentence that says what is wrong. */
  const run = (work: () => Promise<string | void>) => async (event: SyntheticEvent) => {
    event.preventDefault();
    setBusy(true);
    setProblem(FINE);
    try {
      const wrong = await work();
      if (wrong) setProblem({ ...FINE, error: wrong });
    } catch (e) {
      const all = Object.entries(e instanceof ApiError ? e.fields : {});
      const other = all.filter(([name]) => !boxes.includes(name)).map(([, sentence]) => sentence);
      setProblem({
        fields: Object.fromEntries(all.filter(([name]) => boxes.includes(name))),
        error: all.length ? other.join(" ") : errorText(e),
      });
    }
    setBusy(false);
  };
  return { busy, ...problem, run };
}
