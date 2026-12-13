import { LEGAL_LABEL, legalUrl } from "@/src/laundry/links";
import React from "react";
import { Linking, ScrollView, View } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useT } from "@/src/i18n";
import { Logo, rupees, usePoll } from "@/src/laundry/kit";
import { FaqSection, Head, PincodeCheck, ProsSection, Testimonials, useRule, Wrap as Section } from "@/src/laundry/landing/sections";
import { space, useTheme } from "@/src/theme";
import { Button, T } from "@/src/ui";
import { HairlineFigure } from "@/src/laundry/landing/HairlineFigure";

import { useWide } from "@/src/useWide";

const STEPS: [string, string, string][] = [
  ["01", "Book", "Pick wash + fold or wash + iron, a rough weight and a pickup time. The estimate is paid from your TezHelp wallet."],
  ["02", "Pickup", "A Laundry Pro from your area collects the bag at the time you chose. Pickup is free."],
  ["03", "Weighing", "They weigh your dry clothes on a scale and send you the photo. You pay for the real weight."],
  ["04", "Delivery", "Clean, folded clothes by 8\u00A0pm the next day. Express orders come back the same day."],
];
const COMMIT: [string, string][] = [
  ["You can see who has your clothes", "The name, rating and level of your Laundry Pro are on the order. You rate every order."],
  ["No subscription", "You pay by the kilo. Pickup and delivery are free."],
  ["A problem with your order", "Tell us within 48 hours. We wash it again for free, or pay for damage up to ₹2,000."],
  ["A late delivery", "Next-day orders that arrive late get ₹50 credit. Late express orders get the express extra back."],
];

/** The price list, drawn as a ruled table. The numbers come from the same prices the app charges. */
function PriceTable() {
  const { colors } = useTheme();
  const { t } = useT();
  const rule = useRule();
  const prices = usePoll<any>("/laundry/prices", [], 600);
  const p = prices.data?.prices;
  const rows: [string, any][] = p ? [["Wash + Fold", p.wash_fold], ["Wash + Iron", p.wash_iron]] : [];
  const cell = { width: 92, textAlign: "right" as const };
  return (
    <View testID="price-table" style={{ borderTopWidth: 2, borderTopColor: colors.onSurface }}>
      <View style={{ flexDirection: "row", paddingVertical: space.sm, borderBottomWidth: 1, borderBottomColor: rule }}>
        <T v="caption" weight="bold" color={colors.muted} style={{ flex: 1, letterSpacing: 1.2, textTransform: "uppercase" }}>{t("Price per kg")}</T>
        <T v="caption" weight="bold" color={colors.muted} style={cell}>{t("Next day")}</T>
        <T v="caption" weight="bold" color={colors.muted} style={cell}>{t("Same day")}</T>
      </View>
      {rows.map(([name, r]) => (
        <View key={name} style={{ flexDirection: "row", alignItems: "baseline", paddingVertical: space.lg, borderBottomWidth: 1, borderBottomColor: rule }}>
          <T weight="bold" style={{ flex: 1, fontSize: 17 }}>{t(name)}</T>
          <T weight="extrabold" style={{ ...cell, fontSize: 22 }}>{rupees(r.next_day.customer)}</T>
          <T weight="extrabold" style={{ ...cell, fontSize: 22 }}>{rupees(r.express.customer)}</T>
        </View>
      ))}
      {!p ? <View style={{ height: 120 }} /> : null}
      <T v="caption" color={colors.muted} style={{ paddingTop: space.md, lineHeight: 18 }}>{t("Dry weight, rounded up to the next half kilo, minimum 4 kg. Taxes and a small platform fee are added at checkout and shown before you confirm. New here? Code FIRSTWASH takes ₹100 off your first order.")}</T>
    </View>
  );
}

/** Landing page for people who are not signed in. */
export default function Welcome() {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const wide = useWide(900);
  const rule = useRule();
  const startOrder = () => router.push({ pathname: "/auth/login", params: { next: "/home" } });

  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }} contentContainerStyle={{ paddingBottom: insets.bottom }}>
      {/* top bar */}
      <View style={{ borderBottomWidth: 1, borderBottomColor: rule }}>
        <View style={{ paddingTop: insets.top + space.md, paddingHorizontal: space.xl, paddingBottom: space.md, flexDirection: "row", alignItems: "center", justifyContent: "space-between", maxWidth: 1160 + 2 * space.xl, width: "100%", alignSelf: "center" }}>
          <Logo size={40} />
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.xl }}>
            {wide ? <T testID="nav-pro" weight="semibold" onPress={() => router.push("/pros")}>{t("Become a Laundry Pro")}</T> : null}
            <Button testID="nav-login" small variant="outline" title={t("Log in")} onPress={() => router.push("/auth/login")} />
          </View>
        </View>
      </View>

      {/* hero */}
      <Section first>
        <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xxl, alignItems: wide ? "center" : "stretch" }}>
          <View style={{ flex: wide ? 1.25 : undefined, gap: space.xl }}>
            <T v="caption" weight="bold" color={colors.muted} style={{ letterSpacing: 1.4, textTransform: "uppercase" }}>{t("Laundry pickup and delivery · Gurugram")}</T>
            <T weight="extrabold" style={{ fontSize: wide ? 58 : 42, lineHeight: wide ? 62 : 46, letterSpacing: wide ? -2.2 : -1.5 }}>{t("Your laundry, back by 8\u00A0pm the next day.")}</T>
            <T color={colors.muted} style={{ fontSize: 18, lineHeight: 28, maxWidth: 560 }}>{t("Book a pickup and a verified person from your area collects your clothes, washes them, folds or irons them and brings them back. Pickup and delivery are free. You pay by the kilo, on the weight shown on a scale.")}</T>
            <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
              <Button testID="start-order" title={t("Start your order")} onPress={startOrder} style={{ minWidth: 200 }} />
              <Button testID="hero-login" variant="outline" title={t("Log in")} onPress={() => router.push("/auth/login")} />
            </View>
            <PincodeCheck onOrder={startOrder} />
          </View>
          {wide ? <View style={{ flex: 1 }}><HairlineFigure figure="basket" label={t("A wire laundry basket that tilts toward your pointer")} /></View> : null}
        </View>
      </Section>

      {/* prices */}
      <Section>
        <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xl }}>
          <View style={{ flex: wide ? 1 : undefined }}><Head n="02" label="Prices" title="You pay by the kilo." sub="Pickup and delivery are free." /></View>
          <View style={{ flex: wide ? 1.3 : undefined }}><PriceTable /></View>
        </View>
      </Section>

      {/* how it works */}
      <Section>
        <Head n="03" label="How it works" title="Four steps, from your door and back." />
        <View style={{ flexDirection: wide ? "row" : "column", borderTopWidth: 1, borderTopColor: rule }}>
          {STEPS.map(([n, h, b], i) => (
            <View key={n} style={{ flex: 1, gap: space.sm, paddingVertical: space.xl, paddingRight: space.xl, paddingLeft: wide && i > 0 ? space.xl : 0, borderLeftWidth: wide && i > 0 ? 1 : 0, borderLeftColor: rule, borderBottomWidth: wide ? 0 : 1, borderBottomColor: rule }}>
              <T weight="extrabold" color={colors.muted} style={{ fontSize: 15, letterSpacing: 1 }}>{n}</T>
              <T v="h3" style={{ fontSize: 20 }}>{t(h)}</T>
              <T color={colors.muted}>{t(b)}</T>
            </View>
          ))}
        </View>
      </Section>

      {/* commitments */}
      <Section>
        <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xl }}>
          <View style={{ flex: wide ? 1 : undefined }}><Head n="04" label="Our terms" title="What we commit to." /></View>
          <View style={{ flex: wide ? 1.6 : undefined, borderTopWidth: 1, borderTopColor: rule }}>
            {COMMIT.map(([h, b]) => (
              <View key={h} style={{ flexDirection: wide ? "row" : "column", gap: space.sm, paddingVertical: space.lg, borderBottomWidth: 1, borderBottomColor: rule }}>
                <T weight="bold" style={{ width: wide ? 240 : undefined }}>{t(h)}</T>
                <T color={colors.muted} style={{ flex: 1 }}>{t(b)}</T>
              </View>
            ))}
          </View>
        </View>
      </Section>

      <ProsSection />
      <Testimonials />
      <FaqSection />

      <Section>
        <View style={{ flexDirection: wide ? "row" : "column", alignItems: wide ? "center" : "flex-start", justifyContent: "space-between", gap: space.xl }}>
          <T weight="extrabold" style={{ fontSize: wide ? 40 : 30, lineHeight: wide ? 46 : 36, letterSpacing: -1, maxWidth: 640 }}>{t("Check your pincode, then book a pickup.")}</T>
          <Button testID="start-order-2" title={t("Start your order")} onPress={startOrder} style={{ minWidth: 220 }} />
        </View>
      </Section>

      {/* footer */}
      <View style={{ borderTopWidth: 1, borderTopColor: rule }}>
        <View style={{ maxWidth: 1160 + 2 * space.xl, width: "100%", alignSelf: "center", padding: space.xl, flexDirection: wide ? "row" : "column", justifyContent: "space-between", alignItems: wide ? "center" : "flex-start", gap: space.lg }}>
          <View style={{ gap: space.sm }}>
            <Logo size={30} />
            <T v="caption" color={colors.muted}>{t("TezHelp · Laundry pickup and delivery · Gurugram")}</T>
          </View>
          <View style={{ flexDirection: "row", gap: space.xl, flexWrap: "wrap" }}>
            {(["privacy", "terms", "refund"] as const).map((k) => <T key={k} v="caption" weight="bold" testID={`footer-${k}`} onPress={() => Linking.openURL(legalUrl(k))}>{t(LEGAL_LABEL[k])}</T>)}
          </View>
        </View>
      </View>
    </ScrollView>
  );
}
