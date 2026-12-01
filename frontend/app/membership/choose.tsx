import React, { useCallback, useRef, useState } from "react";
import { ScrollView, View } from "react-native";
import { Redirect, useFocusEffect, useRouter } from "expo-router";

import { api, money, newKey } from "@/src/api";
import { useAuth } from "@/src/auth";
import { space, useTheme } from "@/src/theme";
import { usePayment } from "@/src/usePayment";
import { Badge, Button, Card, Empty, ErrorView, Footer, Header, Icon, Input, Loading, Row, T, toast } from "@/src/ui";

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
  const [a, setA] = useState({ name: "", flat: "", society: "", locality: "", city: "Gurugram", pincode: "", bathrooms: "1" });
  const idem = useRef(newKey());

  const load = useCallback(async () => {
    try {
      const all = await api("/catalog/plans", { auth: false });
      setPlans(all.filter((p: any) => p.home?.tier));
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

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="Choose your membership" />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg }}>
        {isMember ? <Card tone="sage"><T v="small">You already have a membership. Open My Home to manage it.</T><Button small title="My Home" onPress={() => router.replace("/my-home")} /></Card> : null}
        {plans.map((p) => {
          const gold = p.home.tier === "gold";
          const visits = (p.quote?.entitlements || []).map((e: any) => `${e.visits_total} × ${e.name}`);
          return (
            <Card key={p.id} style={{ gap: space.sm }} testID={`plan-${p.home.tier}`}>
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                <T v="h2">{p.name}</T>
                {gold ? <Badge label="Includes home inspection" /> : null}
              </View>
              <T v="display" color={colors.brandPrimary}>{money(p.quote.due_today)}<T v="h3" color={colors.muted}> / {p.billing_label || "month"}</T></T>
              <T v="small" color={colors.muted}>{p.home.setup_method === "assisted" ? "A TezHelp specialist helps set up your home profile." : "You set up your home profile yourself, with guidance."}</T>
              {p.description ? <T v="small">{p.description}</T> : null}
              {[...(p.benefits || []), ...visits].map((b: string) => (
                <View key={b} style={{ flexDirection: "row", gap: space.sm }}><Icon name="check" size={16} color={colors.brandPrimary} /><T v="small" style={{ flex: 1 }}>{b}</T></View>
              ))}
              {gold && p.home.inspection?.included ? <View style={{ flexDirection: "row", gap: space.sm }}><Icon name="check" size={16} color={colors.brandPrimary} /><T v="small" style={{ flex: 1 }}>One-time home inspection by a TezHelp Home Specialist, included</T></View> : null}
              {p.terms ? <T v="caption" color={colors.muted}>{p.terms}</T> : null}
              <Button title="Join Membership" disabled={isMember} onPress={() => { idem.current = newKey(); setPick(p); }} testID={`join-${p.home.tier}`} />
            </Card>
          );
        })}
      </ScrollView>
    </View>
  );
}
