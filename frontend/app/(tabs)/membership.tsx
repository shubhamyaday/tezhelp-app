import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate, money } from "@/src/api";
import { useAuth } from "@/src/auth";
import { householdLine } from "@/src/components/Household";
import { usesNativeTabs } from "@/src/navigation";
import { radius, space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Empty, ErrorView, FadeIn, Icon, Loading, Row, Section, T } from "@/src/ui";
import { BookingCard } from "./home";

function Bullet({ icon = "check", text }: { icon?: any; text: string }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", gap: space.sm, alignItems: "flex-start" }}>
      <Icon name={icon} size={16} color={colors.brandPrimary} style={{ marginTop: 2 }} />
      <T v="small" style={{ flex: 1 }}>{text}</T>
    </View>
  );
}

export function PlanCard({ p, onChoose }: { p: any; onChoose?: () => void }) {
  const { colors } = useTheme();
  return (
    <Card testID={`plan-card-${p.id}`} style={{ borderRadius: radius.xl, padding: space.xl, gap: space.md }}>
      <T v="label" color={colors.brandPrimary}>MEMBERSHIP</T>
      <T v="h1">{p.name}</T>
      {p.description ? <T color={colors.muted}>{p.description}</T> : null}
      <T v="display" color={colors.brandPrimary} testID={`plan-price-${p.id}`}>{money(p.price)}<T v="small" color={colors.muted}> / {p.billing_label || `${p.duration_days} days`} + {p.gst_rate}% GST</T></T>
      <View style={{ gap: space.sm }}>
        <Bullet icon="calendar-check" text={`${p.visits_per_cycle} visit(s) every ${p.duration_days} days`} />
        {p.included_services?.map((s: any) => <Bullet key={s.id} text={`Includes ${s.name}`} />)}
        {p.complimentary?.map((c: any) => <Bullet key={c.name} icon="gift" text={`Complimentary ${c.name}${c.description ? ` — ${c.description}` : ""}`} />)}
        {p.benefits?.map((b: string) => <Bullet key={b} icon="sparkles" text={b} />)}
      </View>
      {p.terms ? <T v="caption" color={colors.muted}>{p.terms}</T> : null}
      {p.renewal_rule ? <T v="caption" color={colors.muted}>{p.renewal_rule}</T> : null}
      {onChoose ? <Button testID={`plan-choose-${p.id}`} title={`Join for ${money(p.total)}`} onPress={onChoose} /> : null}
    </Card>
  );
}

export default function MembershipTab() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { user, isMember, membership: activeM } = useAuth();
  const [data, setData] = useState<any>(null);
  const [plans, setPlans] = useState<any[] | null>(null);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try {
      setPlans(await api("/catalog/plans", { auth: false }));
      setData(user ? await api("/membership") : null);
    } catch (e: any) {
      setError(e.message);
    }
  }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const m = data?.membership;
  const choose = (p: any) => (user ? router.push(`/membership/${p.id}`) : router.push({ pathname: "/auth/login", params: { next: `/membership/${p.id}` } }));
  const upcoming = (data?.bookings || []).filter((b: any) => b.status === "confirmed");
  const past = (data?.bookings || []).filter((b: any) => b.status !== "confirmed");

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.md, paddingHorizontal: space.lg, paddingBottom: space.md }}>
        <T v="display">Membership</T>
        <T color={colors.muted}>{m ? "Your household care, all in one place." : "Recurring care on a schedule that works for you."}</T>
      </View>
      <ScrollView
        contentContainerStyle={{ padding: space.lg, paddingTop: space.sm, gap: space.xl, paddingBottom: (usesNativeTabs ? insets.bottom : 0) + space.xl }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
      >
        {error ? <ErrorView message={error} onRetry={load} /> : !plans ? <Loading /> : m ? (
          <>
            <FadeIn>
              <Card tone="sage" testID="membership-dashboard-card" style={{ borderRadius: radius.xl, padding: space.xl, gap: space.md }}>
                <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                  <T v="label" color={colors.brandPrimary}>ACTIVE PLAN</T>
                  <Badge status={m.status} testID="membership-status-badge" />
                </View>
                <T v="h1" testID="membership-plan-name">{m.plan_name}</T>
                <View style={{ flexDirection: "row", gap: space.md }}>
                  <View style={{ flex: 1, backgroundColor: colors.surfaceSecondary, borderRadius: radius.md, padding: space.md }}>
                    <T v="caption" color={colors.muted}>Visits remaining</T>
                    <T v="h1" color={colors.brandPrimary} testID="membership-visits-remaining">{m.visits_remaining}<T v="small" color={colors.muted}> of {m.visits_total}</T></T>
                  </View>
                  <View style={{ flex: 1, backgroundColor: colors.surfaceSecondary, borderRadius: radius.md, padding: space.md }}>
                    <T v="caption" color={colors.muted}>{m.renewal_due ? "Renews in" : "Valid for"}</T>
                    <T v="h1" color={m.renewal_due ? colors.warning : colors.onSurface}>{Math.max(m.days_left, 0)}<T v="small" color={colors.muted}> days</T></T>
                  </View>
                </View>
                <Row label="Started" value={fmtDate(m.start_date, { day: "numeric", month: "short", year: "numeric" })} />
                <Row label="Valid until" value={fmtDate(m.end_date, { day: "numeric", month: "short", year: "numeric" })} testID="membership-end-date" />
                <Row label="Frequency" value={`${m.plan_snapshot.visits_per_cycle} visit(s) / ${m.plan_snapshot.duration_days} days`} />
                {m.household ? <Row label="Household" value={householdLine(m.household)} /> : null}
                <Button testID="membership-book-button" title="Book an eligible visit" icon="calendar-plus" disabled={m.status !== "active"} onPress={() => router.push("/(tabs)/book")} />
                {m.renewal_due ? <Button testID="membership-renew-button" variant="outline" title="Renew membership" onPress={() => router.push(`/membership/${m.plan_id}`)} /> : null}
              </Card>
            </FadeIn>
            <Section title="Your benefits">
              <Card style={{ gap: space.sm }}>
                {m.included_services?.map((s: any) => <Bullet key={s.id} text={`${s.name} — covered`} />)}
                {m.plan_snapshot.complimentary?.map((c: any) => <Bullet key={c.name} icon="gift" text={`Complimentary ${c.name}${c.description ? ` — ${c.description}` : ""}`} />)}
                {m.plan_snapshot.benefits?.map((b: string) => <Bullet key={b} icon="sparkles" text={b} />)}
              </Card>
            </Section>
            <Card tone="brand" testID="membership-tez-card" onPress={() => router.push("/(tabs)/tez")} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <Icon name="sparkles" size={22} color={colors.onBrand} />
              <View style={{ flex: 1 }}>
                <T v="h3" color={colors.onBrand}>Tez, your personal concierge</T>
                <T v="small" color={colors.onBrand} style={{ opacity: 0.85 }}>Ask about visits, benefits or renewal.</T>
              </View>
              <Icon name="chevron-right" size={20} color={colors.onBrand} />
            </Card>
            <Section title="Upcoming">
              {upcoming.length ? upcoming.map((b: any) => <BookingCard key={b.id} b={b} />) : <Empty icon="calendar-check" title="No visit booked" text={m.visits_remaining > 0 ? "You have a covered visit waiting." : undefined} />}
            </Section>
            {data.addon_opportunities?.length ? (
              <Section title="Add to your next visit">
                {data.addon_opportunities.map((a: any) => (
                  <Card key={a.id} style={{ flexDirection: "row", justifyContent: "space-between" }}>
                    <T v="h3">{a.name}</T>
                    <T v="small" weight="bold" color={colors.brandPrimary}>{money(a.price)} + GST</T>
                  </Card>
                ))}
              </Section>
            ) : null}
            {past.length ? <Section title="Past visits">{past.slice(0, 5).map((b: any) => <BookingCard key={b.id} b={b} />)}</Section> : null}
          </>
        ) : (
          <>
            {!plans.length ? <Empty icon="badge-check" title="Memberships open soon" text="TezHelp will publish plans here." /> : plans.map((p, i) => (
              <FadeIn key={p.id} delay={i * 60}><PlanCard p={p} onChoose={() => choose(p)} /></FadeIn>
            ))}
            {data?.history?.length ? <T v="small" color={colors.muted}>Your previous membership has ended. Choose a plan to restart.</T> : null}
            {activeM && !isMember ? <T v="small" color={colors.warning}>Your membership is paused. Contact support to resume.</T> : null}
          </>
        )}
      </ScrollView>
    </View>
  );
}
