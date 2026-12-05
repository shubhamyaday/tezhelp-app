import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate } from "@/src/api";
import { Included } from "@/src/components/MemberHome";
import { RepeatSchedule } from "@/src/components/RepeatSchedule";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, ErrorView, Header, Icon, Loading, T } from "@/src/ui";

const STATE = {
  used: { icon: "circle-check", label: "Done this month", tone: "success" },
  scheduled: { icon: "calendar-check", label: "Booked", tone: "info" },
  none: { icon: "circle", label: "Not used yet", tone: "muted" },
} as const;

export default function IncludedScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const [inc, setInc] = useState<Included | null | undefined>(undefined);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const load = useCallback(async () => {
    setError("");
    try { const r = await api("/membership/included"); setInc(r.membership || null); } catch (e: any) { setError(e.message); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  const fmt = (d: string) => fmtDate(d, { day: "numeric", month: "short" });

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="What's included" subtitle={inc ? `${inc.plan_name} plan` : ""} />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xxl }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}>
        {error ? <ErrorView message={error} onRetry={load} /> : inc === undefined ? <Loading /> : inc === null ? (
          <Card><T color={colors.muted}>You don&apos;t have an active membership.</T></Card>
        ) : (<>
          <Card testID="included-cycle" style={{ gap: space.xs, backgroundColor: colors.brandTertiary }}>
            <T v="label" color={colors.brandPrimary}>THIS MONTH</T>
            <T v="h3">{fmt(inc.cycle_start)} to {fmt(inc.cycle_end)}</T>
            <T v="small" color={colors.muted}>{inc.days_left_in_cycle} day{inc.days_left_in_cycle === 1 ? "" : "s"} left in this cycle. Your plan runs until {fmtDate(inc.end_date, { day: "numeric", month: "short", year: "numeric" })}.</T>
          </Card>

          {inc.items.map((it) => {
            const st = STATE[it.state];
            const tone = (colors as any)[st.tone] || colors.muted;
            return (
              <Card key={it.service_id} testID={`included-${it.service_id}`} style={{ gap: space.md }}>
                <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
                  <View style={{ width: 46, height: 46, borderRadius: 23, alignItems: "center", justifyContent: "center", backgroundColor: it.state === "used" ? colors.success : colors.surfaceTertiary, borderWidth: it.state === "used" ? 0 : 1.5, borderColor: tone }}>
                    <Icon name={st.icon as any} size={24} color={it.state === "used" ? "#FFFFFF" : tone} />
                  </View>
                  <View style={{ flex: 1 }}>
                    <T v="h3">{it.name}</T>
                    <T v="small" color={colors.muted}>{it.unit_text} · {it.frequency}</T>
                  </View>
                  <View style={{ paddingHorizontal: 10, paddingVertical: 4, borderRadius: radius.pill, backgroundColor: colors.surfaceTertiary }}>
                    <T v="caption" weight="bold" color={tone}>{st.label}</T>
                  </View>
                </View>
                <View style={{ flexDirection: "row", gap: space.sm }}>
                  {[["Included", `${it.planned || 0} / month`], ["Done", String(it.done)], ["Booked", String(it.booked)]].map(([k, v]) => (
                    <View key={k} style={{ flex: 1, padding: space.sm, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary, alignItems: "center" }}>
                      <T weight="bold">{v}</T><T v="caption" color={colors.muted}>{k}</T>
                    </View>
                  ))}
                </View>
                {it.can_book ? (
                  <Button title={it.remaining > 1 ? `Book a visit (${it.remaining} left this month)` : "Book this month's visit"} icon="calendar-plus" onPress={() => router.push({ pathname: "/booking/[serviceId]", params: { serviceId: it.service_id, units: String(it.units) } } as any)} testID={`included-book-${it.service_id}`} />
                ) : it.state === "used" ? <T v="small" color={colors.muted}>All visits for this month are done. Your next visit opens after {fmt(inc.cycle_end)}.</T> : null}
                {inc.status === "active" ? <RepeatSchedule serviceId={it.service_id} frequency={it.frequency} planned={it.planned} onChange={load} /> : null}
                {it.visits.length ? (
                  <View style={{ gap: 4 }}>
                    {it.visits.map((v, i) => (
                      <View key={i} style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
                        <Icon name={v.status === "completed" ? "circle-check" : "clock"} size={15} color={v.status === "completed" ? colors.success : colors.muted} />
                        <T v="small" style={{ flex: 1 }}>{fmtDate(v.date, { day: "numeric", month: "short" })} · {v.slot}{v.code ? ` · ${v.code}` : ""}</T>
                        <T v="caption" color={colors.muted}>{v.status === "completed" ? "Completed" : "Upcoming"}</T>
                      </View>
                    ))}
                  </View>
                ) : <T v="small" color={colors.muted}>No visit used or booked yet this month.</T>}
              </Card>
            );
          })}

          {inc.addon_credits ? (
            <Card testID="included-addons" style={{ gap: space.xs }}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}><Icon name="sparkles" size={18} color={colors.brandPrimary} /><T v="h3">Free add-ons</T></View>
              <T v="small" color={colors.muted}>{inc.addon_credits.used} of {inc.addon_credits.per_month} used this month. {inc.addon_credits.remaining} left.</T>
            </Card>
          ) : null}

          {inc.home?.bathrooms || inc.home?.kitchens ? (
            <Card style={{ gap: space.xs }}>
              <T v="label" color={colors.muted}>YOUR HOME</T>
              <T v="small">{inc.home.bathrooms ? `${inc.home.bathrooms} bathroom${inc.home.bathrooms > 1 ? "s" : ""}` : ""}{inc.home.bathrooms && inc.home.kitchens ? " · " : ""}{inc.home.kitchens ? `${inc.home.kitchens} kitchen${inc.home.kitchens > 1 ? "s" : ""}` : ""}</T>
              <T v="caption" color={colors.muted}>Need the plan to cover more? Match it to your home in Customise plan.</T>
            </Card>
          ) : null}
          <Button variant="outline" title="Customise plan" icon="sliders-horizontal" onPress={() => router.push("/customize-plan" as any)} testID="included-customise" />
        </>)}
      </ScrollView>
    </View>
  );
}
