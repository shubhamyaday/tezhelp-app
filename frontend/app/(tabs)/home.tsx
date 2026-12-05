import React, { useCallback, useState } from "react";
import { Pressable, RefreshControl, ScrollView, View } from "react-native";
import { Image } from "expo-image";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useFeatures } from "@/src/features";
import { api, fmtDate, fmtSlot, money } from "@/src/api";
import { useAuth } from "@/src/auth";
import { Activity, ActivityCard, Approval, ApprovalCard } from "@/src/components/ActivityCard";
import { ServiceCard } from "@/src/components/ServiceCard";
import { TezBadge } from "@/src/components/TezAiBanner";
import { planPrice, useMembershipPlan } from "@/src/membershipPlan";
import { useTabBarSpace } from "@/src/navigation";
import { LOGO_URL, radius, space, useTheme } from "@/src/theme";
import { BookVisitsCard, useIncluded } from "@/src/components/MemberHome";
import { Badge, Button, Card, ErrorView, Icon, Loading, Section, T } from "@/src/ui";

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

const STEPS = [
  { icon: "list-checks", title: "Choose a service", text: "Pick what your home needs." },
  { icon: "calendar-clock", title: "Book a convenient slot", text: "Choose a date and time that suits you." },
  { icon: "sparkles", title: "We take care of your home", text: "A trained professional arrives on time." },
];
const TRUST = [
  { icon: "shield-check", title: "Verified professionals" },
  { icon: "clipboard-check", title: "Standard service checklists" },
  { icon: "calendar-check", title: "Reliable scheduling" },
  { icon: "headset", title: "Support when you need it" },
];

export default function Home() {
  const fx = useFeatures();
  const included = useIncluded();
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const tabSpace = useTabBarSpace();
  const router = useRouter();
  const { user, isMember, unread, refresh } = useAuth();
  const { plan } = useMembershipPlan();
  const [services, setServices] = useState<any[] | null>(null);
  const [feed, setFeed] = useState<{ soon: Activity[]; upcoming: Activity[]; approvals: Approval[] } | null>(null);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try {
      setServices(await api("/catalog/services", { auth: false }));
      if (user) {
        const f = await api("/my/activity").catch(() => null);
        setFeed(f);
        refresh();
      }
    } catch (e: any) {
      setError(e.message);
    }
  }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const price = plan ? money(planPrice(plan)) : "";
  const goServices = () => router.push("/(tabs)/book");
  const goMember = () => router.push("/(tabs)/membership");
  const active = (services || []).filter((s) => !s.coming_soon);
  const soon = (services || []).filter((s) => s.coming_soon);

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.lg, paddingBottom: space.sm, flexDirection: "row", alignItems: "center", gap: space.md }}>
        <Image source={{ uri: LOGO_URL }} style={{ width: 40, height: 40, borderRadius: 20 }} contentFit="cover" />
        <T v="h2" style={{ flex: 1 }} testID="home-greeting">{user?.name ? `Hi, ${user.name.split(" ")[0]}` : "TezHelp"}</T>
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
        contentContainerStyle={{ padding: space.lg, paddingBottom: tabSpace + space.xl, gap: space.xxl }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
      >
        {error ? <ErrorView message={error} onRetry={load} /> : null}

        {feed && feed.approvals.length ? (
          <Section title={`Waiting for you · ${feed.approvals.length}`}>
            <View testID="home-approvals" style={{ gap: space.sm }}>{feed.approvals.slice(0, 4).map((a) => <ApprovalCard key={`${a.kind}-${a.ref}`} a={a} />)}</View>
            {feed.approvals.length > 4 ? <Button small variant="ghost" title={`See all ${feed.approvals.length}`} onPress={() => router.push("/(tabs)/bookings")} /> : null}
          </Section>
        ) : null}

        {feed && feed.soon.length ? (
          <Section title="Next 24 hours" action={<Pressable onPress={() => router.push("/(tabs)/bookings")} testID="home-all-bookings-link"><T v="small" weight="bold" color={colors.brandPrimary}>All bookings</T></Pressable>}>
            <View testID="home-next-24h" style={{ gap: space.sm }}>{feed.soon.map((x) => <ActivityCard key={`${x.source}-${x.id}`} a={x} />)}</View>
          </Section>
        ) : feed && feed.upcoming.length ? (
          <Section title="Your next booking" action={<Pressable onPress={() => router.push("/(tabs)/bookings")} testID="home-all-bookings-link"><T v="small" weight="bold" color={colors.brandPrimary}>All bookings</T></Pressable>}>
            <ActivityCard a={feed.upcoming[0]} />
          </Section>
        ) : null}

        {/* Hero */}
        <Card tone="brand" testID="home-hero" style={{ borderRadius: radius.lg, padding: space.xl, gap: space.lg }}>
          <T v="display" color={colors.onBrand}>{isMember ? "Your home, taken care of." : "We take care of your home."}</T>
          <T color={colors.onBrand} style={{ opacity: 0.88 }}>{isMember ? "Book a visit or see what your plan includes. Member prices apply automatically." : "Book trusted home care services or become a TezHelp member for better prices and easier home maintenance."}</T>
          <Button variant="light" title="Explore Services" icon="arrow-right" onPress={goServices} testID="home-explore-services-button" />
          {isMember ? (
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm, justifyContent: "center" }}>
              <Icon name="badge-check" size={16} color={colors.onBrand} />
              <T v="small" weight="semibold" color={colors.onBrand} testID="home-member-chip">You&apos;re a TezHelp member</T>
            </View>
          ) : (
            <Pressable onPress={goMember} testID="home-hero-member-link" style={{ minHeight: 44, alignItems: "center", justifyContent: "center" }}>
              <T weight="semibold" color={colors.onBrand}>Become a Member{price ? ` · ${price}/month` : ""}</T>
            </Pressable>
          )}
        </Card>

        {user && isMember ? <BookVisitsCard inc={included} /> : null}

        {user && isMember && fx.home_profile ? (
          <Card testID="home-my-home-card" onPress={() => router.push("/my-home")} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
            <View style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center" }}>
              <Icon name="house" size={20} color={colors.brandPrimary} />
            </View>
            <View style={{ flex: 1 }}>
              <T v="h3">My Home</T>
              <T v="small" color={colors.muted}>Your home profile, care calendar and floor plan.</T>
            </View>
            <Icon name="chevron-right" size={20} color={colors.muted} />
          </Card>
        ) : null}

        {user && fx.tez_ai ? (
          <Card testID="home-ask-te-card" onPress={() => router.push("/tez")} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
            <TezBadge size={44} />
            <View style={{ flex: 1 }}>
              <T v="h3">Ask Tez AI</T>
              <T v="small" color={colors.muted}>Tell Tez what your home needs. It keeps track for you.</T>
            </View>
            <Icon name="chevron-right" size={20} color={colors.muted} />
          </Card>
        ) : null}

        {/* Services */}
        <Section title="Popular services">
          {!services && !error ? <Loading /> : null}
          {active.slice(0, 4).map((s) => <ServiceCard key={s.id} s={s} isMember={isMember} />)}
          {active.length > 4 ? <Button variant="secondary" title={`See all ${active.length} services`} onPress={goServices} testID="home-see-all-services" /> : null}
          {soon.length ? (
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }} testID="home-coming-soon">
              <T v="small" color={colors.muted} style={{ width: "100%" }}>Coming soon</T>
              {soon.map((s) => (
                <View key={s.id} style={{ paddingHorizontal: space.md, paddingVertical: space.sm, borderRadius: radius.pill, backgroundColor: colors.surfaceTertiary }}>
                  <T v="small" weight="semibold" color={colors.brandPrimary}>{s.name}</T>
                </View>
              ))}
            </View>
          ) : null}
        </Section>

        {/* Membership highlight */}
        {plan && !isMember ? (
          <Card tone="sage" testID="home-membership-highlight" style={{ borderRadius: radius.lg, padding: space.xl, gap: space.md }}>
            <T v="label" color={colors.brandPrimary}>TEZHELP MEMBERSHIP</T>
            <T v="display" color={colors.brandPrimary}>{price}<T v="h3" color={colors.muted}> / month</T></T>
            {["No platform fees on every booking", "Member-only service prices", "Priority booking"].map((t) => (
              <View key={t} style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
                <Icon name="check" size={18} color={colors.brandPrimary} />
                <T>{t}</T>
              </View>
            ))}
            <Button title="Become a Member" onPress={goMember} testID="home-become-member-button" style={{ marginTop: space.sm }} />
          </Card>
        ) : null}

        {/* How it works */}
        <Section title="How TezHelp works">
          {STEPS.map((s, i) => (
            <View key={s.title} style={{ flexDirection: "row", gap: space.md, alignItems: "center" }} testID={`home-step-${i + 1}`}>
              <View style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
                <T v="h3" color={colors.brandPrimary}>{i + 1}</T>
              </View>
              <View style={{ flex: 1 }}>
                <T v="h3">{s.title}</T>
                <T v="small" color={colors.muted}>{s.text}</T>
              </View>
            </View>
          ))}
        </Section>

        {/* Trust */}
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }} testID="home-trust">
          {TRUST.map((t) => (
            <Card key={t.title} style={{ width: "47%", flexGrow: 1, gap: space.sm }}>
              <Icon name={t.icon as any} size={22} color={colors.brandPrimary} />
              <T v="small" weight="semibold">{t.title}</T>
            </Card>
          ))}
        </View>

        {/* Final CTA */}
        <View style={{ gap: space.md, alignItems: "stretch" }} testID="home-final-cta">
          <T v="h1" style={{ textAlign: "center" }}>A better way to take care of your home.</T>
          <Button title="Explore Services" onPress={goServices} testID="home-final-services-button" />
          {!isMember ? <Button variant="outline" title="Join Membership" onPress={goMember} testID="home-final-member-button" /> : null}
        </View>
      </ScrollView>
    </View>
  );
}
