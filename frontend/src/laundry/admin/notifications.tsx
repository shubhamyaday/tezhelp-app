/** Live notifications for the admin dashboard. The feed is asked for every 3 seconds, so new bookings, Pro applications, payout requests and alerts appear on their own.
 *  `useAdminFeed` runs for the whole dashboard (badge on the tab, pop-up, optional sound, page title); `NotificationsSection` is the tab itself. */
import React, { useCallback, useEffect, useRef, useState } from "react";
import { Platform, Pressable, View } from "react-native";

import { api } from "@/src/api";
import { Pill, istTime, rupees } from "@/src/laundry/kit";
import { radius, space, useTheme } from "@/src/theme";
import { useWide } from "@/src/useWide";
import { Button, Card, Empty, T } from "@/src/ui";

export const POLL_MS = 3000;

export type FeedItem = { id: string; kind: string; level: "urgent" | "attention" | "info"; title: string; text: string; at: string; section: string; order_id: string };
export type Feed = { now: string; items: FeedItem[]; counts: { unassigned: number; pros_pending: number; payout_requests: number; payout_amount: number; open_alerts: number; open_claims: number } };

const KEY_SEEN = "tezhelp_admin_seen_at";
const KEY_SOUND = "tezhelp_admin_sound";
const store = {
  get: (k: string) => { try { return Platform.OS === "web" ? window.localStorage.getItem(k) : null; } catch { return null; } },
  set: (k: string, v: string) => { try { if (Platform.OS === "web") window.localStorage.setItem(k, v); } catch {} },
};

/** Two short beeps. Browsers only allow sound after the admin has clicked somewhere on the page, which signing in already does. */
function beep() {
  if (Platform.OS !== "web") return;
  try {
    const AC = (window as any).AudioContext || (window as any).webkitAudioContext;
    const ctx = new AC();
    [0, 0.22].forEach((t) => {
      const o = ctx.createOscillator(); const g = ctx.createGain();
      o.type = "sine"; o.frequency.value = 880; g.gain.value = 0.15;
      o.connect(g); g.connect(ctx.destination); o.start(ctx.currentTime + t); o.stop(ctx.currentTime + t + 0.15);
    });
    setTimeout(() => ctx.close?.(), 800);
  } catch {}
}

export function useAdminFeed(enabled: boolean) {
  const [feed, setFeed] = useState<Feed | null>(null);
  const [offline, setOffline] = useState(false);
  const [seenAt, setSeenAt] = useState<string>(store.get(KEY_SEEN) || "");
  const [sound, setSoundState] = useState<boolean>(store.get(KEY_SOUND) !== "off");
  const [fresh, setFresh] = useState<FeedItem | null>(null);
  const known = useRef<Set<string> | null>(null);       // ids already shown; null until the first answer
  const soundRef = useRef(sound);
  const seenRef = useRef(seenAt);
  soundRef.current = sound; seenRef.current = seenAt;

  useEffect(() => {
    if (!enabled) return;
    let stop = false;
    let timer: any;
    let hide: any;
    const loop = async () => {
      try {
        const f: Feed = await api("/laundry/admin/notifications");
        if (stop) return;
        if (!seenRef.current) { setSeenAt(f.now); seenRef.current = f.now; store.set(KEY_SEEN, f.now); }      // first visit: nothing from before now counts as new
        if (known.current) {
          const added = f.items.filter((i) => !known.current!.has(i.id) && i.at > seenRef.current);
          if (added.length) {
            setFresh(added[0]);
            if (soundRef.current) beep();
            clearTimeout(hide); hide = setTimeout(() => setFresh(null), 8000);
          }
        }
        known.current = new Set(f.items.map((i) => i.id));
        setFeed(f); setOffline(false);
      } catch { if (!stop) setOffline(true); }
      if (!stop) timer = setTimeout(loop, POLL_MS);
    };
    loop();
    return () => { stop = true; clearTimeout(timer); clearTimeout(hide); };
  }, [enabled]);

  const unread = feed ? feed.items.filter((i) => i.at > seenAt).length : 0;
  useEffect(() => {
    if (Platform.OS === "web" && typeof document !== "undefined") document.title = unread ? `(${unread}) New · TezHelp Admin` : "TezHelp Admin";
  }, [unread]);

  const markRead = useCallback(() => { const n = feed?.now || new Date().toISOString(); setSeenAt(n); seenRef.current = n; store.set(KEY_SEEN, n); setFresh(null); }, [feed]);
  const setSound = useCallback((on: boolean) => { setSoundState(on); store.set(KEY_SOUND, on ? "on" : "off"); if (on) beep(); }, []);
  return { feed, offline, seenAt, unread, sound, setSound, markRead, fresh, dismiss: () => setFresh(null) };
}

const LEVEL = { urgent: { color: "#B42318", label: "Urgent" }, attention: { color: "#B7791F", label: "Needs action" }, info: { color: "#16847A", label: "New" } } as const;

/** A card that jumps to the screen where the work is done. */
function Tile({ label, value, tone, onPress, testID }: { label: string; value: string | number; tone?: string; onPress: () => void; testID: string }) {
  const { colors } = useTheme();
  return (
    <Card testID={testID} onPress={onPress} style={{ flexGrow: 1, flexBasis: 150, gap: 2 }}>
      <T v="caption" color={colors.muted}>{label}</T>
      <T style={{ fontSize: 26, lineHeight: 32 }} weight="extrabold" color={Number(value) || typeof value === "string" && value !== "0" && value !== "Rs 0" ? tone : colors.onSurface}>{value}</T>
    </Card>
  );
}

export function NotificationsSection({ hook, go }: { hook: ReturnType<typeof useAdminFeed>; go: (section: string, orderId?: string) => void }) {
  const { colors } = useTheme();
  const { feed, offline, seenAt, unread, sound, setSound, markRead } = hook;
  const c = feed?.counts;
  return (
    <View style={{ gap: space.lg }} testID="notifications">
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space.md }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 8, flexGrow: 1 }}>
          <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: offline ? "#B42318" : "#16A34A" }} />
          <T v="small" color={offline ? "#B42318" : colors.muted} testID="feed-status">{offline ? "Connection lost. Trying again every 3 seconds…" : "Live: updates by itself every 3 seconds"}</T>
        </View>
        <Button small variant="secondary" testID="feed-sound" title={sound ? "Sound: on" : "Sound: off"} onPress={() => setSound(!sound)} />
        <Button small testID="feed-mark-read" title={unread ? `Mark ${unread} as read` : "All read"} disabled={!unread} onPress={markRead} />
      </View>

      {c ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
          <Tile testID="tile-unassigned" label="Orders waiting for a Pro" value={c.unassigned} tone="#B42318" onPress={() => go("ops")} />
          <Tile testID="tile-pros" label="Pros to approve" value={c.pros_pending} tone="#B7791F" onPress={() => go("pros")} />
          <Tile testID="tile-payouts" label={`Payout requests${c.payout_requests ? ` (${rupees(c.payout_amount)})` : ""}`} value={c.payout_requests} tone="#B7791F" onPress={() => go("money")} />
          <Tile testID="tile-alerts" label="Open alerts" value={c.open_alerts} tone="#B42318" onPress={() => go("ops")} />
          <Tile testID="tile-claims" label="Open claims" value={c.open_claims} tone="#B7791F" onPress={() => go("claims")} />
        </View>
      ) : null}

      <T v="h2">Recent updates</T>
      {feed && !feed.items.length ? <Empty title="Nothing yet" text="New bookings, Pro applications, payout requests and alerts will appear here by themselves." /> : null}
      {feed?.items.map((i) => {
        const isNew = i.at > seenAt;
        const lv = LEVEL[i.level] || LEVEL.info;
        return (
          <Card key={i.id} testID={`feed-${i.kind}`} style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: space.md, borderColor: isNew ? lv.color : colors.border, borderWidth: isNew ? 1.5 : 1, backgroundColor: isNew ? lv.color + "0F" : undefined }}>
            <View style={{ gap: 6, alignItems: "flex-start" }}>
              <Pill text={lv.label} color={lv.color} />
              {isNew ? <T v="caption" weight="extrabold" color={lv.color}>NEW</T> : null}
            </View>
            <View style={{ flexGrow: 1, flexShrink: 1, flexBasis: 230, gap: 2 }}>
              <T weight="bold">{i.title}</T>
              <T v="small" color={colors.muted}>{i.text}</T>
            </View>
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.md, marginLeft: "auto" }}>
              <T v="caption" color={colors.muted}>{istTime(i.at)}</T>
              <Button small variant="secondary" title="Open" onPress={() => go(i.section, i.order_id)} />
            </View>
          </Card>
        );
      })}
    </View>
  );
}

/** The pop-up at the top of the screen when something new arrives, on any tab. */
export function FreshBanner({ hook, go }: { hook: ReturnType<typeof useAdminFeed>; go: (section: string, orderId?: string) => void }) {
  const { fresh, dismiss, markRead } = hook;
  const wide = useWide(700);
  if (!fresh) return null;
  const lv = LEVEL[fresh.level] || LEVEL.info;
  return (
    <View pointerEvents="box-none" style={{ position: "absolute", top: 12, left: 0, right: wide ? 24 : 0, alignItems: wide ? "flex-end" : "center", zIndex: 100 }}>
      <Pressable testID="fresh-banner" onPress={() => { go(fresh.section, fresh.order_id); markRead(); }}
        style={{ maxWidth: 520, width: "92%", backgroundColor: "#fff", borderRadius: radius.lg, borderLeftWidth: 6, borderLeftColor: lv.color, padding: space.md, gap: 2, shadowColor: "#000", shadowOpacity: 0.22, shadowRadius: 16, shadowOffset: { width: 0, height: 6 }, elevation: 8 }}>
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <T weight="extrabold" color={lv.color}>{fresh.title}</T>
          <T v="caption" color="#6B5B6E" onPress={dismiss}>Close</T>
        </View>
        <T v="small" color="#3A2A3D">{fresh.text}</T>
        <T v="caption" color="#6B5B6E">Tap to open</T>
      </Pressable>
    </View>
  );
}
