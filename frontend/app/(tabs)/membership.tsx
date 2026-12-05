import React, { useCallback, useState } from "react";
import { Alert, Platform, RefreshControl, ScrollView, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useFeatures } from "@/src/features";
import { api, fmtDate, money } from "@/src/api";
import { useAuth } from "@/src/auth";
import { BENEFIT_ICONS, parseBenefit, planPrice, useMembershipPlan } from "@/src/membershipPlan";
import { useTabBarSpace } from "@/src/navigation";
import { radius, space, useTheme } from "@/src/theme";
import { prettyCategory, friendlyDescription, requestStatus } from "@/src/te/types";
import CoverHomeCard from "@/src/components/CoverHomeCard";
import { Activity } from "@/src/components/ActivityCard";
import { PauseCard } from "@/src/components/PauseCard";
import TezDesk from "@/src/components/TezDesk";
import PlanCard from "@/src/components/PlanCard";
import TezAiBanner, { TezAiStrip } from "@/src/components/TezAiBanner";
import { BookVisitsCard, HomeOverview, MembershipCard, useIncluded } from "@/src/components/MemberHome";
import { Badge, Button, Card, ErrorView, Footer, Icon, Loading, Row, Section, T, toast } from "@/src/ui";

function confirmAction(title: string, body: string, onYes: () => void) {
  if (Platform.OS === "web") {
    if (window.confirm(`${title}\n\n${body}`)) onYes();
    return;
  }
  Alert.alert(title, body, [{ text: "Keep autopay", style: "cancel" }, { text: "Cancel autopay", style: "destructive", onPress: onYes }]);
}

export function Benefits({ plan }: { plan: any }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }} testID="membership-benefits">
      {(plan.benefits || []).map((b: string, i: number) => {
        const { title, text } = parseBenefit(b);
        return (
          <Card key={b} testID={`membership-benefit-${i}`} style={{ width: "47%", flexGrow: 1, gap: space.sm }}>
            <View style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
              <Icon name={(BENEFIT_ICONS[i] || "check") as any} size={20} color={colors.brandPrimary} />
            </View>
            <T v="h3">{title}</T>
            {text ? <T v="small" color={colors.muted}>{text}</T> : null}
          </Card>
        );
      })}
    </View>
  );
}

export default function Membership() {
  const fx = useFeatures();
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { user, isMember, refresh } = useAuth();
  const { plan, error: planError, load: loadPlan } = useMembershipPlan();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [reqs, setReqs] = useState<any[] | null>(null);
  const [all, setAll] = useState<any[]>([]);          // every published plan, for the side-by-side choice
  useFocusEffect(useCallback(() => { api("/catalog/plans", { auth: false }).then(setAll).catch(() => setAll([])); }, []));

  const load = useCallback(async () => {
    setError("");
    try { setData(user ? await api("/membership") : null); } catch (e: any) { setError(e.message); }
  }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useFocusEffect(useCallback(() => { load(); }, [load]));

  useFocusEffect(useCallback(() => { if (user) api("/te/requests").then(setReqs).catch(() => setReqs([])); }, [user?.id])); // eslint-disable-line react-hooks/exhaustive-deps
  const inc = useIncluded();
  const m = data?.membership;
  const settled = !!m && m.autopay?.status === "active";          // active home, autopay on: nothing to renew, nothing to sell
  const openReqs = (reqs || []).filter((r) => requestStatus(r.status, r.status_label).group !== "done");
  const price = plan ? money(planPrice(plan)) : "";
  const join = async () => {
    // When the admin has published Premium/Gold, members choose between them; otherwise the single plan checkout is used.
    const plans = await api("/catalog/plans", { auth: false }).catch(() => []);
    const target = plans.length ? "/membership/choose" : "/membership/join";
    return user ? router.push(target as any) : router.push({ pathname: "/auth/login", params: { next: target } });
  };

  const doCancel = async () => {
    setCancelling(true);
    try {
      await api("/memberships/autopay/cancel", { body: {} });
      toast("Autopay cancelled. Your membership stays active until it ends.");
      await load();
      refresh();
    } catch (e: any) { toast(e.message, "error"); } finally { setCancelling(false); }
  };
  const cancelAutopay = () => confirmAction("Cancel autopay?", `Your membership stays active until ${fmtDate(m.end_date, { day: "numeric", month: "short" })}. After that you can rejoin anytime.`, doCancel);

  const tabSpace = useTabBarSpace();
  const bottom = tabSpace;
  const showFooter = !!plan && !m && all.length <= 1;

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.md, paddingHorizontal: space.lg, paddingBottom: space.md }}>
        <T v="display">{fx.tez_ai ? "Tez AI" : "Membership"}</T>
      </View>
      <ScrollView
        contentContainerStyle={{ padding: space.lg, paddingTop: space.sm, gap: space.xl, paddingBottom: (showFooter ? space.lg : bottom + space.lg) }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await Promise.all([load(), loadPlan()]); setRefreshing(false); }} />}
      >
        {error || planError ? <ErrorView message={error || planError} onRetry={() => { load(); loadPlan(); }} /> : null}
        {plan === null || (user && !data && !error) ? <Loading /> : null}
        {fx.tez_ai && plan !== null && !(user && !data && !error) ? <TezAiStrip member={!!m} limit={Number((plan || all[0] || {}).tez_daily_limit) || 0} /> : null}

        {settled ? (
          <>
            <MembershipCard m={m} inc={inc} />
            <BookVisitsCard inc={inc} />
            {fx.home_profile ? <HomeOverview /> : null}
            <PauseCard m={m} onChange={() => { load(); loadPlan(); }} />
            {fx.tez_ai ? <Card tone="brand" testID="membership-tez-card" onPress={() => router.push("/tez")} style={{ borderRadius: radius.lg, padding: space.xl, gap: space.md }}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
                <View style={{ width: 48, height: 48, borderRadius: 24, backgroundColor: "rgba(255,255,255,0.18)", alignItems: "center", justifyContent: "center" }}><Icon name="message-circle" size={24} color={colors.onBrand} /></View>
                <View style={{ flex: 1 }}>
                  <T v="h2" color={colors.onBrand}>Chat with Tez</T>
                  <T v="small" color={colors.onBrand} style={{ opacity: 0.85 }}>Tell Tez what your home needs. It plans, checks and keeps track for you.</T>
                </View>
              </View>
              <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm, backgroundColor: "#FFFFFF", borderRadius: radius.pill, paddingHorizontal: space.lg, minHeight: 48 }}>
                <T color={colors.muted} style={{ flex: 1 }}>Ask Tez anything…</T>
                <Icon name="arrow-up" size={18} color={colors.brandPrimary} />
              </View>
            </Card> : null}

            {fx.tez_ai ? <TezDesk reqs={reqs} /> : null}

            <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm, justifyContent: "center", paddingTop: space.sm }} testID="membership-settled-line">
              <Icon name="badge-check" size={15} color={colors.brandPrimary} />
              <T v="small" color={colors.muted}>{m.plan_name} · autopay on · renews {fmtDate(m.end_date, { day: "numeric", month: "short" })}</T>
            </View>
            <Button testID="membership-cancel-autopay-button" small variant="ghost" title="Cancel autopay" loading={cancelling} onPress={cancelAutopay} />
          </>
        ) : m ? (
          <>
            <MembershipCard m={m} inc={inc} footer={
              <View style={{ gap: space.sm }}>
                {m.autopay ? <T v="small" color={colors.onBrand} testID="membership-autopay-status">{m.autopay.status === "active" ? `Autopay on · ${money(m.autopay.amount)}/month` : m.autopay.status === "halted" ? "Autopay payment failed" : "Autopay off"}</T> : null}
                {["active", "halted"].includes(m.autopay?.status) ? (
                  <Button testID="membership-cancel-autopay-button" variant="ghost" title="Cancel autopay" loading={cancelling} onPress={cancelAutopay} />
                ) : (
                  <Button testID="membership-renew-button" variant="secondary" title="Renew membership" onPress={join} />
                )}
              </View>} />
            <BookVisitsCard inc={inc} />
            {fx.home_profile ? <HomeOverview /> : null}
            <PauseCard m={m} onChange={() => { load(); loadPlan(); }} />
            {fx.tez_ai ? <Card tone="brand" testID="membership-tez-card" onPress={() => router.push("/tez")} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <Icon name="message-circle" size={22} color={colors.onBrand} />
              <View style={{ flex: 1 }}>
                <T v="h3" color={colors.onBrand}>Chat with Tez</T>
                <T v="small" color={colors.onBrand} style={{ opacity: 0.85 }}>Your AI home agent, with a person on WhatsApp when you need one.</T>
              </View>
              <Icon name="chevron-right" size={20} color={colors.onBrand} />
            </Card> : null}
            {fx.tez_ai ? <TezDesk reqs={reqs} /> : null}
            <Card testID="membership-customise-card" onPress={() => router.push("/customize-plan" as any)} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <Icon name="sliders-horizontal" size={22} color={colors.brandPrimary} />
              <View style={{ flex: 1 }}><T v="h3">Customise plan</T><T v="caption" color={colors.muted}>Match units and visits to your home</T></View>
              <Icon name="chevron-right" size={20} color={colors.muted} />
            </Card>
            <CoverHomeCard />
            {plan ? <Section title="Your benefits"><Benefits plan={plan} /></Section> : null}
          </>
        ) : all.length > 1 ? (
          <>
            <View style={{ gap: space.xs }} testID="membership-plans">
              <T v="h1">Become a TezHelp member</T>
              <T color={colors.muted}>Pick a plan, see everything you get, and join in a minute. Cancel anytime.</T>
            </View>
            <Card tone="sage" style={{ gap: space.sm }} testID="membership-why">
              <T v="label" color={colors.brandPrimary}>WHY JOIN</T>
              {[
                ["tag", "Member prices on every booking", "Lower rates on every service, every time."],
                ["badge-check", "No platform fee", "What you see is what you pay."],
                ["circle-pause", "Pause anytime", "Going away? Pause for up to 30 days and your validity is extended by the days you pause."],
                ...(fx.tez_ai ? [["message-circle", "Tez, your home assistant", "Ask about bookings, plans and your home any time."]] : []),
              ].map(([icon, title, text]) => (
                <View key={title} style={{ flexDirection: "row", gap: space.md, alignItems: "flex-start" }}>
                  <Icon name={icon as any} size={20} color={colors.brandPrimary} style={{ marginTop: 2 }} />
                  <View style={{ flex: 1 }}>
                    <T v="h3">{title}</T>
                    <T v="small" color={colors.muted}>{text}</T>
                  </View>
                </View>
              ))}
            </Card>
            {[...all].sort((x: any, y: any) => (x.quote?.due_today ?? x.price) - (y.quote?.due_today ?? y.price)).map((p: any, i: number, arr: any[]) => (
              <PlanCard key={p.id} plan={p} isMember={false} featured={arr.length > 1 && i === arr.length - 1}
                onChoose={() => router.push(user ? ({ pathname: "/membership/choose", params: { plan: p.id } } as any) : ({ pathname: "/auth/login", params: { next: `/membership/choose?plan=${p.id}` } } as any))}
                testID={`membership-plan-${p.home?.tier || p.id}`} />
            ))}
            <CoverHomeCard />
            <Button title="Compare plans side by side" variant="secondary" onPress={() => router.push(user ? "/membership/choose" : { pathname: "/auth/login", params: { next: "/membership/choose" } } as any)} testID="membership-compare-button" />
          </>
        ) : plan ? (
          <>
            <View style={{ gap: space.md }} testID="membership-hero">
              <T v="h1">{plan.headline || "Your home deserves regular care."}</T>
              <T color={colors.muted}>{plan.subheadline || plan.description}</T>
              <Card tone="sage" style={{ alignItems: "center", gap: 2, paddingVertical: space.xl }}>
                <T v="display" color={colors.brandPrimary} testID="membership-price">{price}<T v="h3" color={colors.muted}> / month</T></T>
                <T v="small" color={colors.muted}>{plan.price_includes_gst ? "Includes GST · " : ""}Renews monthly · Cancel anytime</T>
              </Card>
            </View>
            <Benefits plan={plan} />
            <Card style={{ gap: space.sm }} testID="membership-billing-card">
              <T v="h3">How billing works</T>
              {[
                `${price} is charged today, then every month by autopay (UPI, card or bank mandate).`,
                "Cancel anytime from this tab — benefits continue until the month you paid for ends.",
                "Service bookings are paid separately, at member prices with no platform fee.",
              ].map((t) => (
                <View key={t} style={{ flexDirection: "row", gap: space.sm }}>
                  <Icon name="check" size={16} color={colors.brandPrimary} style={{ marginTop: 2 }} />
                  <T v="small" style={{ flex: 1 }}>{t}</T>
                </View>
              ))}
            </Card>
            {data?.history?.length ? <T v="small" color={colors.muted}>Your previous membership has ended. Rejoin anytime.</T> : null}
          </>
        ) : plan === false ? (
          <T color={colors.muted}>Membership opens soon.</T>
        ) : null}
      </ScrollView>
      {showFooter ? (
        <Footer bottom={tabSpace + space.sm}>
          <Button testID="membership-join-button" title={`Become a Member — ${price}/month`} onPress={join} />
        </Footer>
      ) : null}
    </View>
  );
}
