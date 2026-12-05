import React, { useCallback, useState } from "react";
import { View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";

import { api, fmtDate } from "@/src/api";
import { GOLD } from "@/src/components/TezAiBanner";
import { radius, space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Icon, T } from "@/src/ui";

export type Included = {
  plan_name: string; status: string; start_date: string; end_date: string; cycle_start: string; cycle_end: string; days_left_in_cycle: number; chips: string[];
  items: { service_id: string; name: string; units: number; remaining: number; can_book: boolean; unit_text: string; frequency: string; planned: number; done: number; booked: number; state: "used" | "scheduled" | "none"; visits: { date: string; slot: string; status: string; code?: string }[] }[];
  addon_credits: { per_month: number; used: number; remaining: number } | null; visits_to_book: number; all_done: boolean; home: { name?: string; bathrooms?: number; kitchens?: number };
};

export function useIncluded() {
  const [inc, setInc] = useState<Included | null>(null);
  useFocusEffect(useCallback(() => { api("/membership/included").then((r) => setInc(r.membership || null)).catch(() => setInc(null)); }, []));
  return inc;
}

/** The member's card: status, dates and a glance at what the plan covers. Tap for the full view. */
export function MembershipCard({ m, inc, footer }: { m: any; inc: Included | null; footer?: React.ReactNode }) {
  const { colors } = useTheme();
  const router = useRouter();
  const fmt = (d: string) => fmtDate(d, { day: "numeric", month: "short", year: "numeric" });
  return (
    <View testID="membership-card" style={{ borderRadius: radius.lg, backgroundColor: "#0F4A36", padding: space.lg, gap: space.md }}>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
          <Icon name="badge-check" size={16} color={GOLD} />
          <T v="caption" weight="bold" color={GOLD} style={{ letterSpacing: 1 }}>YOUR MEMBERSHIP</T>
        </View>
        <Badge status={m.status} testID="membership-status-badge" />
      </View>
      <T v="h1" color="#FFFFFF" testID="membership-plan-name">{m.plan_name}</T>
      <View style={{ flexDirection: "row", gap: space.xl }}>
        <View><T v="caption" color={colors.onBrand} style={{ opacity: 0.7 }}>Member since</T><T weight="semibold" color="#FFFFFF">{fmt(m.start_date)}</T></View>
        <View><T v="caption" color={colors.onBrand} style={{ opacity: 0.7 }}>{m.autopay?.status === "active" ? "Next renewal" : "Valid until"}</T><T weight="semibold" color="#FFFFFF" testID="membership-end-date">{fmt(m.end_date)}</T></View>
      </View>
      {inc?.chips?.length ? (
        <Card onPress={() => router.push("/membership/included" as any)} testID="membership-included-open" style={{ backgroundColor: "rgba(255,255,255,0.1)", borderWidth: 0, gap: space.sm }}>
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
            <T v="small" weight="bold" color={GOLD}>WHAT&apos;S INCLUDED</T>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 2 }}><T v="small" color={colors.onBrand}>Full view</T><Icon name="chevron-right" size={16} color={colors.onBrand} /></View>
          </View>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
            {inc.chips.map((c, i) => (
              <View key={i} style={{ flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: 12, paddingVertical: 6, borderRadius: radius.pill, backgroundColor: "#FFFFFF" }}>
                <Icon name="check" size={13} color={colors.brandPrimary} />
                <T v="small" weight="bold" color={colors.brandPrimary}>{c}</T>
              </View>
            ))}
          </View>
          <T v="caption" color={colors.onBrand} style={{ opacity: 0.85 }}>
            {inc.all_done ? "All of this month's visits are used" : `${inc.items.filter((i) => i.state === "used").length} of ${inc.items.filter((i) => i.planned).length} used this month · ${inc.days_left_in_cycle} days left`}
          </T>
        </Card>
      ) : null}
      {footer}
    </View>
  );
}

/** A short look at the home: how complete the profile is, what is in it, and what is next. Opens My Home. */
export function HomeOverview() {
  const { colors } = useTheme();
  const router = useRouter();
  const [d, setD] = useState<any>(null);
  useFocusEffect(useCallback(() => { api("/home/overview").then(setD).catch(() => setD(null)); }, []));
  if (!d) return null;
  const rooms = (d.rooms || []).length, assets = (d.assets || []).length;
  const due = (d.assets || []).filter((a: any) => a.maintenance_state === "overdue" || a.maintenance_state === "soon").length;
  const next = (d.upcoming || [])[0];
  const stat = (icon: string, n: number | string, label: string) => (
    <View style={{ flex: 1, alignItems: "center", gap: 2, paddingVertical: space.sm, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary }}>
      <Icon name={icon as any} size={18} color={colors.brandPrimary} /><T v="h3">{n}</T><T v="caption" color={colors.muted}>{label}</T>
    </View>
  );
  return (
    <Card testID="membership-my-home-card" onPress={() => router.push("/my-home")} style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <View style={{ width: 38, height: 38, borderRadius: 19, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}><Icon name="house" size={20} color={colors.brandPrimary} /></View>
        <View style={{ flex: 1 }}><T v="h3">My Home</T><T v="caption" color={colors.muted}>Profile {d.score}% complete</T></View>
        <Icon name="chevron-right" size={20} color={colors.muted} />
      </View>
      <View style={{ height: 6, borderRadius: 3, backgroundColor: colors.surfaceTertiary, overflow: "hidden" }}><View style={{ width: `${d.score}%`, height: 6, backgroundColor: colors.brandPrimary }} /></View>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        {stat("layout-grid", rooms, "Rooms")}{stat("bath", (d.bathrooms || []).length, "Bathrooms")}{stat("cooking-pot", (d.kitchens || []).length, "Kitchens")}{stat("plug", assets, "Appliances")}
      </View>
      {due ? <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}><Icon name="triangle-alert" size={14} color={colors.warning} /><T v="small" color={colors.warning}>{due} appliance{due > 1 ? "s" : ""} need care</T></View> : null}
      {next ? <T v="small" color={colors.muted}>Next visit: {next.service_name}, {fmtDate(next.date)}</T> : null}
      {d.score < 100 ? <Button small variant="outline" title="Continue setup" onPress={() => router.push("/home-setup")} /> : null}
    </Card>
  );
}


/** Once a member has a plan: the visits it includes that are still to be booked this month, each one tap from booking. */
export function BookVisitsCard({ inc }: { inc: Included | null }) {
  const { colors } = useTheme();
  const router = useRouter();
  if (!inc || inc.status !== "active") return null;
  const todo = inc.items.filter((i) => i.can_book);
  if (!todo.length) return null;
  return (
    <Card testID="book-visits-card" style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <Icon name="calendar-plus" size={20} color={colors.brandPrimary} />
        <View style={{ flex: 1 }}>
          <T v="h3">Book your visits</T>
          <T v="caption" color={colors.muted}>{inc.visits_to_book} visit{inc.visits_to_book === 1 ? "" : "s"} included in your plan this month, not booked yet.</T>
        </View>
      </View>
      {todo.map((i) => (
        <View key={i.service_id} style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
          <View style={{ flex: 1 }}>
            <T weight="semibold">{i.name}</T>
            <T v="caption" color={colors.muted}>{i.unit_text} · {i.frequency} · {i.remaining} left</T>
          </View>
          <Button small title="Book" testID={`book-visit-${i.service_id}`} onPress={() => router.push({ pathname: "/booking/[serviceId]", params: { serviceId: i.service_id, units: String(i.units) } } as any)} />
        </View>
      ))}
    </Card>
  );
}
