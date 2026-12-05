import React, { useEffect, useMemo, useRef, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { Redirect, useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";

import { api, money, newKey, withGst } from "@/src/api";
import { useAuth } from "@/src/auth";
import { Household, HouseholdForm, HouseholdOption } from "@/src/components/Household";
import PriceBreakup from "@/src/components/PriceBreakup";
import { space, useTheme } from "@/src/theme";
import { usePayment } from "@/src/usePayment";
import { Button, Card, Chip, ErrorView, Footer, Header, Icon, Loading, Mascot, Row, Sheet, T, toast } from "@/src/ui";

type Item = { service_id: string; units: number; frequency: string };

// Predefined plan checkout (planId) and custom membership builder (planId = "custom"). Prices always come from /memberships/quote.
export default function MembershipCheckout() {
  const { colors } = useTheme();
  const router = useRouter();
  const { planId, svc, units: unitsParam, freq } = useLocalSearchParams<{ planId: string; svc?: string; units?: string; freq?: string }>();
  const custom = planId === "custom";
  const { user, ready, membership, refresh } = useAuth();
  const { pay, element } = usePayment();
  const [plan, setPlan] = useState<any>(null);
  const [rules, setRules] = useState<any>(null);
  const [items, setItems] = useState<Item[]>([]);
  const [commit, setCommit] = useState(1);
  const [billing, setBilling] = useState("monthly");
  const [products, setProducts] = useState<string[]>([]);
  const [customize, setCustomize] = useState(false);
  const [quote, setQuote] = useState<any>(null);
  const [households, setHouseholds] = useState<Household[] | null>(null);
  const [hid, setHid] = useState("");
  const [step, setStep] = useState<"configure" | "review">(custom ? "configure" : "review");
  const [addOpen, setAddOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const idem = useRef(newKey());
  const renewal = !!membership && (custom ? !membership.plan_id : membership.plan_id === planId);

  useEffect(() => {
    if (!user) return;
    (async () => {
      try {
        const [b, h] = await Promise.all([api("/memberships/builder", { auth: false }), api("/households")]);
        setRules(b);
        setHouseholds(h);
        const pre = h.find((x: Household) => x.id === membership?.household_id) || h[0];
        if (pre) setHid(pre.id);
        if (!custom) {
          const p = (await api("/catalog/plans", { auth: false })).find((x: any) => x.id === planId);
          if (!p) throw new Error("This plan is no longer available.");
          setPlan(p);
          setItems((p.items || []).map((i: any) => ({ service_id: i.service_id, units: i.units || 1, frequency: (b.frequencies.find((f: any) => f.visits_per_month === i.visits_per_month) || b.frequencies[0]).key })));
          setCommit(p.commitment_months || 1);
          setBilling(p.billing || "monthly");
        } else if (b.services[0]) {
          // "Cover my whole home" links here with the service, number of units and frequency already chosen
          const pick = b.services.find((x: any) => x.id === svc) || b.services[0];
          const n = Math.max(1, Math.min(Number(unitsParam) || 1, Number(pick.max_units) || b.max_units || 6));
          const f = b.frequencies.find((x: any) => x.key === freq) || b.frequencies[0];
          setItems([{ service_id: pick.id, units: n, frequency: f.key }]);
          setCommit(b.commitments[0].months);
          setBilling(b.billing[0]);
        }
      } catch (e: any) { setError(e.message); }
    })();
  }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const config = useMemo(() => ({ items, commitment_months: commit, billing: commit > 1 ? billing : "monthly", product_ids: products }), [items, commit, billing, products]);
  const useConfig = custom || customize;

  useEffect(() => {
    setQuote(null);
    setError("");
    if (!rules) return;
    if (useConfig && !items.length) return setError("Choose at least one service.");
    const t = setTimeout(() => {
      api("/memberships/quote", { auth: false, body: { plan_id: custom ? null : planId, config: useConfig ? config : null } }).then(setQuote).catch((e) => setError(e.message));
    }, 250);
    return () => clearTimeout(t);
  }, [rules, config, useConfig]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!ready) return <Loading />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: `/membership/${planId}` } }} />;

  const setItem = (sid: string, patch: Partial<Item>) => setItems((p) => p.map((i) => (i.service_id === sid ? { ...i, ...patch } : i)));
  const toggleService = (sid: string) => setItems((p) => (p.some((i) => i.service_id === sid) ? p.filter((i) => i.service_id !== sid) : [...p, { service_id: sid, units: 1, frequency: rules.frequencies[0].key }]));

  const purchase = async () => {
    setBusy(true);
    setError("");
    try {
      const r = await api("/memberships/purchase", { body: { plan_id: custom ? null : planId, config: useConfig ? config : null, household_id: hid, idempotency_key: idem.current } });
      if (r.payment) {
        const out = await pay(r.payment);
        if (out.status !== "paid") {
          if (out.status === "failed") setError(out.reason || "Payment failed. Please try again.");
          return;
        }
      }
      await refresh();
      toast(renewal ? "Membership renewed" : "Welcome! Your membership is active");
      router.replace("/(tabs)/membership");
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };

  const plist = plan?.products || rules?.products || [];
  const editor = (
    <View style={{ gap: space.lg }}>
      {rules?.services.map((s: any) => {
        const it = items.find((i) => i.service_id === s.id);
        return (
          <Card key={s.id} testID={`builder-service-${s.id}`} style={{ gap: space.md, borderColor: it ? colors.brandPrimary : colors.border }}>
            <Pressable onPress={() => toggleService(s.id)} testID={`builder-toggle-${s.id}`} style={{ flexDirection: "row", alignItems: "center", gap: space.md, minHeight: 44 }}>
              <Icon name={it ? "circle-check" : "plus"} size={22} color={colors.brandPrimary} />
              <View style={{ flex: 1 }}>
                <T v="h3">{s.name}</T>
                <T v="caption" color={colors.muted}>{money(withGst(s))} per {s.unit_label || "unit"} incl. GST</T>
              </View>
            </Pressable>
            {it ? (
              <>
                <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
                  <T v="small" style={{ flex: 1 }}>{s.unit_label || "Units"}(s) per visit</T>
                  <Button small variant="secondary" title="−" disabled={it.units <= (s.min_units || 1)} onPress={() => setItem(s.id, { units: it.units - 1 })} testID={`builder-units-minus-${s.id}`} />
                  <T v="h3" testID={`builder-units-${s.id}`}>{it.units}</T>
                  <Button small variant="secondary" title="+" disabled={it.units >= (s.max_units || rules.max_units)} onPress={() => setItem(s.id, { units: it.units + 1 })} testID={`builder-units-plus-${s.id}`} />
                </View>
                <T v="label" color={colors.muted}>HOW OFTEN</T>
                <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
                  {rules.frequencies.map((f: any) => <Chip key={f.key} label={f.label} selected={it.frequency === f.key} onPress={() => setItem(s.id, { frequency: f.key })} testID={`builder-freq-${s.id}-${f.key}`} />)}
                </ScrollView>
              </>
            ) : null}
          </Card>
        );
      })}
      <T v="label" color={colors.muted}>COMMITMENT</T>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        {(plan?.commitments || rules?.commitments || []).map((c: any) => <Chip key={c.months} label={`${c.label}${c.discount_pct ? ` · ${c.discount_pct}% off` : ""}`} selected={commit === c.months} onPress={() => setCommit(c.months)} testID={`builder-commit-${c.months}`} />)}
      </ScrollView>
      <T v="label" color={colors.muted}>BILLING</T>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        {(plan?.billing_options || rules?.billing || []).filter((b: string) => b !== "upfront" || commit > 1).map((b: string) => (
          <Chip key={b} label={b === "upfront" ? `Pay upfront${rules?.upfront_extra_discount_pct ? ` · extra ${rules.upfront_extra_discount_pct}% off` : ""}` : "Pay monthly"}
            selected={(commit > 1 ? billing : "monthly") === b} onPress={() => setBilling(b)} testID={`builder-billing-${b}`} />
        ))}
      </View>
      {commit === 1 ? <T v="caption" color={colors.muted}>Choose a 3 or 6 month commitment to unlock the pay-upfront discount.</T> : null}
      {plist.length ? (
        <>
          <T v="label" color={colors.muted}>PRODUCTS & TOOLS</T>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
            {plist.map((p: any) => <Chip key={p.id} label={`${p.name} · ${money(p.price_per_month)}/mo`} selected={products.includes(p.id)} onPress={() => setProducts((x) => (x.includes(p.id) ? x.filter((y) => y !== p.id) : [...x, p.id]))} testID={`builder-product-${p.id}`} />)}
          </View>
        </>
      ) : null}
    </View>
  );

  const summary = quote ? (
    <Card testID="membership-review-card" style={{ gap: 2 }}>
      <T v="h3" style={{ marginBottom: space.sm }}>{quote.name}</T>
      {quote.entitlements.map((e: any) => <Row key={e.service_id} label={`${e.name} · ${e.units_per_visit} ${e.unit_label}(s)${e.frequency_label ? ` · ${e.frequency_label}` : ""}`} value={`${e.visits_total} visit(s)`} />)}
      <View style={{ height: 1, backgroundColor: colors.divider, marginVertical: space.sm }} />
      {quote.breakup ? <PriceBreakup b={quote.breakup} title="Price details" totalLabel="Due today" zeroLabel="Due today" /> : (
        <>
          {quote.lines.map((l: any, i: number) => <Row key={i} label={l.name} value={money(l.amount_incl_gst ?? l.amount)} />)}
          {quote.discount > 0 ? <Row label="Membership discount" value={`− ${money(quote.discount_incl_gst ?? quote.discount)}`} color={colors.success} testID="membership-discount" /> : null}
          <Row label="Due today (incl. GST)" value={money(quote.due_today)} bold testID="membership-total" />
        </>
      )}
      {quote.future_note ? <T v="caption" color={colors.muted} testID="membership-future">{quote.future_note}</T> : null}
      <Row label="Commitment" value={`${quote.commitment_months} month(s) · ${quote.billing === "upfront" ? "paid upfront" : "billed monthly"}`} />
      {quote.billing === "monthly" && !renewal ? <T v="caption" color={colors.muted} testID="membership-autopay-note">Monthly payments are collected automatically with UPI Autopay, card or bank mandate. You can cancel autopay anytime from the Membership tab.</T> : null}
      {quote.complimentary?.length ? <T v="small" color={colors.success} testID="membership-complimentary">Complimentary: {quote.complimentary.map((c: any) => c.name).join(", ")}</T> : null}
      {quote.savings > 0 ? <T v="small" color={colors.brandPrimary}>You save about {money(quote.savings)} vs one-time bookings</T> : null}
    </Card>
  ) : error ? null : <Loading label="Calculating price…" />;

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={custom ? "Build your membership" : renewal ? "Renew membership" : plan?.name || "Membership"} subtitle={step === "configure" ? "Services, units & frequency" : "Household, review & pay"} />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg }}>
        {!rules || !households ? (error ? <ErrorView message={error} /> : <Loading />) : step === "configure" ? (
          <>
            {custom ? <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}><T color={colors.muted} style={{ flex: 1 }}>Each service runs on its own schedule. Prices update as you choose.</T><Mascot pose="addons" size={90} /></View> : null}
            {editor}
            {summary}
          </>
        ) : (
          <>
            {plan?.customizable && !custom ? (
              <Button small variant="outline" title={customize ? "Use the standard plan" : "Customise this plan"} onPress={() => { setCustomize(!customize); if (!customize) setStep("configure"); }} testID="plan-customize-button" />
            ) : null}
            <T v="h2">Household</T>
            {households.map((h) => <HouseholdOption key={h.id} h={h} selected={hid === h.id} onPress={() => setHid(h.id)} />)}
            <Button testID="membership-add-household-button" variant="outline" icon="plus" title="Add a household" onPress={() => setAddOpen(true)} />
            {summary}
            {quote?.terms ? <Card tone="sage"><T v="caption" color={colors.onSurfaceTertiary}>Terms & cancellation: {quote.terms}</T></Card> : null}
          </>
        )}
        {error && rules ? <T testID="membership-error" v="small" color={colors.error}>{error}</T> : null}
      </ScrollView>
      {rules && households ? (
        <Footer>
          {error ? <T testID="membership-footer-error" v="small" color={colors.error}>{error}</T> : null}
          {step === "configure" ? (
            <Button testID="membership-continue-button" title={quote ? `Continue · ${money(quote.due_today)}` : "Continue"} disabled={!quote} onPress={() => setStep("review")} />
          ) : (
            <View style={{ flexDirection: "row", gap: space.md }}>
              {custom || customize ? <Button variant="secondary" title="Back" onPress={() => setStep("configure")} style={{ flex: 1 }} testID="membership-back-button" /> : null}
              <Button testID="membership-pay-button" title={quote ? `${quote.billing === "monthly" && !renewal ? "Autopay" : "Pay"} ${money(quote.due_today)}` : "Pay"} disabled={!quote || !hid} loading={busy} onPress={purchase} style={{ flex: 2 }} />
            </View>
          )}
        </Footer>
      ) : null}
      <Sheet visible={addOpen} onClose={() => setAddOpen(false)} title="Add household" testID="membership-household-sheet">
        <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled">
          <HouseholdForm onSaved={(h) => { setHouseholds((p) => [...(p || []), h]); setHid(h.id); setAddOpen(false); }} />
        </KeyboardAwareScrollView>
      </Sheet>
      {element}
    </View>
  );
}
