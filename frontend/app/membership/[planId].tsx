import React, { useEffect, useRef, useState } from "react";
import { ScrollView, View } from "react-native";
import { Redirect, useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";

import { api, money, newKey } from "@/src/api";
import { useAuth } from "@/src/auth";
import { Household, HouseholdForm, HouseholdOption } from "@/src/components/Household";
import { space, useTheme } from "@/src/theme";
import { usePayment } from "@/src/usePayment";
import { Button, Card, ErrorView, Footer, Header, Loading, Row, Sheet, T, toast } from "@/src/ui";
import { PlanCard } from "../(tabs)/membership";

export default function MembershipCheckout() {
  const { colors } = useTheme();
  const router = useRouter();
  const { planId } = useLocalSearchParams<{ planId: string }>();
  const { user, ready, membership, refresh } = useAuth();
  const { pay, element } = usePayment();
  const [plan, setPlan] = useState<any>(null);
  const [households, setHouseholds] = useState<Household[] | null>(null);
  const [hid, setHid] = useState("");
  const [step, setStep] = useState<"household" | "review">("household");
  const [addOpen, setAddOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const idem = useRef(newKey());
  const renewal = !!membership && membership.plan_id === planId;

  const load = async () => {
    setError("");
    try {
      const [plans, h] = await Promise.all([api("/catalog/plans", { auth: false }), api("/households")]);
      const p = plans.find((x: any) => x.id === planId);
      if (!p) throw new Error("This plan is no longer available.");
      setPlan(p);
      setHouseholds(h);
      const pre = h.find((x: Household) => x.id === membership?.household_id) || h[0];
      if (pre) setHid(pre.id);
      if (renewal && pre) setStep("review");
    } catch (e: any) {
      setError(e.message);
    }
  };
  useEffect(() => { if (user) load(); }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!ready) return <Loading />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: `/membership/${planId}` } }} />;

  const purchase = async () => {
    setBusy(true);
    setError("");
    try {
      const r = await api("/memberships/purchase", { body: { plan_id: planId, household_id: hid, idempotency_key: idem.current } });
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
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const gst = plan ? plan.gst_amount : 0;
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={renewal ? "Renew membership" : "Join membership"} subtitle={step === "household" ? "Step 1 of 2 · Household" : "Step 2 of 2 · Review & pay"} />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg }}>
        {error && !plan ? <ErrorView message={error} onRetry={load} /> : !plan || !households ? <Loading /> : step === "household" ? (
          <>
            <T v="h2">Which home is this membership for?</T>
            {households.map((h) => <HouseholdOption key={h.id} h={h} selected={hid === h.id} onPress={() => setHid(h.id)} />)}
            <Button testID="membership-add-household-button" variant="outline" icon="plus" title="Add a household" onPress={() => setAddOpen(true)} />
          </>
        ) : (
          <>
            <PlanCard p={plan} />
            <Card style={{ gap: 2 }} testID="membership-review-card">
              <Row label={`${plan.name} · ${plan.billing_label || `${plan.duration_days} days`}`} value={money(plan.price)} />
              <Row label={`GST (${plan.gst_rate}%)`} value={money(gst)} />
              <View style={{ height: 1, backgroundColor: colors.divider, marginVertical: space.sm }} />
              <Row label="Total payable" value={money(plan.total)} bold testID="membership-total" />
              <T v="caption" color={colors.muted} style={{ marginTop: space.sm }}>{renewal ? "Renewal adds a new period after your current end date." : "Activates immediately after payment is verified."}</T>
            </Card>
          </>
        )}
        {error && plan ? <T testID="membership-error" v="small" color={colors.error}>{error}</T> : null}
      </ScrollView>
      {plan && households ? (
        <Footer>
          {step === "household" ? (
            <Button testID="membership-continue-button" title="Continue" disabled={!hid} onPress={() => setStep("review")} />
          ) : (
            <View style={{ flexDirection: "row", gap: space.md }}>
              {!renewal ? <Button variant="secondary" title="Back" onPress={() => setStep("household")} style={{ flex: 1 }} testID="membership-back-button" /> : null}
              <Button testID="membership-pay-button" title={`Pay ${money(plan.total)}`} loading={busy} onPress={purchase} style={{ flex: 2 }} />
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
