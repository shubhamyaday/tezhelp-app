import React, { useCallback, useState } from "react";
import { Alert, Platform, RefreshControl, ScrollView, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate, money } from "@/src/api";
import { useAuth } from "@/src/auth";
import { BENEFIT_ICONS, parseBenefit, planPrice, useMembershipPlan } from "@/src/membershipPlan";
import { useTabBarSpace } from "@/src/navigation";
import { radius, space, useTheme } from "@/src/theme";
import { prettyCategory, friendlyDescription, requestStatus } from "@/src/te/types";
import CoverHomeCard from "@/src/components/CoverHomeCard";
import { Activity } from "@/src/components/ActivityCard";
import PlanCard from "@/src/components/PlanCard";
import TezAiBanner from "@/src/components/TezAiBanner";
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
        <T v="display">Tez AI</T>
      </View>
      <ScrollView
        contentContainerStyle={{ padding: space.lg, paddingTop: space.sm, gap: space.xl, paddingBottom: (showFooter ? space.lg : bottom + space.lg) }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await Promise.all([load(), loadPlan()]); setRefreshing(false); }} />}
      >
        {error || planError ? <ErrorView message={error || planError} onRetry={() => { load(); loadPlan(); }} /> : null}
        {plan === null || (user && !data && !error) ? <Loading /> : null}
        {plan !== null && !settled && !(user && !data && !error) ? <TezAiBanner member={!!m} limit={Number((plan || all[0] || {}).tez_daily_limit) || 0} /> : null}

        {settled ? (
          <>
            <Card tone="brand" testID="membership-tez-card" onPress={() => router.push("/tez")} style={{ borderRadius: radius.lg, padding: space.xl, gap: space.md }}>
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
            </Card>

            <View style={{ gap: space.sm }} testID="membership-active-requests">
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                <T v="h3">Active Tez requests{openReqs.length ? ` · ${openReqs.length}` : ""}</T>
                <Button small variant="ghost" title="All requests" onPress={() => router.push("/te-requests")} testID="membership-all-requests" />
              </View>
              {reqs === null ? <Loading /> : !openReqs.length ? (
                <Card style={{ alignItems: "center", gap: 4, paddingVertical: space.xl }}>
                  <Icon name="inbox" size={22} color={colors.muted} />
                  <T weight="semibold">Nothing in progress</T>
                  <T v="small" color={colors.muted} style={{ textAlign: "center" }}>When you ask Tez for something, it shows up here with its status.</T>
                </Card>
              ) : openReqs.map((r) => {
                const st = requestStatus(r.status, r.status_label);
                const tone = st.tone === "muted" ? colors.muted : st.tone === "danger" ? colors.error : (colors as any)[st.tone];
                return (
                  <Card key={r.request_id} testID={`tez-active-${r.request_id}`} onPress={() => router.push(`/te-requests?id=${r.request_id}` as any)} style={{ padding: 0, overflow: "hidden", flexDirection: "row" }}>
                    <View style={{ width: 4, backgroundColor: tone }} />
                    <View style={{ flex: 1, padding: space.md, gap: 6 }}>
                      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
                        <T v="h3" style={{ flex: 1 }} numberOfLines={1}>{prettyCategory(r.subcategory || r.category)}</T>
                        <View style={{ paddingHorizontal: 10, paddingVertical: 4, borderRadius: radius.pill, backgroundColor: st.group === "action" ? colors.warningSoft : colors.surfaceTertiary }}>
                          <T v="caption" weight="bold" color={tone} numberOfLines={1}>{st.label}</T>
                        </View>
                      </View>
                      <T v="small" color={colors.muted} numberOfLines={2}>{friendlyDescription(r.description)}</T>
                      {r.status_label && r.status_label !== st.label ? <T v="caption" color={colors.muted} numberOfLines={1}>{r.status_label}</T> : null}
                    </View>
                  </Card>
                );
              })}
            </View>

            <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm, justifyContent: "center", paddingTop: space.sm }} testID="membership-settled-line">
              <Icon name="badge-check" size={15} color={colors.brandPrimary} />
              <T v="small" color={colors.muted}>{m.plan_name} · autopay on · renews {fmtDate(m.end_date, { day: "numeric", month: "short" })}</T>
            </View>
            <Button testID="membership-cancel-autopay-button" small variant="ghost" title="Cancel autopay" loading={cancelling} onPress={cancelAutopay} />
          </>
        ) : m ? (
          <>
            <Card tone="sage" testID="membership-dashboard-card" style={{ borderRadius: radius.lg, padding: space.xl, gap: space.md }}>
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                <T v="label" color={colors.brandPrimary}>YOUR MEMBERSHIP</T>
                <Badge status={m.status} testID="membership-status-badge" />
              </View>
              <T v="h1" testID="membership-plan-name">{m.plan_name}</T>
              <Row label="Member since" value={fmtDate(m.start_date, { day: "numeric", month: "short", year: "numeric" })} />
              <Row label={m.autopay?.status === "active" ? "Next renewal" : "Valid until"} value={fmtDate(m.end_date, { day: "numeric", month: "short", year: "numeric" })} testID="membership-end-date" />
              {m.autopay ? (
                <Row label="Autopay" value={m.autopay.status === "active" ? `On · ${money(m.autopay.amount)}/month` : m.autopay.status === "halted" ? "Payment failed" : "Off"} testID="membership-autopay-status" />
              ) : null}
              {m.visits_total > 0 ? <Row label="Included visits left" value={`${m.visits_remaining} of ${m.visits_total}`} testID="membership-visits-remaining" /> : null}
              {["active", "halted"].includes(m.autopay?.status) ? (
                <Button testID="membership-cancel-autopay-button" variant="ghost" title="Cancel autopay" loading={cancelling} onPress={cancelAutopay} />
              ) : (
                <Button testID="membership-renew-button" variant="outline" title="Renew membership" onPress={join} />
              )}
            </Card>
            <Card tone="brand" testID="membership-tez-card" onPress={() => router.push("/tez")} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <Icon name="message-circle" size={22} color={colors.onBrand} />
              <View style={{ flex: 1 }}>
                <T v="h3" color={colors.onBrand}>Chat with Tez</T>
                <T v="small" color={colors.onBrand} style={{ opacity: 0.85 }}>Your AI home agent, with a person on WhatsApp when you need one.</T>
              </View>
              <Icon name="chevron-right" size={20} color={colors.onBrand} />
            </Card>
            <View style={{ flexDirection: "row", gap: space.md }}>
              <Card testID="membership-my-home-card" onPress={() => router.push("/my-home")} style={{ flex: 1, gap: space.xs }}>
                <Icon name="house" size={22} color={colors.brandPrimary} />
                <T v="h3">My Home</T>
                <T v="caption" color={colors.muted}>Profile, floor plan, care calendar</T>
              </Card>
              <Card testID="membership-customise-card" onPress={() => router.push("/customize-plan" as any)} style={{ flex: 1, gap: space.xs }}>
                <Icon name="sliders-horizontal" size={22} color={colors.brandPrimary} />
                <T v="h3">Customise plan</T>
                <T v="caption" color={colors.muted}>Match units and visits to your home</T>
              </Card>
            </View>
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
                ...(all.some((p: any) => Number(p.free_addons_per_month) > 0) ? [["sparkles", "Free add-ons every month", "Pick an add-on on us with your bookings."]] : []),
                ["message-circle", "Tez, your home assistant", "Ask about bookings, plans and your home any time."],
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
