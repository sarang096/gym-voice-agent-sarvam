import { isAuthRetryableFetchError, type Session, type SupabaseClient } from "@supabase/supabase-js";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, errorText } from "./api";
import { initSupabase, signInProblem, type AuthSettings } from "./supabase";
import type { Me } from "./types";

type Auth = {
  /** false while we find out who is signed in */
  ready: boolean;
  /** null when Supabase isn't set up on this server */
  client: SupabaseClient | null;
  settings: AuthSettings;
  session: Session | null;
  /** the server or the sign-in service couldn't be reached, so we don't know who is signed in */
  offline: boolean;
  /** why they have to sign in: they were signed out, or came from a link that no longer works */
  notice: string;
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
  const [offline, setOffline] = useState(false);
  const [notice, setNotice] = useState("");
  const leaving = useRef(false); // they pressed "Sign out" themselves
  const [me, setMe] = useState<Me | null>(null);
  const [meError, setMeError] = useState("");

  useEffect(() => {
    let unsubscribe = () => {};
    let live = true;
    const start = async () => {
      const s = await initSupabase();
      if (!live || !s) return;
      setClient(s.client);
      setSettings(s.settings);
      const { auth } = s.client;
      const { data } = auth.onAuthStateChange((event, next) => {
        if (next) {
          setNotice("");
          setOffline(false);
        } else if (event === "SIGNED_OUT") {
          if (!leaving.current) setNotice("You've been signed out. Sign in again to carry on.");
          leaving.current = false;
        }
        setSession(next);
      });
      unsubscribe = () => data.subscription.unsubscribe();
      const link = await auth.initialize(); // has an error when they came from a link that no longer works
      const saved = await auth.getSession();
      if (!saved.data.session) {
        if (isAuthRetryableFetchError(link.error ?? saved.error)) setOffline(true);
        else if (link.error) setNotice(signInProblem(link.error));
      }
      setSession(saved.data.session);
    };
    start()
      .catch(() => setOffline(true))
      .finally(() => live && setReady(true));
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
      setMeError(errorText(e));
    }
  }, []);

  useEffect(() => {
    setMe(null);
    if (userId) refreshMe();
  }, [userId, refreshMe]);

  const signOut = useCallback(async () => {
    leaving.current = true;
    // Without a connection the service can't end the session everywhere, but this browser can still forget it
    if ((await client?.auth.signOut())?.error) await client!.auth.signOut({ scope: "local" });
  }, [client]);

  return (
    <Context.Provider value={{ ready, client, settings, session, offline, notice, me, meError, refreshMe, signOut }}>
      {children}
    </Context.Provider>
  );
}
