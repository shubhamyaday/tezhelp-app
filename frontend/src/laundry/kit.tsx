import React, { useEffect, useState } from "react";
import { Pressable, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Icon, T } from "@/src/ui";

export const rupees = (paise: number) => `₹${(paise / 100).toLocaleString("en-IN", { maximumFractionDigits: 2, minimumFractionDigits: paise % 100 ? 2 : 0 })}`;
export const kgText = (grams: number) => `${(grams / 1000).toLocaleString("en-IN", { maximumFractionDigits: 1 })} kg`;
export const istTime = (iso?: string) => (iso ? new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "");
export const istClock = (iso?: string) => (iso ? new Date(iso).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit" }) : "");

export const SERVICE: Record<string, string> = { wash_fold: "Wash + Fold", wash_iron: "Wash + Iron" };
export const SPEED: Record<string, string> = { next_day: "Next-day", express: "Express (same day)" };
export const STATUS_LABEL: Record<string, string> = {
  booked: "Finding your Pro", assigned: "Pro confirmed", picked_up: "Picked up", washing: "Being washed", ready: "Ready", out_for_delivery: "On the way back", delivered: "Delivered", closed: "Completed", cancelled: "Cancelled", claim_open: "Problem under review",
};
export const STATUS_TONE: Record<string, string> = { booked: "#B7791F", assigned: "#8E7CC3", picked_up: "#8E7CC3", washing: "#8E7CC3", ready: "#8E7CC3", out_for_delivery: "#C2335C", delivered: "#2F7D5B", closed: "#2F7D5B", cancelled: "#B42318", claim_open: "#B7791F" };

/** Live-ish data: loads now and again every `every` seconds (the app polls instead of holding a socket open). */
export function usePoll<T>(path: string, deps: any[] = [], every = 8): { data: T | null; error: string; reload: () => Promise<void>; loading: boolean } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const load = async () => {
    try { setData(await api(path)); setError(""); } catch (e: any) { setError(e.message); } finally { setLoading(false); }
  };
  useEffect(() => {
    let off = false;
    load();
    const id = setInterval(() => { if (!off) load(); }, every * 1000);
    return () => { off = true; clearInterval(id); };
  }, [path, ...deps]); // eslint-disable-line react-hooks/exhaustive-deps
  return { data, error, reload: load, loading };
}

/** Five rose petals around a marigold centre, and "Tezhelp" with "help" in rose. */
export function Logo({ size = 40, word = true, light = false }: { size?: number; word?: boolean; light?: boolean }) {
  const { colors } = useTheme();
  const p = size * 0.42;
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: size * 0.25 }}>
      <View style={{ width: size, height: size, alignItems: "center", justifyContent: "center" }}>
        {[0, 72, 144, 216, 288].map((a) => (
          <View key={a} style={{ position: "absolute", width: p, height: p * 1.25, borderRadius: p / 2, backgroundColor: "#C2335C", opacity: 0.92, transform: [{ rotate: `${a}deg` }, { translateY: -size * 0.24 }] }} />
        ))}
        <View style={{ width: size * 0.28, height: size * 0.28, borderRadius: size, backgroundColor: "#F4A62A" }} />
      </View>
      {word ? <T style={{ fontSize: size * 0.62, lineHeight: size * 0.8 }} weight="extrabold" color={light ? "#FFFFFF" : colors.onSurface}>Tez<T style={{ fontSize: size * 0.62, lineHeight: size * 0.8 }} weight="extrabold" color={light ? "#FFD9E3" : colors.brandPrimary}>help</T></T> : null}
    </View>
  );
}

export function BottomTabs({ tabs, value, onChange, big }: { tabs: [string, string, string][]; value: string; onChange: (k: string) => void; big?: boolean }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <View style={{ flexDirection: "row", backgroundColor: colors.surfaceSecondary, borderTopWidth: 1, borderTopColor: colors.border, paddingBottom: insets.bottom }}>
      {tabs.map(([k, label, icon]) => {
        const on = k === value;
        return (
          <Pressable key={k} testID={`tab-${k}`} onPress={() => onChange(k)} style={{ flex: 1, minHeight: big ? 64 : 58, alignItems: "center", justifyContent: "center", gap: 2 }}>
            <Icon name={icon as any} size={big ? 26 : 22} color={on ? colors.brandPrimary : colors.muted} />
            <T style={{ fontSize: big ? 15 : 13 }} weight={on ? "bold" : "medium"} color={on ? colors.brandPrimary : colors.muted}>{label}</T>
          </Pressable>
        );
      })}
    </View>
  );
}

export function Pill({ text, color }: { text: string; color: string }) {
  return (
    <View style={{ alignSelf: "flex-start", paddingHorizontal: 10, paddingVertical: 4, borderRadius: radius.sm, backgroundColor: color + "22" }}>
      <T v="caption" weight="bold" color={color}>{text}</T>
    </View>
  );
}

export function StatusPill({ status }: { status: string }) {
  return <Pill text={STATUS_LABEL[status] || status} color={STATUS_TONE[status] || "#7A6A7D"} />;
}

export function Stepper({ value, onChange, min, max, step, unit = "kg", big }: { value: number; onChange: (v: number) => void; min: number; max: number; step: number; unit?: string; big?: boolean }) {
  const { colors } = useTheme();
  const btn = (label: string, d: number, off: boolean, id: string) => (
    <Pressable testID={id} disabled={off} onPress={() => onChange(Math.min(max, Math.max(min, +(value + d).toFixed(1))))} style={{ width: big ? 64 : 56, height: big ? 64 : 56, borderRadius: radius.md, alignItems: "center", justifyContent: "center", backgroundColor: colors.brandTertiary, opacity: off ? 0.4 : 1 }}>
      <T style={{ fontSize: 28, lineHeight: 32 }} weight="bold" color={colors.brandPrimary}>{label}</T>
    </Pressable>
  );
  return (
    <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
      {btn("−", -step, value <= min, "stepper-minus")}
      <View style={{ alignItems: "center" }}>
        <T style={{ fontSize: 34, lineHeight: 40 }} weight="extrabold" testID="stepper-value">{value}</T>
        <T color={colors.muted}>{unit}</T>
      </View>
      {btn("+", step, value >= max, "stepper-plus")}
    </View>
  );
}

export function Row2({ k, v, bold, color }: { k: string; v: string; bold?: boolean; color?: string }) {
  return (
    <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.md }}>
      <T weight={bold ? "bold" : "regular"} style={{ flex: 1 }}>{k}</T>
      <T weight={bold ? "bold" : "medium"} color={color}>{v}</T>
    </View>
  );
}
