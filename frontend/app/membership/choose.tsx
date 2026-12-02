import React, { useCallback, useRef, useState } from "react";
import { ScrollView, View } from "react-native";
import { Redirect, useFocusEffect, useRouter } from "expo-router";

import { api, money, newKey } from "@/src/api";
import { useAuth } from "@/src/auth";
import { space, useTheme } from "@/src/theme";
import { usePayment } from "@/src/usePayment";
import { Button, Card, Chip, Empty, ErrorView, Footer, Header, Icon, Input, Loading, Row, T, toast } from "@/src/ui";

// Premium / Gold selection and checkout. Prices, benefits, visits and terms all come from the plan the admin published.
export default function ChooseMembership() {
  const { colors } = useTheme();
  const router = useRouter();
  const { user, ready, isMember, refresh } = useAuth();
  const { pay, element } = usePayment();
  const [plans, setPlans] = useState<any[] | null>(null);
  const [homes, setHomes] = useState<any[]>([]);
  const [error, setError] = useState("");
  const [pick, setPick] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [view, setView] = useState<"plans" | "compare">("plans");
  const [a, setA] = useState({ name: "", flat: "", society: "", locality: "", city: "Gurugram", pincode: "", bathrooms: "1" });
  const idem = useRef(newKey());

  const load = useCallback(async () => {
    try {
      const all = await api("/catalog/plans", { auth: false });
      setPlans(all);
      if (user) setHomes(await api("/home/households").catch(() => []));
    } catch (e: any) { setError(e.message); }
  }, [user]);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  if (!ready) return <Loading />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: "/membership/choose" } }} />;
  if (error) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title="Choose your membership" /><ErrorView message={error} onRetry={load} /></View>;
  if (!plans) return <Loading />;
  if (!plans.length) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title="Choose your membership" /><Empty icon="sparkles" title="Memberships are coming soon" text="Check back shortly." /></View>;

  const hasHome = homes.length > 0;
  const needsAddress = !hasHome;
  const addressOk = !needsAddress || (a.flat.trim() && a.society.trim() && a.locality.trim() && a.pincode.trim().length >= 4);
  const buy = async () => {
    setBusy(true);
    try {
      const r = await api("/memberships/purchase", { body: { plan_id: pick.id, config: null, household_id: null, idempotency_key: idem.current,
        address: needsAddress ? { ...a, bathrooms: Math.max(1, Number(a.bathrooms) || 1) } : null } });
      if (r.payment) {
        const out = await pay(r.payment);
        if (out.status !== "paid") { if (out.status === "failed") toast(out.reason || "Payment failed. Please try again.", "error"); return; }
      }
      await refresh();
      toast("Welcome to TezHelp");
      router.replace("/home-setup");
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  if (pick) {
    const q = pick.quote;
    return (
      <View style={{ flex: 1, backgroundColor: colors.surface }}>
        <Header title="Confirm & pay" />
        <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.lg, gap: space.lg }}>
          <Card tone="sage" style={{ gap: space.xs }} testID="choose-summary">
            <T v="label" color={colors.brandPrimary}>{pick.name.toUpperCase()}</T>
            <T v="display" color={colors.brandPrimary}>{money(q.due_today)}<T v="h3" color={colors.muted}> / {pick.billing_label || "month"}</T></T>
            <Row label="Includes GST" value={money(q.gst)} />
            <Row label="Renews" value={q.billing === "monthly" ? "Every month, automatically" : `Every ${q.commitment_months} months`} />
          </Card>
          <Card style={{ gap: space.sm }}>
            <T v="h3">Your account</T>
            <T v="small">{user.name} · {user.mobile}</T>
          </Card>
          {needsAddress ? (
            <Card style={{ gap: space.md }} testID="choose-address">
              <T v="h3">Your home address</T>
              <Input label="Household name" value={a.name} onChangeText={(v) => setA({ ...a, name: v })} placeholder="e.g. Sharma Residence" />
              <Input label="Flat / house number" value={a.flat} onChangeText={(v) => setA({ ...a, flat: v })} testID="choose-flat" />
              <Input label="Apartment / society" value={a.society} onChangeText={(v) => setA({ ...a, society: v })} testID="choose-society" />
              <Input label="Locality" value={a.locality} onChangeText={(v) => setA({ ...a, locality: v })} testID="choose-locality" />
              <Input label="PIN code" value={a.pincode} keyboardType="number-pad" onChangeText={(v) => setA({ ...a, pincode: v })} testID="choose-pincode" />
              <Input label="Number of bathrooms" value={a.bathrooms} keyboardType="number-pad" onChangeText={(v) => setA({ ...a, bathrooms: v.replace(/\D/g, "") })} />
            </Card>
          ) : <Card><T v="small">Your membership will be linked to your saved home: {homes[0].name || "Home"}. We never create a second household.</T></Card>}
          {pick.terms ? <Card style={{ gap: space.xs }}><T v="h3">Cancellation & renewal</T><T v="small" color={colors.muted}>{pick.terms}</T></Card> : null}
          <T v="caption" color={colors.muted}>Your membership starts only after your payment is confirmed by our payment partner.</T>
        </ScrollView>
        <Footer>
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Button variant="secondary" title="Back" style={{ flex: 1 }} onPress={() => setPick(null)} />
            <Button title={`Pay ${money(q.due_today)}`} style={{ flex: 2 }} disabled={!addressOk || isMember} loading={busy} onPress={buy} testID="choose-pay" />
          </View>
        </Footer>
        {element}
      </View>
    );
  }

  const choose = (p: any) => {
    if (!p.home?.tier) return router.push(`/membership/${p.id}` as any);
    idem.current = newKey();
    setPick(p);
  };
  const visitsOf = (p: any) => (p.quote?.entitlements || []).reduce((a: number, e: any) => a + (e.visits_total || 0), 0);
  const months = (p: any) => Math.max(1, Math.round((p.duration_days || 30) / 30));
  const perMonth = (p: any) => Math.round((visitsOf(p) / months(p)) * 10) / 10;
  const gold = (p: any) => p.home?.tier === "gold";
  const TierPill = ({ p }: { p: any }) => (
    <View style={{ paddingHorizontal: space.md, paddingVertical: 4, borderRadius: 999, backgroundColor: gold(p) ? colors.warning : colors.surfaceTertiary, flexShrink: 0 }}>
      <T v="caption" weight="bold" color={gold(p) ? colors.onBrand : colors.brandPrimary}>{gold(p) ? "★ GOLD" : tierLabel(p).toUpperCase()}</T>
    </View>
  );
  const tierLabel = (p: any) => (p.home?.tier ? p.home.tier[0].toUpperCase() + p.home.tier.slice(1) : "");
  const hasInspection = (p: any) => !!p.home?.inspection?.included;
  const allBenefits: string[] = Array.from(new Set(plans.flatMap((p: any) => p.benefits || [])));
  const allServices: { id: string; name: string }[] = [];
  plans.forEach((p: any) => (p.quote?.entitlements || []).forEach((e: any) => { if (!allServices.some((x) => x.id === e.service_id)) allServices.push({ id: e.service_id, name: e.name }); }));
  const COL = 132;
  const LABEL = 104;

  const cell = (children: React.ReactNode, key: string, strong = false, w = COL) => (
    <View key={key} style={{ width: w, overflow: "hidden", paddingVertical: space.sm, paddingHorizontal: space.sm, justifyContent: "center", alignItems: w === COL ? "center" : "flex-start" }}>{children}</View>
  );
  const row = (label: string, render: (p: any) => React.ReactNode, id: string) => (
    <View key={id} testID={`compare-row-${id}`} style={{ flexDirection: "row", borderTopWidth: 1, borderTopColor: colors.border }}>
      {cell(<T v="caption" color={colors.muted} style={{ flexShrink: 1 }}>{label}</T>, "l", false, LABEL)}
      {plans.map((p: any) => cell(render(p), p.id))}
    </View>
  );
  const yes = (on: boolean) => on ? <Icon name="check" size={18} color={colors.brandPrimary} /> : <T v="small" color={colors.muted}>—</T>;

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="Choose your membership" />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg }}>
        {isMember ? <Card tone="sage"><T v="small">You already have a membership. Open My Home to manage it.</T><Button small title="My Home" onPress={() => router.replace("/my-home")} /></Card> : null}
        <View style={{ gap: 2 }}>
          <T v="h2">{plans.length === 1 ? "Your membership option" : `${plans.length} ways to care for your home`}</T>
          <T v="small" color={colors.muted}>Prices include GST. Pick a plan to review and pay. Nothing starts until payment is confirmed.</T>
        </View>
        {plans.length > 1 ? (
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Chip label="Plans" selected={view === "plans"} onPress={() => setView("plans")} testID="choose-view-plans" />
            <Chip label="Compare side by side" selected={view === "compare"} onPress={() => setView("compare")} testID="choose-view-compare" />
          </View>
        ) : null}

        {view === "plans" ? plans.map((p: any) => {
          const ents = p.quote?.entitlements || [];
          const key = p.home?.tier || p.id;
          return (
            <Card key={p.id} style={{ gap: space.md, overflow: "hidden", ...(gold(p) ? { borderWidth: 2, borderColor: colors.warning, backgroundColor: colors.warningSoft } : {}) }} testID={`plan-${key}`}>
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.sm }}>
                <T v="h2" style={{ flex: 1, flexShrink: 1 }}>{p.name}</T>
                {tierLabel(p) ? <TierPill p={p} /> : null}
              </View>
              {p.headline ? <T v="small" color={colors.muted}>{p.headline}</T> : null}
              <View>
                <T v="display" color={gold(p) ? colors.warning : colors.brandPrimary}>{money(p.quote.due_today)}<T v="h3" color={colors.muted}> / {p.billing_label || "month"}</T></T>
                <T v="caption" color={colors.muted}>{p.quote.billing === "monthly" ? "Billed monthly, cancel as per terms" : `Billed every ${p.quote.commitment_months || 1} month(s)`} · incl. GST</T>
              </View>
              {ents.length ? (
                <View style={{ gap: 6 }}>
                  <T v="label" color={colors.onSurfaceTertiary}>INCLUDED VISITS · {perMonth(p)} per month</T>
                  {ents.map((e: any) => (
                    <View key={e.service_id} style={{ flexDirection: "row", justifyContent: "space-between", paddingVertical: 4, borderBottomWidth: 1, borderBottomColor: colors.border }}>
                      <T v="small" style={{ flex: 1 }}>{e.name}</T>
                      <T v="small" weight="semibold">{e.visits_total} visit{e.visits_total === 1 ? "" : "s"}</T>
                    </View>
                  ))}
                </View>
              ) : null}
              {(p.benefits || []).length || hasInspection(p) || p.home?.tier ? (
                <View style={{ gap: 6 }}>
                  <T v="label" color={colors.onSurfaceTertiary}>WHAT YOU GET</T>
                  {hasInspection(p) ? <View style={{ flexDirection: "row", alignItems: "flex-start", gap: space.sm, width: "100%" }}><Icon name="check" size={16} color={gold(p) ? colors.warning : colors.brandPrimary} style={{ marginTop: 2 }} /><T v="small" style={{ flex: 1, flexShrink: 1, minWidth: 0 }}>One-time home inspection by a TezHelp Home Specialist</T></View> : null}
                  {p.home?.tier ? <View style={{ flexDirection: "row", alignItems: "flex-start", gap: space.sm, width: "100%" }}><Icon name="check" size={16} color={gold(p) ? colors.warning : colors.brandPrimary} style={{ marginTop: 2 }} /><T v="small" style={{ flex: 1, flexShrink: 1, minWidth: 0 }}>{p.home.setup_method === "assisted" ? "A TezHelp specialist helps set up your home profile" : "Guided self-setup of your home profile"}</T></View> : null}
                  {(p.benefits || []).map((b: string) => <View key={b} style={{ flexDirection: "row", gap: space.sm }}><Icon name="check" size={16} color={colors.brandPrimary} /><T v="small" style={{ flex: 1 }}>{b}</T></View>)}
                </View>
              ) : null}
              {p.description && !/^draft:/i.test(p.description) ? <T v="small" color={colors.muted}>{p.description}</T> : null}
              <Button title={isMember ? "Already a member" : `Choose ${p.name}`} disabled={isMember} onPress={() => choose(p)} testID={`join-${key}`} />
            </Card>
          );
        }) : (
          <Card style={{ padding: 0, overflow: "hidden" }} testID="choose-compare">
            <ScrollView horizontal showsHorizontalScrollIndicator>
              <View>
                <View style={{ flexDirection: "row" }}>
                  {cell(<View />, "h", false, LABEL)}
                  {plans.map((p: any) => cell(<View style={{ alignItems: "center", gap: 2 }}><T v="h3" style={{ textAlign: "center" }}>{p.name}</T>{tierLabel(p) ? <TierPill p={p} /> : null}</View>, p.id))}
                </View>
                {row("Price", (p) => <View style={{ alignItems: "center" }}><T v="h3" color={colors.brandPrimary}>{money(p.quote.due_today)}</T><T v="caption" color={colors.muted}>/ {p.billing_label || "month"}</T></View>, "price")}
                {row("Visits / month", (p) => <T v="h3">{perMonth(p)}</T>, "visits")}
                {row("Billing", (p) => <T v="small" style={{ textAlign: "center" }}>{p.quote.billing === "monthly" ? "Monthly" : "Upfront"}</T>, "billing")}
                {row("Commitment", (p) => <T v="small">{p.commitment_months || 1} mo</T>, "commit")}
                {allServices.map((sv) => row(sv.name, (p) => {
                  const e = (p.quote?.entitlements || []).find((x: any) => x.service_id === sv.id);
                  return e ? <T v="small" weight="semibold">{e.visits_total}×</T> : <T v="small" color={colors.muted}>—</T>;
                }, `svc-${sv.id}`))}
                {row("Home inspection", (p) => yes(hasInspection(p)), "inspection")}
                {row("Home setup", (p) => <T v="small" style={{ textAlign: "center" }}>{p.home?.tier ? (p.home.setup_method === "assisted" ? "We help" : "Self-guided") : "—"}</T>, "setup")}
                {row("Cancel up to", (p) => <T v="small">{p.cancel_cutoff_hours ?? 4} hrs before</T>, "cancel")}
                {allBenefits.map((b, i) => row(b, (p) => yes((p.benefits || []).includes(b)), `ben-${i}`))}
                <View style={{ flexDirection: "row", borderTopWidth: 1, borderTopColor: colors.border }}>
                  {cell(<View />, "f", false, LABEL)}
                  {plans.map((p: any) => cell(<Button small title="Choose" disabled={isMember} onPress={() => choose(p)} testID={`compare-choose-${p.home?.tier || p.id}`} />, p.id))}
                </View>
              </View>
            </ScrollView>
          </Card>
        )}
      </ScrollView>
    </View>
  );
}
