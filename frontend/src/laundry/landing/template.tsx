/**
 * TezHelp page template. Every public page (landing, /pros, and any new one) is built from these pieces so the
 * colours, spacing and type stay the same everywhere:
 *
 *   <NavBar/>                         top bar with logo, links and one button
 *   <Band tone="aqua"> ... </Band>    a full-width section; tone sets the background
 *   <Head label title sub/>           pill label, big heading, one line of support text
 *   <FeatureCard icon title body/>    icon badge, title, text
 *   <Chip icon label/>                small pill for facts ("Free pickup")
 *   <CtaBand title button/>           closing call to action
 *   <SiteFooter/>                     logo, line of text, policy links
 *
 * Tones come from the palette in src/theme.ts: base, white, blush (raspberry), aqua, sun, lilac, plum (dark), brand (raspberry gradient).
 * Rule of thumb: one tone per section, alternate light tones down the page, use plum or brand at most twice.
 */
import React from "react";
import { Linking, Platform, Pressable, View, ViewStyle } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useT } from "@/src/i18n";
import { Logo } from "@/src/laundry/kit";
import { LEGAL_LABEL, legalUrl } from "@/src/laundry/links";
import { elevation, palette, radius, space, type, useTheme } from "@/src/theme";
import { useWide } from "@/src/useWide";
import { Button, Icon, T } from "@/src/ui";

export type Tone = "base" | "white" | "blush" | "aqua" | "sun" | "lilac" | "plum" | "brand";
export type Accent = "brand" | "aqua" | "sun" | "lilac";

export const MAX_W = 1160;

/** Hairline colour: the ink at low strength, for the few places that still use a rule. */
export const useRule = () => { const { colors } = useTheme(); return colors.onSurface + "1F"; };

/** A CSS gradient on the web; a flat colour elsewhere (the public pages are web-first). */
export const gradient = (angle: number, ...stops: string[]): ViewStyle =>
  (Platform.OS === "web" ? { backgroundImage: `linear-gradient(${angle}deg, ${stops.join(", ")})` } : {}) as ViewStyle;

/** Colours for each accent: a tinted background, a stronger tint, the main colour and readable ink. */
export function useAccent(a: Accent) {
  const { colors: c } = useTheme();
  return {
    brand: { soft: c.blushSoft, mid: c.blushMid, main: c.brandPrimary, ink: c.brandInk },
    aqua: { soft: c.aquaSoft, mid: c.aquaMid, main: c.aqua, ink: c.aquaInk },
    sun: { soft: c.sunSoft, mid: c.sunMid, main: c.sun, ink: c.sunInk },
    lilac: { soft: c.lilacSoft, mid: c.lilacMid, main: c.lilac, ink: c.lilacInk },
  }[a];
}

export const isDark = (tone?: Tone) => tone === "plum" || tone === "brand";

/** A full-width section. Content is centred and at most 1160 px wide. */
export function Band({ children, tone = "base", first, gap = space.xxl, pad = 1.75, style, decor }: { decor?: React.ReactNode; children: React.ReactNode; tone?: Tone; first?: boolean; gap?: number; pad?: number; style?: ViewStyle }) {
  const { colors: c } = useTheme();
  const bg: ViewStyle =
    tone === "plum" ? { backgroundColor: c.plum, ...gradient(135, palette.plum[800], palette.plum[700]) }
    : tone === "brand" ? { backgroundColor: c.brandPrimary, ...gradient(135, palette.raspberry[500], palette.raspberry[700]) }
    : { backgroundColor: { base: c.surface, white: c.card, blush: c.blushSoft, aqua: c.aquaSoft, sun: c.sunSoft, lilac: c.lilacSoft }[tone] };
  return (
    <View style={[bg, { paddingVertical: space.xxl * pad, paddingHorizontal: space.xl, overflow: "hidden" }, first ? { paddingTop: space.xxl * 1.25 } : null, style]}>
      {decor}
      <View style={{ maxWidth: MAX_W, width: "100%", alignSelf: "center", gap }}>{children}</View>
    </View>
  );
}

/** Small tinted pill used as a section label. */
export function Eyebrow({ label, accent = "brand", dark }: { label: string; accent?: Accent; dark?: boolean }) {
  const a = useAccent(accent);
  return (
    <View style={{ alignSelf: "flex-start", backgroundColor: dark ? "#FFFFFF24" : a.mid, paddingHorizontal: 12, paddingVertical: 6, borderRadius: 999 }}>
      <T v="caption" weight="bold" color={dark ? "#FFFFFF" : a.ink} style={{ letterSpacing: 1.1, textTransform: "uppercase" }}>{label}</T>
    </View>
  );
}

/** Section heading: label pill, big title, support line. `n` is accepted and ignored so older callers keep working. */
export function Head({ label, title, sub, dark, accent = "brand", center }: { n?: string; label: string; title: string; sub?: string; dark?: boolean; accent?: Accent; center?: boolean }) {
  const { colors } = useTheme();
  const { t } = useT();
  const wide = useWide(900);
  const i = wide ? 1 : 0;
  return (
    <View style={{ gap: space.md, maxWidth: 760, alignSelf: center ? "center" : "flex-start", alignItems: center ? "center" : "flex-start" }}>
      <Eyebrow label={t(label)} accent={accent} dark={dark} />
      <T weight="extrabold" color={dark ? "#fff" : colors.onSurface} style={{ fontSize: type.h1.size[i], lineHeight: type.h1.line[i], letterSpacing: type.h1.track[i], textAlign: center ? "center" : "left" }}>{t(title)}</T>
      {sub ? <T color={dark ? "#FFFFFFD9" : colors.muted} style={{ fontSize: type.lead.size[i], lineHeight: type.lead.line[i], textAlign: center ? "center" : "left" }}>{t(sub)}</T> : null}
    </View>
  );
}

/** Rounded square with an icon, tinted by accent. */
export function IconBadge({ icon, accent = "brand", size = 52, solid }: { icon: string; accent?: Accent; size?: number; solid?: boolean }) {
  const a = useAccent(accent);
  return (
    <View style={{ width: size, height: size, borderRadius: size * 0.32, backgroundColor: solid ? a.main : a.mid, alignItems: "center", justifyContent: "center" }}>
      <Icon name={icon as any} size={size * 0.46} color={solid ? "#fff" : a.ink} />
    </View>
  );
}

/** White card with a soft shadow. */
export function Panel({ children, style, tone = "white", testID }: { children: React.ReactNode; style?: ViewStyle; tone?: "white" | "tint" | "dark"; testID?: string }) {
  const { colors: c } = useTheme();
  const bg = tone === "dark" ? "#FFFFFF14" : tone === "tint" ? c.surfaceTertiary : c.card;
  return <View testID={testID} style={[{ backgroundColor: bg, borderRadius: radius.xl, padding: space.xl, borderWidth: 1, borderColor: tone === "dark" ? "#FFFFFF26" : c.border }, tone === "dark" ? null : elevation.md, style]}>{children}</View>;
}

/** Icon, title and text in a card. */
export function FeatureCard({ icon, accent = "brand", title, body, step, style, dark }: { icon: string; accent?: Accent; title: string; body: string; step?: string; style?: ViewStyle; dark?: boolean }) {
  const { colors } = useTheme();
  const { t } = useT();
  return (
    <Panel tone={dark ? "dark" : "white"} style={{ gap: space.md, ...style }}>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <IconBadge icon={icon} accent={accent} />
        {step ? <T weight="extrabold" color={dark ? "#FFFFFF66" : colors.border} style={{ fontSize: 34, lineHeight: 38 }}>{step}</T> : null}
      </View>
      <T v="h2" color={dark ? "#fff" : undefined}>{t(title)}</T>
      <T color={dark ? "#FFFFFFCC" : colors.muted}>{t(body)}</T>
    </Panel>
  );
}

/** Small pill for a short fact. */
export function Chip({ icon, label, accent = "aqua" }: { icon: string; label: string; accent?: Accent }) {
  const a = useAccent(accent);
  const { colors } = useTheme();
  return (
    <View style={[{ flexDirection: "row", alignItems: "center", gap: 8, backgroundColor: colors.card, paddingHorizontal: 14, paddingVertical: 9, borderRadius: 999, borderWidth: 1, borderColor: a.mid }, elevation.sm]}>
      <Icon name={icon as any} size={16} color={a.main} />
      <T v="small" weight="semibold">{label}</T>
    </View>
  );
}

/** A row in a list of facts: icon, bold title, text. */
export function FactRow({ icon, accent = "brand", title, body, dark }: { icon: string; accent?: Accent; title: string; body: string; dark?: boolean }) {
  const { colors } = useTheme();
  const { t } = useT();
  return (
    <View style={{ flexDirection: "row", gap: space.lg, alignItems: "flex-start" }}>
      <IconBadge icon={icon} accent={accent} size={44} solid={dark} />
      <View style={{ flex: 1, gap: 2 }}>
        <T v="h3" color={dark ? "#fff" : undefined}>{t(title)}</T>
        <T color={dark ? "#FFFFFFCC" : colors.muted}>{t(body)}</T>
      </View>
    </View>
  );
}

/** Question that opens to show its answer. */
export function Accordion({ q, a, open, onToggle, testID }: { q: string; a: string; open: boolean; onToggle: () => void; testID?: string }) {
  const { colors } = useTheme();
  const { t } = useT();
  return (
    <View testID={testID} style={[{ backgroundColor: colors.card, borderRadius: radius.lg, borderWidth: 1, borderColor: open ? colors.brandPrimary + "55" : colors.border, overflow: "hidden" }, open ? elevation.sm : null]}>
      <Pressable accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={onToggle} style={{ minHeight: 60, paddingVertical: space.md, paddingHorizontal: space.lg, flexDirection: "row", alignItems: "center", gap: space.md }}>
        <T weight="bold" style={{ flex: 1 }}>{t(q)}</T>
        <View style={{ width: 28, height: 28, borderRadius: 14, backgroundColor: open ? colors.brandPrimary : colors.blushMid, alignItems: "center", justifyContent: "center" }}>
          <Icon name={open ? "minus" : "plus"} size={16} color={open ? "#fff" : colors.brandPrimary} />
        </View>
      </Pressable>
      {open ? <View style={{ paddingHorizontal: space.lg, paddingBottom: space.lg }}><T color={colors.muted}>{t(a)}</T></View> : null}
    </View>
  );
}

/** Top bar. `links` show on wide screens only. */
export function NavBar({ links, action }: { links?: { label: string; testID?: string; onPress: () => void }[]; action: { label: string; testID?: string; onPress: () => void; solid?: boolean } }) {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const wide = useWide(900);
  return (
    <View style={{ backgroundColor: colors.card + "F2", borderBottomWidth: 1, borderBottomColor: colors.border, ...(Platform.OS === "web" ? ({ position: "sticky", top: 0, zIndex: 20, backdropFilter: "blur(10px)" } as any) : null) }}>
      <View style={{ paddingTop: insets.top + space.md, paddingHorizontal: space.xl, paddingBottom: space.md, flexDirection: "row", alignItems: "center", justifyContent: "space-between", maxWidth: MAX_W + 2 * space.xl, width: "100%", alignSelf: "center" }}>
        <Pressable onPress={() => router.push("/welcome")} accessibilityRole="link"><Logo size={40} /></Pressable>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.xl }}>
          {wide ? links?.map((l) => <T key={l.label} testID={l.testID} weight="semibold" onPress={l.onPress}>{t(l.label)}</T>) : null}
          <Button testID={action.testID} small variant={action.solid ? "primary" : "outline"} title={t(action.label)} onPress={action.onPress} />
        </View>
      </View>
    </View>
  );
}

/** Closing call to action on the brand gradient. */
export function CtaBand({ title, sub, button, buttonTestID, onPress, tone = "brand" }: { title: string; sub?: string; button: string; buttonTestID?: string; onPress: () => void; tone?: "brand" | "plum" }) {
  const { t } = useT();
  const wide = useWide(900);
  const i = wide ? 1 : 0;
  return (
    <Band tone={tone}>
      <View style={{ flexDirection: wide ? "row" : "column", alignItems: wide ? "center" : "flex-start", justifyContent: "space-between", gap: space.xl }}>
        <View style={{ gap: space.sm, maxWidth: 680 }}>
          <T weight="extrabold" color="#fff" style={{ fontSize: type.h1.size[i], lineHeight: type.h1.line[i], letterSpacing: type.h1.track[i] }}>{t(title)}</T>
          {sub ? <T color="#FFFFFFD9" style={{ fontSize: 18, lineHeight: 28 }}>{t(sub)}</T> : null}
        </View>
        <Button testID={buttonTestID} variant="light" title={t(button)} onPress={onPress} style={{ minWidth: 220 }} />
      </View>
    </Band>
  );
}

export function SiteFooter() {
  const { colors } = useTheme();
  const { t } = useT();
  const wide = useWide(900);
  return (
    <View style={{ backgroundColor: colors.plumDeep }}>
      <View style={{ maxWidth: MAX_W + 2 * space.xl, width: "100%", alignSelf: "center", padding: space.xl, paddingVertical: space.xxl, flexDirection: wide ? "row" : "column", justifyContent: "space-between", alignItems: wide ? "center" : "flex-start", gap: space.lg }}>
        <View style={{ gap: space.sm }}>
          <View style={{ backgroundColor: "#fff", alignSelf: "flex-start", borderRadius: radius.md, paddingHorizontal: 10, paddingVertical: 6 }}><Logo size={30} /></View>
          <T v="caption" color="#FFFFFFA6">{t("TezHelp · Laundry pickup and delivery · Gurugram")}</T>
        </View>
        <View style={{ flexDirection: "row", gap: space.xl, flexWrap: "wrap" }}>
          {(["privacy", "terms", "refund"] as const).map((k) => <T key={k} v="caption" weight="bold" color="#fff" testID={`footer-${k}`} onPress={() => Linking.openURL(legalUrl(k))}>{t(LEGAL_LABEL[k])}</T>)}
        </View>
      </View>
    </View>
  );
}
