import React, { useRef, useState } from "react";
import { ScrollView, View } from "react-native";
import { Redirect, useRouter } from "expo-router";

import { api, money, newKey } from "@/src/api";
import { useAuth } from "@/src/auth";
import { planPrice, useMembershipPlan } from "@/src/membershipPlan";
import { space, useTheme } from "@/src/theme";
import { usePayment } from "@/src/usePayment";
import { Button, Card, ErrorView, Footer, Header, Icon, Loading, Row, T, toast } from "@/src/ui";

// Checkout for the single TezHelp Membership: price, recurring billing and renewal terms shown before paying.
export default function JoinMembership() {
  const { colors } = useTheme();
  const router = useRouter();
  const { user, ready, isMember, refresh } = useAuth();
  const { plan, error: planError, load } = useMembershipPlan();
  const { pay, element } = usePayment();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const idem = useRef(newKey());

  if (!ready) return <Loading />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: "/membership/join" } }} />;

  const price = plan ? money(planPrice(plan)) : "";
  const autopay = plan?.quote?.billing === "monthly";

  const purchase = async () => {
    setBusy(true);
    setError("");
    try {
      const r = await api("/memberships/purchase", { body: { plan_id: plan.id, config: null, household_id: null, idempotency_key: idem.current } });
      if (r.payment) {
        const out = await pay(r.payment);
        if (out.status !== "paid") {
          if (out.status === "failed") setError(out.reason || "Payment failed. Please try again.");
          return;
        }
      }
      await refresh();
      toast("Welcome! You're now a TezHelp member");
      router.replace("/(tabs)/membership");
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="Become a member" />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg }}>
        {planError ? <ErrorView message={planError} onRetry={load} /> : !plan ? <Loading /> : (
          <>
            <Card tone="sage" style={{ gap: space.sm }} testID="join-summary">
              <T v="label" color={colors.brandPrimary}>{plan.name.toUpperCase()}</T>
              <T v="display" color={colors.brandPrimary}>{price}<T v="h3" color={colors.muted}> / month</T></T>
              <Row label="Due today" value={price} bold testID="join-due-today" />
              {plan.quote?.gst ? <Row label={`Includes GST (${plan.quote.gst_rate}%)`} value={money(plan.quote.gst)} /> : null}
              <Row label="Renews" value={autopay ? "Every month, automatically" : "Every month"} />
            </Card>
            <Card style={{ gap: space.md }} testID="join-terms">
              <T v="h3">Before you pay</T>
              {[
                autopay ? `You'll approve autopay once. ${price} is then collected every month until you cancel.` : `${price} covers one month of membership.`,
                "Cancel anytime from the Membership tab. Your benefits stay active until the paid month ends.",
                "Your plan's visits are covered. Extra visits, extra rooms and add-ons are charged at member prices, with no platform fee.",
              ].map((t) => (
                <View key={t} style={{ flexDirection: "row", gap: space.sm }}>
                  <Icon name="info" size={16} color={colors.brandPrimary} style={{ marginTop: 2 }} />
                  <T v="small" style={{ flex: 1 }}>{t}</T>
                </View>
              ))}
              {plan.terms ? <T v="caption" color={colors.muted}>{plan.terms}</T> : null}
            </Card>
            {isMember ? <T color={colors.muted} testID="join-already-member">You&apos;re already a member. You can renew once your current month is about to end.</T> : null}
          </>
        )}
      </ScrollView>
      <Footer>
        {error ? <T testID="join-error" v="small" color={colors.error}>{error}</T> : null}
        <Button testID="join-pay-button" title={autopay ? `Pay ${price} & start autopay` : `Pay ${price}`} disabled={!plan || isMember} loading={busy} onPress={purchase} />
      </Footer>
      {element}
    </View>
  );
}
