import React, { useEffect, useState } from "react";
import { Linking, Pressable, View, useWindowDimensions } from "react-native";
import { Image } from "expo-image";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Icon, Sheet, T } from "@/src/ui";
import { LEGAL_LABEL, Legal, legalUrl } from "@/src/laundry/links";

export const rupees = (paise: number) => `₹${(paise / 100).toLocaleString("en-IN", { maximumFractionDigits: 2, minimumFractionDigits: paise % 100 ? 2 : 0 })}`;
export const kgText = (grams: number) => `${(grams / 1000).toLocaleString("en-IN", { maximumFractionDigits: 1 })} kg`;
export const istTime = (iso?: string) => (iso ? new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "");
export const istClock = (iso?: string) => (iso ? new Date(iso).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit" }) : "");

export const SERVICE: Record<string, string> = { wash_fold: "Wash + Fold", wash_iron: "Wash + Iron", iron_piece: "Iron only", iron_only: "Iron only" };
export const SPEED: Record<string, string> = { next_day: "Next-day", express: "Express (same day)", tez: "Tez (120 min)" };
/** Ironing is counted, not weighed. The server keeps every order in grams, and one piece is always this many. */
export const PIECE_GRAMS = 250;
export const isPiece = (service?: string) => service === "iron_piece";
export const speedsOf = (service?: string): string[] => (isPiece(service) ? ["next_day", "express", "tez"] : ["next_day", "express"]);
/** "20 pieces" for ironing, "5.5 kg" for everything else. */
export const qtyText = (service: string, grams: number) => { if (!isPiece(service)) return kgText(grams); const n = Math.ceil((grams || 0) / PIECE_GRAMS); return `${n} piece${n === 1 ? "" : "s"}`; };
export const STATUS_LABEL: Record<string, string> = {
  booked: "Finding your Pro", assigned: "Pro confirmed", picked_up: "Picked up", washing: "Being washed", ready: "Ready", out_for_delivery: "On the way back", delivered: "Delivered", closed: "Completed", cancelled: "Cancelled", claim_open: "Problem under review",
};
export const STATUS_TONE: Record<string, string> = { booked: "#B7791F", assigned: "#8E7CC3", picked_up: "#8E7CC3", washing: "#8E7CC3", ready: "#8E7CC3", out_for_delivery: "#C2335C", delivered: "#2F7D5B", closed: "#2F7D5B", cancelled: "#B42318", claim_open: "#B7791F" };

/** Live-ish data: loads now and again every `every` seconds (the app polls instead of holding a socket open). */
/** The minimum order weight as one phrase: "5 kg", or "3 kg to 8 kg" when the services and speeds differ. It follows what the admin sets in Settings. */
export function minWeightText(prices: any): string {
  const m = prices?.min_order_grams;
  const all: number[] = m ? Object.entries(m).filter(([sv]) => !isPiece(sv)).flatMap(([, d]: any) => Object.values(d) as number[]) : [];
  if (!all.length) return "set for each service";
  const lo = Math.min(...all) / 1000, hi = Math.max(...all) / 1000;
  return lo === hi ? `${lo} kg` : `${lo} kg to ${hi} kg depending on the service and speed`;
}

/** The same phrase, read from the live prices. */
export function useMinWeight(): string {
  const prices = usePoll<any>("/laundry/prices", [], 600);
  return minWeightText(prices.data);
}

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

/** The TezHelp logo from the brand kit. `size` is the height. word=false gives the flower alone; light is for dark backgrounds. */
const LOGO = require("../../assets/brand/tezhelp-logo-horizontal.png");
const LOGO_DARK = require("../../assets/brand/tezhelp-logo-horizontal-dark.png");
const MARK = require("../../assets/brand/tezhelp-mark.png");
const WORD = require("../../assets/brand/tezhelp-wordmark.png");
export function Logo({ size = 40, word = true, light = false }: { size?: number; word?: boolean; light?: boolean }) {
  const narrow = useWindowDimensions().width < 480 && size < 44;
  if (!word) return <Image source={MARK} accessibilityLabel="TezHelp" style={{ width: size, height: size }} contentFit="contain" />;
  const h = Math.max(size, 28);
  if (narrow && !light) return <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }} accessibilityLabel="TezHelp"><Image source={MARK} style={{ width: 36, height: 36 }} contentFit="contain" /><Image source={WORD} style={{ width: 32 * (800 / 241), height: 32 }} contentFit="contain" /></View>;
  return <Image source={light ? LOGO_DARK : LOGO} accessibilityLabel="TezHelp" style={{ width: h * (1200 / 416), height: h }} contentFit="contain" />;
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

/** One line for all the GST on an order. No rates are shown; tapping the label explains what the figure is. */
export function TaxRow({ amount, label = "Est. govt. taxes", title = "About taxes", body, bold }: { amount: string; label?: string; title?: string; body: string; bold?: boolean }) {
  const { colors } = useTheme();
  const [open, setOpen] = useState(false);
  return (
    <>
      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.md }}>
        <Pressable onPress={() => setOpen(true)} testID="taxes-info" accessibilityRole="button" accessibilityLabel={label} hitSlop={8} style={{ flex: 1, flexDirection: "row", alignItems: "center", gap: 6 }}>
          <T weight={bold ? "bold" : "regular"}>{label}</T>
          <Icon name="info" size={15} color={colors.brandPrimary} />
        </Pressable>
        <T weight={bold ? "bold" : "medium"}>{amount}</T>
      </View>
      <Sheet visible={open} onClose={() => setOpen(false)} title={title} testID="taxes-sheet">
        <T color={colors.muted} testID="taxes-text">{body}</T>
      </Sheet>
    </>
  );
}

export const TAX_EXPLAINER = "Taxes are calculated on TezHelp service charges as per applicable government regulations and may vary based on the final amount. This excludes any taxes applicable on the service provider's charges. Please refer to your invoice for a complete breakdown.";

export type Opt = { key: string; label: string; sub?: string; testID?: string; icon?: string; disabled?: boolean };

/** Choices laid out as an even grid of tiles that fill the width, instead of a ragged wrap of pills. An odd last tile stretches across the row. */
export function OptionGrid({ items, value, onSelect, cols = 2, gap = space.sm, minHeight = 60 }: { items: Opt[]; value?: string | null; onSelect: (k: string) => void; cols?: number; gap?: number; minHeight?: number }) {
  const { colors } = useTheme();
  const stretchLast = items.length % cols === 1 && items.length > 1;
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", marginHorizontal: -gap / 2 }}>
      {items.map((it, i) => {
        const on = value === it.key;
        const wide = stretchLast && i === items.length - 1;
        return (
          <View key={it.key} style={{ width: wide ? "100%" : `${100 / cols}%`, padding: gap / 2 }}>
            <Pressable testID={it.testID} accessibilityRole="button" accessibilityState={{ selected: on, disabled: !!it.disabled }} disabled={it.disabled} onPress={() => onSelect(it.key)}
              style={{ opacity: it.disabled ? 0.45 : 1, minHeight, borderRadius: radius.md, borderWidth: 1.5, borderColor: on ? colors.brandPrimary : colors.border, backgroundColor: on ? colors.brandTertiary : colors.surfaceSecondary, alignItems: "center", justifyContent: "center", paddingVertical: space.sm, paddingHorizontal: space.sm, gap: 2 }}>
              {it.icon ? <Icon name={it.icon as any} size={18} color={on ? colors.brandPrimary : colors.muted} /> : null}
              <T weight="bold" color={on ? colors.brandPrimary : colors.onSurface} style={{ textAlign: "center" }}>{it.label}</T>
              {it.sub ? <T v="caption" color={colors.muted} style={{ textAlign: "center" }}>{it.sub}</T> : null}
              {on ? <View style={{ position: "absolute", top: 6, right: 6, width: 16, height: 16, borderRadius: 8, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" }}><Icon name="check" size={11} color="#fff" /></View> : null}
            </Pressable>
          </View>
        );
      })}
    </View>
  );
}

/** "I agree to the Terms of Service, Privacy Policy and Refund Policy" with a real checkbox. Each policy opens in a new tab or the browser. */
export function AgreeBox({ value, onChange, testID = "agree-terms" }: { value: boolean; onChange: (v: boolean) => void; testID?: string }) {
  const { colors } = useTheme();
  const link = (p: Legal) => <T weight="bold" color={colors.brandPrimary} testID={`legal-${p}`} onPress={() => Linking.openURL(legalUrl(p))}>{LEGAL_LABEL[p]}</T>;
  return (
    <Pressable testID={testID} accessibilityRole="checkbox" accessibilityState={{ checked: value }} onPress={() => onChange(!value)} style={{ flexDirection: "row", gap: space.md, alignItems: "flex-start", minHeight: 48, paddingVertical: space.xs }}>
      <View style={{ width: 26, height: 26, borderRadius: 7, borderWidth: 2, borderColor: value ? colors.brandPrimary : colors.borderStrong, backgroundColor: value ? colors.brandPrimary : colors.surfaceSecondary, alignItems: "center", justifyContent: "center", marginTop: 1 }}>
        {value ? <Icon name="check" size={18} color="#fff" /> : null}
      </View>
      <T style={{ flex: 1 }} color={colors.onSurface}>I agree to the {link("terms")}, {link("privacy")} and {link("refund")}.</T>
    </Pressable>
  );
}
