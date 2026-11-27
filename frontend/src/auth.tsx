import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { Platform } from "react-native";

import { api, loadToken, saveToken, setUnauthorizedHandler } from "@/src/api";
import { registerForPush } from "@/src/push";

export type Membership = {
  id: string;
  plan_name: string;
  status: string;
  start_date: string;
  end_date: string;
  visits_total: number;
  visits_used: number;
  visits_remaining: number;
  days_left: number;
  renewal_due: boolean;
  next_eligible_visit: string;
  plan_id: string;
  household_id: string;
  plan_snapshot: any;
};
export type User = { id: string; name: string; mobile: string; email?: string; role: string; status: string; notif_prefs?: any };

type Ctx = {
  ready: boolean;
  user: User | null;
  membership: Membership | null;
  unread: number;
  isMember: boolean;
  refresh: () => Promise<void>;
  signIn: (token: string) => Promise<void>;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<Ctx>(null as any);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [ready, setReady] = useState(false);
  const [user, setUser] = useState<User | null>(null);
  const [membership, setMembership] = useState<Membership | null>(null);
  const [unread, setUnread] = useState(0);

  const clear = useCallback(async () => {
    await saveToken(null);
    setUser(null);
    setMembership(null);
    setUnread(0);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const me = await api("/me");
      setUser(me.user);
      setMembership(me.membership);
      setUnread(me.unread);
    } catch (e: any) {
      if (e.status === 401) await clear();
    }
  }, [clear]);

  useEffect(() => {
    setUnauthorizedHandler(() => clear());
    (async () => {
      const t = await loadToken();
      if (t) await refresh();
      setReady(true);
    })();
  }, [refresh, clear]);

  useEffect(() => {
    if (user && Platform.OS !== "web") registerForPush().catch(() => {});
  }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const signIn = useCallback(async (token: string) => {
    await saveToken(token);
    await refresh();
  }, [refresh]);

  const signOut = useCallback(async () => {
    try {
      await api("/auth/logout", { method: "POST" });
    } catch {}
    await clear();
  }, [clear]);

  return (
    <AuthContext.Provider
      value={{ ready, user, membership, unread, isMember: !!membership && membership.status === "active", refresh, signIn, signOut }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
