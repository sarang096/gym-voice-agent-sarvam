import type { Session, SupabaseClient } from "@supabase/supabase-js";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import { initSupabase, type AuthSettings } from "./supabase";
import type { Me } from "./types";

type Auth = {
  /** false while we find out who is signed in */
  ready: boolean;
  /** null when Supabase isn't set up on this server */
  client: SupabaseClient | null;
  settings: AuthSettings;
  session: Session | null;
  /** the owner and their gym; null until loaded */
  me: Me | null;
  meError: string;
  refreshMe: () => Promise<void>;
  signOut: () => Promise<void>;
};

const Context = createContext<Auth>(null!);
export const useAuth = () => useContext(Context);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false);
  const [client, setClient] = useState<SupabaseClient | null>(null);
  const [settings, setSettings] = useState<AuthSettings>({ google: false, confirmEmail: false });
  const [session, setSession] = useState<Session | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [meError, setMeError] = useState("");

  useEffect(() => {
    let unsubscribe = () => {};
    let live = true;
    initSupabase().then(async (s) => {
      if (!live) return;
      if (s) {
        setClient(s.client);
        setSettings(s.settings);
        const { data } = s.client.auth.onAuthStateChange((_event, next) => setSession(next));
        unsubscribe = () => data.subscription.unsubscribe();
        setSession((await s.client.auth.getSession()).data.session);
      }
      setReady(true);
    });
    return () => {
      live = false;
      unsubscribe();
    };
  }, []);

  const userId = session?.user.id;
  const refreshMe = useCallback(async () => {
    setMeError("");
    try {
      setMe(await api<Me>("/me"));
    } catch (e) {
      setMeError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    setMe(null);
    if (userId) refreshMe();
  }, [userId, refreshMe]);

  const signOut = useCallback(async () => {
    await client?.auth.signOut();
  }, [client]);

  return (
    <Context.Provider value={{ ready, client, settings, session, me, meError, refreshMe, signOut }}>
      {children}
    </Context.Provider>
  );
}
