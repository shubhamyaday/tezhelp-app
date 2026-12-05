import React, { useCallback, useEffect, useRef, useState } from "react";
import { ScrollView, View } from "react-native";
import { Redirect, useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";

import PriceBreakup from "@/src/components/PriceBreakup";
import { useFeatures } from "@/src/features";
import { api, money, newKey, unitName } from "@/src/api";
import { useAuth } from "@/src/auth";
import { space, useTheme } from "@/src/theme";
import { usePayment } from "@/src/usePayment";
import PlanCard from "@/src/components/PlanCard";
import { Badge, Button, Card, Chip, Empty, ErrorView, Footer, Header, Icon, Input, Loading, Row, T, toast } from "@/src/ui";

// Premium / Gold selection and checkout. Prices, benefits, visits and terms all come from the plan the admin published.
export default function ChooseMembership() {
  const fx = useFeatures();
  const { colors } = useTheme();
  const router = useRouter();
  const { plan: planParam, units: unitsParam, freq: freqParam } = useLocalSearchParams<{ plan?: string; units?: string; freq?: string }>();
  const { user, ready, isMember, refresh } = useAuth();
  const { pay, element } = usePayment();
  const [plans, setPlans] = useState<any[] | null>(null);
  const [homes, setHomes] = useState<any[]>([]);
  const [error, setError] = useState("");
  const [pick, setPick] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [view, setView] = useState<"plans" | "compare">("plans");
  const [fit, setFit] = useState<Record<string, { units: number; freq: string }>>({});   // per service: units and how often, fitted to the home
  const [fitQuote, setFitQuote] = useState<any>(null);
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

  const startPick = (p: any) => {
    idem.current = newKey();
    const home = homes[0]?.bathrooms ? Number(homes[0].bathrooms) : 0;
    const init: Record<string, { units: number; freq: string }> = {};
    (p.customizable_units || []).forEach((u: any) => {
      const want = p.build_your_own ? 0 : u.kind === "bathrooms" ? (Number(unitsParam) || home || u.covered_units) : u.covered_units;
      init[u.service_id] = { units: Math.max(u.covered_units, Math.min(want, u.max_units)), freq: freqParam || "monthly" };
    });
    setFit(init);
    setFitQuote(null);
    setPick(p);
  };
  useEffect(() => {
    const p = plans?.find((x: any) => x.id === planParam);
    if (p && (p.home?.tier || p.build_your_own) && !isMember && !pick) startPick(p);
  }, [plans, planParam, homes.length]); // eslint-disable-line react-hooks/exhaustive-deps

  // what we send: only the services where the customer asked for more than the plan already covers
  const extrasBody = (p: any) => (p?.customizable_units || []).flatMap((u: any) => {
    const f = fit[u.service_id];
    return f && f.units > 0 && (f.units > u.covered_units || f.freq !== "monthly") ? [{ service_id: u.service_id, units: f.units, frequency: f.freq }] : [];
  });
  useEffect(() => {
    if (!pick) return;
    const extras = extrasBody(pick);
    if (!extras.length) { setFitQuote(null); return; }
    let live = true;
    api("/memberships/quote", { auth: false, body: { plan_id: pick.id, extras } }).then((q) => { if (live) setFitQuote(q); }).catch(() => { if (live) setFitQuote(null); });
    return () => { live = false; };
  }, [pick, fit]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!ready) return <Loading />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: "/membership/choose" } }} />;
  if (error) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title="Choose your membership" /><ErrorView message={error} onRetry={load} /></View>;
  if (!plans) return <Loading />;
  if (!plans.length) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title="Choose your membership" /><Empty icon="sparkles" title="Memberships are coming soon" text="Check back shortly." /></View>;

  const best = [...plans].sort((x: any, y: any) => (y.quote?.due_today || 0) - (x.quote?.due_today || 0))[0];
  const hasHome = homes.length > 0;
  const needsAddress = !hasHome;
  const addressOk = !needsAddress || (a.flat.trim() && a.society.trim() && a.locality.trim() && a.pincode.trim().length >= 4);
  const buy = async () => {
    setBusy(true);
    try {
      const r = await api("/memberships/purchase", { body: { plan_id: pick.id, config: null, extras: extrasBody(pick), household_id: null, idempotency_key: idem.current,
        address: needsAddress ? { ...a, bathrooms: Math.max(1, Number(a.bathrooms) || 1) } : null } });
      if (r.payment) {
        const out = await pay(r.payment);
        if (out.status !== "paid") { if (out.status === "failed") toast(out.reason || "Payment failed. Please try again.", "error"); return; }
      }
      await refresh();
      toast("Welcome to TezHelp");
      router.replace((fx.home_profile ? "/home-setup" : "/membership/included") as any);
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  if (pick) {
    const q = fitQuote || pick.quote;
    return (
      <View style={{ flex: 1, backgroundColor: colors.surface }}>
        <Header title="Confirm & pay" />
        <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.lg, gap: space.lg }}>
          <Card tone="sage" style={{ gap: space.xs }} testID="choose-summary">
            <T v="label" color={colors.brandPrimary}>{pick.name.toUpperCase()}</T>
            {pick.build_your_own && !fitQuote ? <T v="h3" color={colors.brandPrimary}>Choose your services below to see your price</T> : <T v="display" color={colors.brandPrimary}>{money(q.due_today)}<T v="h3" color={colors.muted}> / {pick.billing_label || "month"}</T></T>}
            <Row label="Renews" value={q.billing === "monthly" ? "Every month, automatically" : `Every ${q.commitment_months} months`} />
          </Card>
          {q.breakup && !(pick.build_your_own && !fitQuote) ? <Card testID="choose-breakup"><PriceBreakup b={q.breakup} title="Price breakup" totalLabel="Pay today" zeroLabel="Pay today" /></Card> : <Row label="Includes GST" value={money(q.gst)} />}
          {(pick.customizable_units || []).length ? (
            <Card style={{ gap: space.md }} testID="choose-fit">
              <T v="h3">Fit it to your home</T>
              <T v="small" color={colors.muted}>{pick.build_your_own ? "Pick the services you want, how many bathrooms or rooms, and how often. Your plan price is the total of your choices, with member rates. Nothing is charged separately." : null}{pick.build_your_own ? null : `${pick.name} covers `}{pick.build_your_own ? null : (pick.customizable_units || []).map((u: any) => `${u.covered_units} ${unitName(u.unit_label)}${u.covered_units === 1 ? "" : "s"}`).join(" and ")}{pick.build_your_own ? null : ". Add the rest of your home at member rates. It is all collected in one payment."}</T>
              {(pick.customizable_units || []).map((u: any) => {
                const f = fit[u.service_id] || { units: u.covered_units, freq: "monthly" };
                const set = (patch: any) => setFit({ ...fit, [u.service_id]: { ...f, ...patch } });
                return (
                  <View key={u.service_id} style={{ gap: space.sm }}>
                    <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
                      <T weight="semibold" style={{ flex: 1 }}>{u.name}{f.units > 0 || !pick.build_your_own ? ` · ${f.units} ${unitName(u.unit_label)}${f.units === 1 ? "" : "s"}` : " · not included"}</T>
                      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
                        <Button small variant="outline" title="−" disabled={f.units <= u.covered_units} onPress={() => set({ units: f.units - 1 })} testID={`fit-minus-${u.service_id}`} />
                        <T v="h3">{f.units}</T>
                        <Button small variant="outline" title="+" disabled={f.units >= u.max_units} onPress={() => set({ units: f.units + 1 })} testID={`fit-plus-${u.service_id}`} />
                      </View>
                    </View>
                    <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
                      {(pick.extras_frequencies || []).map((fr: any) => <Chip key={fr.key} label={fr.label} selected={f.freq === fr.key} onPress={() => set({ freq: fr.key })} testID={`fit-freq-${u.service_id}-${fr.key}`} />)}
                    </View>
                  </View>
                );
              })}
              {fitQuote ? (
                <View style={{ gap: 4 }}>
                  {fitQuote.lines.map((l: any) => <Row key={l.name} label={l.name} value={money(l.amount_incl_gst ?? l.amount)} />)}
                  {fitQuote.extras_savings > 0 ? <T v="small" weight="semibold" color={colors.success} testID="fit-savings">You save {money(Math.round(fitQuote.extras_savings * (1 + (fitQuote.gst_rate || 0) / 100) * 100) / 100)} here with member price{(fitQuote.breakup?.discounts || []).some((d: any) => d.key === "frequency") ? " and the visit-frequency discount" : ""}</T> : null}
                  <T v="caption" color={colors.muted}>These are added to the price breakup below. The same amount is collected each month by autopay.</T>
                </View>
              ) : null}
            </Card>
          ) : null}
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
            <Button title={pick.build_your_own && !fitQuote ? "Choose a service" : `Pay ${money(q.due_today)}`} style={{ flex: 2 }} disabled={!addressOk || isMember || (pick.build_your_own && !fitQuote)} loading={busy} onPress={buy} testID="choose-pay" />
          </View>
        </Footer>
        {element}
      </View>
    );
  }

  const choose = (p: any) => {
    if (!p.home?.tier && !p.build_your_own) return router.push(`/membership/${p.id}` as any);
    startPick(p);
  };
  const visitsOf = (p: any) => (p.quote?.entitlements || []).reduce((a: number, e: any) => a + (e.visits_total || 0), 0);
  const months = (p: any) => Math.max(1, Math.round((p.duration_days || 30) / 30));
  const perMonth = (p: any) => Math.round((visitsOf(p) / months(p)) * 10) / 10;
  const tierLabel = (p: any) => (p.home?.tier ? p.home.tier[0].toUpperCase() + p.home.tier.slice(1) : "");
  const hasInspection = (p: any) => !!p.home?.inspection?.included;
  const allBenefits: string[] = Array.from(new Set(plans.flatMap((p: any) => p.benefits || [])));
  const allServices: { id: string; name: string }[] = [];
  plans.forEach((p: any) => (p.quote?.entitlements || []).forEach((e: any) => { if (!allServices.some((x) => x.id === e.service_id)) allServices.push({ id: e.service_id, name: e.name }); }));
  const COL = 132;
  const LABEL = 104;

  const cell = (children: React.ReactNode, key: string, strong = false, w = COL) => (
    <View key={key} style={{ width: w, paddingVertical: space.sm, paddingHorizontal: space.sm, justifyContent: "center", alignItems: w === COL ? "center" : "flex-start" }}>{children}</View>
  );
  const row = (label: string, render: (p: any) => React.ReactNode, id: string) => (
    <View key={id} testID={`compare-row-${id}`} style={{ flexDirection: "row", borderTopWidth: 1, borderTopColor: colors.border }}>
      {cell(<T v="caption" color={colors.muted}>{label}</T>, "l", false, LABEL)}
      {plans.map((p: any) => cell(render(p), p.id))}
    </View>
  );
  const yes = (on: boolean) => on ? <Icon name="check" size={18} color={colors.brandPrimary} /> : <T v="small" color={colors.muted}>—</T>;

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="Choose your membership" />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg }}>
        {isMember ? <Card tone="sage"><T v="small">You already have a membership. See what is included and book your visits.</T><Button small title="My membership" onPress={() => router.replace("/membership/included")} /></Card> : null}
        <View style={{ gap: 2 }}>
          <T v="h2">{plans.length === 1 ? "Your membership option" : "Choose your plan"}</T>
          <T v="small" color={colors.muted}>Prices include GST. Pick a plan to review and pay. Nothing starts until payment is confirmed.</T>
        </View>
        {plans.length > 1 ? (
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Chip label="Plans" selected={view === "plans"} onPress={() => setView("plans")} testID="choose-view-plans" />
            <Chip label="Compare side by side" selected={view === "compare"} onPress={() => setView("compare")} testID="choose-view-compare" />
          </View>
        ) : null}

        {view === "plans" ? plans.map((p: any) => (
          <PlanCard key={p.id} plan={p} isMember={isMember} featured={plans.length > 1 && p.id === best?.id} onChoose={() => choose(p)} />
        )) : (
          <Card style={{ padding: 0, overflow: "hidden" }} testID="choose-compare">
            <ScrollView horizontal showsHorizontalScrollIndicator>
              <View>
                <View style={{ flexDirection: "row" }}>
                  {cell(<View />, "h", false, LABEL)}
                  {plans.map((p: any) => cell(<View style={{ alignItems: "center", gap: 2 }}><T v="h3" style={{ textAlign: "center" }}>{p.name}</T>{tierLabel(p) ? <Badge label={tierLabel(p)} /> : null}</View>, p.id))}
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
