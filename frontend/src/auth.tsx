import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { Platform } from "react-native";

import { api, loadToken, saveToken, setUnauthorizedHandler } from "@/src/api";
import { registerForPush, unregisterPush, watchPushToken } from "@/src/push";
import { toast } from "@/src/ui";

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
export type User = { id: string; name: string; mobile: string; email?: string; role: string; status: string; notif_prefs?: any; has_pin?: boolean };

type Ctx = {
  ready: boolean;
  user: User | null;
  membership: Membership | null;
  unread: number;
  isMember: boolean;
  googleProfile: GoogleProfile | null;
  setGoogleProfile: (g: GoogleProfile | null) => void;
  completeGoogle: (sessionId: string) => Promise<"signed_in" | "needs_profile">;
  refresh: () => Promise<void>;
  signIn: (token: string) => Promise<void>;
  signOut: () => Promise<void>;
};
export type GoogleProfile = { google_token: string; email: string; name: string };

const AuthContext = createContext<Ctx>(null as any);
const usedSessionIds = new Set<string>();

function webSessionId(): string | null {
  if (Platform.OS !== "web" || typeof window === "undefined") return null;
  const m = (window.location.hash + "&" + window.location.search).match(/[?#&]session_id=([^&#]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

function cleanWebUrl() {
  const url = new URL(window.location.href);
  url.searchParams.delete("session_id");
  const hash = url.hash.replace(/^#/, "").split("&").filter((p) => p && !p.startsWith("session_id=")).join("&");
  url.hash = hash ? `#${hash}` : "";
  window.history.replaceState(window.history.state, "", url.toString());
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [ready, setReady] = useState(false);
  const [user, setUser] = useState<User | null>(null);
  const [membership, setMembership] = useState<Membership | null>(null);
  const [unread, setUnread] = useState(0);
  const [googleProfile, setGoogleProfile] = useState<GoogleProfile | null>(null);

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

  const completeGoogle = useCallback(async (sessionId: string) => {
    if (usedSessionIds.has(sessionId)) throw new Error("Google sign-in already in progress");
    usedSessionIds.add(sessionId);
    const r = await api("/auth/google", { body: { session_id: sessionId }, auth: false });
    if (r.status === "signed_in") {
      await saveToken(r.token);
      await refresh();
      return "signed_in" as const;
    }
    setGoogleProfile({ google_token: r.google_token, email: r.email, name: r.name });
    return "needs_profile" as const;
  }, [refresh]);

  useEffect(() => {
    setUnauthorizedHandler(() => clear());
    (async () => {
      const sid = webSessionId();
      if (sid) {
        try {
          await completeGoogle(sid);
          cleanWebUrl();
        } catch (e: any) {
          cleanWebUrl();
          setTimeout(() => toast(e.message || "Google sign-in failed. Please try again.", "error"), 800);
        }
      }
      const t = await loadToken();
      if (t) await refresh();
      setReady(true);
    })();
  }, [refresh, clear, completeGoogle]);

  useEffect(() => {
    if (user && Platform.OS !== "web") registerForPush().catch(() => {});
    if (user && Platform.OS !== "web") return watchPushToken();
  }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const signIn = useCallback(async (token: string) => {
    await saveToken(token);
    await refresh();
  }, [refresh]);

  const signOut = useCallback(async () => {
    await unregisterPush();
    try {
      await api("/auth/logout", { method: "POST" });
    } catch {}
    await clear();
  }, [clear]);

  return (
    <AuthContext.Provider
      value={{ ready, user, membership, unread, isMember: !!membership && membership.status === "active", googleProfile, setGoogleProfile, completeGoogle, refresh, signIn, signOut }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
