import React from "react";
import { View } from "react-native";
import { useRouter } from "expo-router";

import { fmtDate } from "@/src/api";
import { useFeatures } from "@/src/features";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Icon, T } from "@/src/ui";

export type Stage = { step: number; of: number; label: string; tone: string; note?: string; steps: string[] };
export type Activity = {
  id: string; source: "tezhelp" | "marketplace"; title: string; code?: string; date?: string; slot?: string; start_at?: string | null;
  status: string; stage: Stage; partner_name?: string; vendor_name?: string; member?: boolean; href: string;
};
export type Approval = { kind: string; title: string; text: string; cta: string; href: string; ref: string };

/** Who is doing the job. Plain words so a customer can tell our own partners from independent marketplace providers at a glance. */
export function SourceTag({ source, small }: { source: "tezhelp" | "marketplace"; small?: boolean }) {
  const { colors } = useTheme();
  const tz = source === "tezhelp";
  const fg = tz ? colors.brandPrimary : colors.info;
  return (
    <View testID={`tag-${source}`} style={{ flexDirection: "row", alignItems: "center", gap: 4, alignSelf: "flex-start", paddingHorizontal: 8, paddingVertical: small ? 2 : 3, borderRadius: radius.pill,
      backgroundColor: tz ? colors.brandTertiary : "#E4EEF2", borderWidth: 1, borderColor: tz ? "transparent" : "#C5D8E0" }}>
      <Icon name={(tz ? "badge-check" : "store") as any} size={small ? 11 : 12} color={fg} />
      <T v="caption" weight="bold" color={fg} style={{ fontSize: small ? 10 : 11 }}>{tz ? "TezHelp service" : "Marketplace provider"}</T>
    </View>
  );
}

const TONE: Record<string, string> = { success: "success", warning: "warning", error: "error", info: "info", muted: "muted" };

/** The six live steps as a strip, filled up to where the job is. */
export function StageStrip({ stage }: { stage: Stage }) {
  const { colors } = useTheme();
  const tone = (colors as any)[TONE[stage.tone] || "muted"] || colors.muted;
  const dead = stage.label === "Cancelled" || stage.label === "Missed";
  return (
    <View style={{ gap: 4 }}>
      <View style={{ flexDirection: "row", gap: 3 }}>
        {stage.steps.map((s, i) => <View key={s} style={{ flex: 1, height: 4, borderRadius: 2, backgroundColor: !dead && i <= stage.step ? tone : colors.border }} />)}
      </View>
      <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
        {stage.steps.map((s, i) => <T key={s} v="caption" color={!dead && i === stage.step ? tone : colors.muted} weight={i === stage.step ? "bold" : "regular"} style={{ fontSize: 8.5, flex: 1, textAlign: i === 0 ? "left" : i === stage.steps.length - 1 ? "right" : "center" }} numberOfLines={1}>{s}</T>)}
      </View>
    </View>
  );
}

export function ActivityCard({ a }: { a: Activity }) {
  const fx = useFeatures();
  const { colors } = useTheme();
  const router = useRouter();
  const tone = (colors as any)[TONE[a.stage.tone] || "muted"] || colors.muted;
  const who = a.partner_name || a.vendor_name;
  return (
    <Card testID={`activity-${a.source}-${a.id}`} onPress={() => router.push(a.href as any)} style={{ gap: space.sm }}>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space.sm }}>
        {fx.vendor_marketplace ? <SourceTag source={a.source} /> : <View />}
        <View style={{ flexDirection: "row", alignItems: "center", gap: 5, paddingHorizontal: 9, paddingVertical: 3, borderRadius: radius.pill, backgroundColor: colors.surfaceTertiary, flexShrink: 1 }}>
          <View style={{ width: 7, height: 7, borderRadius: 4, backgroundColor: tone }} />
          <T v="caption" weight="bold" color={tone} numberOfLines={1}>{a.stage.label}</T>
        </View>
      </View>
      <View style={{ flexDirection: "row", gap: space.md, alignItems: "center" }}>
        {a.date ? (
          <View style={{ width: 50, height: 54, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
            <T v="caption" color={colors.brandPrimary}>{fmtDate(a.date, { month: "short" })}</T>
            <T v="h2" color={colors.brandPrimary}>{fmtDate(a.date, { day: "numeric" })}</T>
          </View>
        ) : (
          <View style={{ width: 50, height: 54, borderRadius: radius.md, backgroundColor: colors.warningSoft, alignItems: "center", justifyContent: "center" }}><Icon name="calendar-clock" size={22} color={colors.warning} /></View>
        )}
        <View style={{ flex: 1, gap: 2 }}>
          <T v="h3" numberOfLines={1}>{a.title}</T>
          <T v="small" color={colors.muted} numberOfLines={1}>{a.date ? `${fmtDate(a.date)} · ${a.slot || ""}` : "Time not chosen yet"}{a.code ? ` · ${a.code}` : ""}</T>
          {who ? <T v="small" color={colors.muted} numberOfLines={1}>With {who}{a.source === "marketplace" && a.partner_name && a.vendor_name && a.partner_name !== a.vendor_name ? ` (${a.vendor_name})` : ""}</T> : null}
        </View>
        <Icon name="chevron-right" size={20} color={colors.muted} />
      </View>
      <StageStrip stage={a.stage} />
      {a.stage.note ? <T v="small" color={colors.muted}>{a.stage.note}</T> : null}
    </Card>
  );
}

const KIND_ICON: Record<string, string> = { payment: "credit-card", proposal: "sparkles", extra: "plus-circle", confirm: "circle-check", schedule: "calendar-clock", quote: "receipt-text" };

export function ApprovalCard({ a }: { a: Approval }) {
  const { colors } = useTheme();
  const router = useRouter();
  return (
    <Card testID={`approval-${a.kind}-${a.ref}`} onPress={() => router.push(a.href as any)} style={{ flexDirection: "row", alignItems: "center", gap: space.md, backgroundColor: colors.warningSoft, borderWidth: 1, borderColor: "#EBD9A8" }}>
      <View style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: "#FFFFFF", alignItems: "center", justifyContent: "center" }}>
        <Icon name={(KIND_ICON[a.kind] || "bell") as any} size={19} color={colors.warning} />
      </View>
      <View style={{ flex: 1, gap: 1 }}>
        <T v="h3" numberOfLines={2}>{a.title}</T>
        <T v="small" color={colors.muted} numberOfLines={2}>{a.text}</T>
      </View>
      <Button small title={a.cta} onPress={() => router.push(a.href as any)} />
    </Card>
  );
}
