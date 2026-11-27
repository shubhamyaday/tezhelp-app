import React, { useCallback, useEffect, useState } from "react";
import { Pressable, RefreshControl, ScrollView, View } from "react-native";
import { Image } from "expo-image";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate, fmtSlot, money } from "@/src/api";
import { useAuth } from "@/src/auth";
import { usesNativeTabs } from "@/src/navigation";
import { LOGO_URL, radius, space, useTheme } from "@/src/theme";
import { Badge, Button, Card, ErrorView, FadeIn, Icon, Loading, Section, T } from "@/src/ui";

export function BookingCard({ b }: { b: any }) {
  const { colors } = useTheme();
  const router = useRouter();
  return (
    <Card testID={`booking-card-${b.id}`} onPress={() => router.push(`/bookings/${b.id}`)}>
      <View style={{ flexDirection: "row", gap: space.md, alignItems: "center" }}>
        <View style={{ width: 52, height: 56, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
          <T v="caption" color={colors.brandPrimary}>{fmtDate(b.date, { month: "short" })}</T>
          <T v="h2" color={colors.brandPrimary}>{fmtDate(b.date, { day: "numeric" })}</T>
        </View>
        <View style={{ flex: 1, gap: 2 }}>
          <T v="h3">{b.service_name}</T>
          <T v="small" color={colors.muted}>{fmtDate(b.date)} · {fmtSlot(b.slot)} · {b.code}</T>
          <Badge status={b.status} />
        </View>
        <Icon name="chevron-right" size={20} color={colors.muted} />
      </View>
    </Card>
  );
}

export default function Home() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { user, membership, isMember, unread, refresh } = useAuth();
  const [services, setServices] = useState<any[] | null>(null);
  const [plans, setPlans] = useState<any[]>([]);
  const [bookings, setBookings] = useState<{ upcoming: any[]; past: any[] }>({ upcoming: [], past: [] });
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try {
      const [s, p] = await Promise.all([api("/catalog/services", { auth: false }), api("/catalog/plans", { auth: false })]);
      setServices(s);
      setPlans(p);
      if (user) {
        setBookings(await api("/bookings"));
        refresh();
      }
    } catch (e: any) {
      setError(e.message);
    }
  }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  useFocusEffect(useCallback(() => { load(); }, [load]));
  useEffect(() => { load(); }, [load]);

  const first = user?.name?.split(" ")[0];
  const hour = new Date().getHours();
  const greet = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const plan = plans[0];
  const next = bookings.upcoming[0];
  const bottomChrome = usesNativeTabs ? insets.bottom : 0;

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.lg, paddingBottom: space.md, flexDirection: "row", alignItems: "center", gap: space.md, backgroundColor: colors.surface }}>
        <Image source={{ uri: LOGO_URL }} style={{ width: 40, height: 40, borderRadius: 20 }} contentFit="cover" />
        <View style={{ flex: 1 }}>
          <T v="caption" color={colors.muted}>{greet}</T>
          <T v="h2" testID="home-greeting">{first ? `Hi, ${first}` : "Welcome to Tez"}</T>
        </View>
        {user ? (
          <Pressable testID="home-notifications-button" onPress={() => router.push("/notifications")} style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
            <Icon name="bell" size={20} color={colors.brandPrimary} />
            {unread > 0 ? <View testID="home-unread-dot" style={{ position: "absolute", top: 10, right: 11, width: 9, height: 9, borderRadius: 5, backgroundColor: colors.error }} /> : null}
          </Pressable>
        ) : (
          <Button small title="Log in" onPress={() => router.push("/auth/login")} testID="home-login-button" />
        )}
      </View>
      <ScrollView
        contentContainerStyle={{ padding: space.lg, paddingBottom: bottomChrome + space.xl, gap: space.xl }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
      >
        {error ? <ErrorView message={error} onRetry={load} /> : null}
        {!services && !error ? <Loading /> : null}

        {isMember && membership ? (
          <FadeIn>
            <Card tone="sage" testID="home-membership-card" onPress={() => router.push("/(tabs)/membership")} style={{ borderRadius: radius.xl, padding: space.xl, gap: space.md }}>
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                <T v="label" color={colors.brandPrimary}>YOUR HOUSEHOLD CARE</T>
                <Badge status={membership.status} testID="home-membership-status" />
              </View>
              <T v="h1" color={colors.onSurfaceTertiary}>{membership.plan_name}</T>
              <View style={{ flexDirection: "row", gap: space.md }}>
                <View style={{ flex: 1, backgroundColor: colors.surfaceSecondary, borderRadius: radius.md, padding: space.md }}>
                  <T v="caption" color={colors.muted}>Visits left</T>
                  <T v="h1" testID="home-visits-remaining" color={colors.brandPrimary}>{membership.visits_remaining}<T v="small" color={colors.muted}> / {membership.visits_total}</T></T>
                </View>
                <View style={{ flex: 1, backgroundColor: colors.surfaceSecondary, borderRadius: radius.md, padding: space.md }}>
                  <T v="caption" color={colors.muted}>Next eligible visit</T>
                  <T v="h3" color={colors.onSurface} style={{ marginTop: 4 }}>{membership.next_eligible_visit}</T>
                </View>
              </View>
              <T v="small" color={membership.renewal_due ? colors.warning : colors.muted}>
                {membership.renewal_due ? `Renews soon · valid until ${fmtDate(membership.end_date)}` : `Valid until ${fmtDate(membership.end_date)}`}
              </T>
              <Button testID="home-book-visit-button" title={membership.visits_remaining > 0 ? "Book my visit" : "Book a service"} icon="calendar-plus" onPress={() => router.push("/(tabs)/book")} />
            </Card>
          </FadeIn>
        ) : null}

        {next ? (
          <FadeIn delay={60}>
            <Section title="Upcoming visit" action={<Pressable onPress={() => router.push("/bookings")} testID="home-all-bookings-link"><T v="small" weight="bold" color={colors.brandPrimary}>All bookings</T></Pressable>}>
              <BookingCard b={next} />
            </Section>
          </FadeIn>
        ) : null}

        {isMember ? (
          <FadeIn delay={90}>
            <Card testID="home-tez-entry" onPress={() => router.push("/(tabs)/tez")} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <View style={{ width: 48, height: 48, borderRadius: 24, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" }}>
                <Icon name="sparkles" size={22} color={colors.onBrandPrimary} />
              </View>
              <View style={{ flex: 1 }}>
                <T v="h3">Ask Tez, your concierge</T>
                <T v="small" color={colors.muted}>Visits, benefits, renewal — answered from your account.</T>
              </View>
              <Icon name="chevron-right" size={20} color={colors.muted} />
            </Card>
          </FadeIn>
        ) : null}

        {services && services.length ? (
          <FadeIn delay={120}>
            <Section title={isMember ? "Services" : "Home care, by category"}>
              {services.map((s) => (
                <Card key={s.id} testID={`home-service-${s.id}`} onPress={() => router.push(`/booking/${s.id}`)} style={{ flexDirection: "row", gap: space.lg, alignItems: "center", borderRadius: radius.xl }}>
                  <Image source={{ uri: s.image_url }} style={{ width: 88, height: 88, borderRadius: radius.md }} contentFit="cover" transition={200} />
                  <View style={{ flex: 1, gap: 4 }}>
                    <T v="h3">{s.name}</T>
                    <T v="small" color={colors.muted} numberOfLines={2}>{s.description}</T>
                    <T v="small" weight="bold" color={colors.brandPrimary}>{money(s.price)} {s.unit_label || ""} + GST</T>
                  </View>
                  <View style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" }}>
                    <Icon name="arrow-right" size={18} color={colors.onBrandPrimary} />
                  </View>
                </Card>
              ))}
            </Section>
          </FadeIn>
        ) : null}

        {!isMember && plan ? (
          <FadeIn delay={160}>
            <Card tone="brand" testID="home-membership-promo" style={{ borderRadius: radius.xl, padding: space.xl, gap: space.md }}>
              <View style={{ alignSelf: "flex-start", backgroundColor: colors.brandSecondary, paddingHorizontal: space.md, paddingVertical: 4, borderRadius: radius.pill }}>
                <T v="caption" weight="bold" color={colors.onBrand}>Save more with a plan</T>
              </View>
              <T v="display" color={colors.onBrand}>Stop booking. Start maintaining.</T>
              <T color={colors.onBrand} style={{ opacity: 0.85 }}>
                {plan.name}: {plan.visits_per_cycle} visit(s) every {plan.duration_days} days{plan.complimentary?.length ? ` + complimentary ${plan.complimentary.map((c: any) => c.name).join(", ")}` : ""}, and your own Tez concierge.
              </T>
              <T v="h2" color={colors.onBrand}>{money(plan.price)}<T v="small" color={colors.onBrand}> / {plan.billing_label || `${plan.duration_days} days`} + GST</T></T>
              <Button variant="light" title="Explore membership" icon="badge-check" onPress={() => router.push("/(tabs)/membership")} testID="home-explore-membership-button" />
            </Card>
          </FadeIn>
        ) : null}

        {bookings.past.length ? (
          <Section title="Past bookings">
            {bookings.past.slice(0, 2).map((b) => <BookingCard key={b.id} b={b} />)}
          </Section>
        ) : null}

        <Card testID="home-support-card" onPress={() => router.push("/support")} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <Icon name="circle-help" size={22} color={colors.brandPrimary} />
          <View style={{ flex: 1 }}>
            <T v="h3">Need help?</T>
            <T v="small" color={colors.muted}>Call, email or WhatsApp the TezHelp team.</T>
          </View>
          <Icon name="chevron-right" size={20} color={colors.muted} />
        </Card>
      </ScrollView>
    </View>
  );
}
