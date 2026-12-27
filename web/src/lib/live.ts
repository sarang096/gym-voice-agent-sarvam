import { useEffect, useSyncExternalStore } from "react";
import { supabase } from "./supabase";

// One WebSocket for the whole dashboard. The backend says when something in this gym changed, and the
// open page loads its data again.
let connected = false;
const pages = new Set<() => void>();
const watchers = new Set<() => void>();

function setConnected(next: boolean) {
  if (next === connected) return;
  connected = next;
  watchers.forEach((w) => w());
}

/** Keeps the connection open, and opens it again if it drops. Returns the function that ends it. */
export function connectLive(): () => void {
  let socket: WebSocket | undefined;
  let retry = 0;
  let over = false;

  const open = async () => {
    const token = (await supabase()?.auth.getSession())?.data.session?.access_token;
    if (over) return;
    if (!token) {
      retry = window.setTimeout(open, 5_000);
      return;
    }
    const s = new WebSocket(`${location.origin.replace(/^http/, "ws")}/api/live`);
    socket = s;
    s.onopen = () => s.send(token);
    s.onmessage = () => {
      if (over) return;
      setConnected(true);
      pages.forEach((reload) => reload());
    };
    s.onclose = () => {
      if (over) return;
      setConnected(false);
      retry = window.setTimeout(open, 5_000);
    };
  };

  open();
  return () => {
    over = true;
    clearTimeout(retry);
    socket?.close();
    setConnected(false);
  };
}

/** Runs reload whenever the backend says something changed. */
export function useOnChange(reload: () => void, on: boolean) {
  useEffect(() => {
    if (!on) return;
    pages.add(reload);
    return () => {
      pages.delete(reload);
    };
  }, [reload, on]);
}

export const useConnected = () =>
  useSyncExternalStore(
    (w) => {
      watchers.add(w);
      return () => watchers.delete(w);
    },
    () => connected,
  );
