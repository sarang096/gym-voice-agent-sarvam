import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

/** Loads a GET endpoint. With everyMs, keeps it fresh while the tab is visible (live call statuses). */
export function useData<T>(path: string | null, everyMs = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const latest = useRef(0);

  const reload = useCallback(async () => {
    if (!path) return;
    const request = ++latest.current;
    try {
      const next = await api<T>(path);
      if (request === latest.current) {
        setData(next);
        setError("");
      }
    } catch (e) {
      if (request === latest.current) setError((e as Error).message);
    }
  }, [path]);

  useEffect(() => {
    setData(null);
    setError("");
    reload();
    if (!everyMs) return;
    const timer = setInterval(() => {
      if (!document.hidden) reload();
    }, everyMs);
    return () => clearInterval(timer);
  }, [reload, everyMs]);

  return { data, error, reload };
}

/** The value, once it has stopped changing for a moment (for search boxes). */
export function useDebounced<T>(value: T, ms = 250) {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return settled;
}
