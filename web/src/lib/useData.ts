import { useCallback, useEffect, useRef, useState } from "react";
import { api, errorText } from "./api";
import { useConnected, useOnChange } from "./live";

const BACKUP_MS = 30_000;

/** Loads a GET endpoint. With everyMs, keeps it fresh (live call statuses): the backend says when something
 * changed. While that connection is down, it asks every everyMs instead, and every 30 seconds as a backup. */
export function useData<T>(path: string | null, everyMs = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const latest = useRef(0);
  const live = useConnected();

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
      if (request === latest.current) setError(errorText(e));
    }
  }, [path]);

  useEffect(() => {
    setData(null);
    setError("");
    reload();
  }, [reload]);

  useOnChange(reload, everyMs > 0);
  useEffect(() => {
    if (!everyMs) return;
    const timer = setInterval(() => {
      if (!document.hidden) reload();
    }, live ? BACKUP_MS : everyMs);
    return () => clearInterval(timer);
  }, [reload, everyMs, live]);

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
