import { LEGAL_LABEL, legalUrl } from "@/src/laundry/links";
import React from "react";
import { Linking, Pressable, ScrollView, View } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useT } from "@/src/i18n";
import { Logo, rupees, usePoll } from "@/src/laundry/kit";
import { FaqSection, PincodeCheck, ProsSection, Testimonials, Wrap as Section } from "@/src/laundry/landing/sections";
import { APP_STORE_URL, PLAY_STORE_URL } from "@/src/laundry/links";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Icon, T } from "@/src/ui";
import { useWide } from "@/src/useWide";

const STEPS: [string, string, string][] = [
  ["calendar-check", "Book in a minute", "Choose wash + fold or wash + iron, a rough weight and a pickup time. The estimate is paid from your TezHelp wallet."],
  ["shopping-bag", "A Laundry Pro collects", "A verified Laundry Pro from your area picks up your bag at the time you choose, free of charge."],
  ["scale", "Weighed on camera", "Your Laundry Pro weighs your dry clothes on a scale and sends you the photo. You are charged for the real weight only."],
  ["truck", "Back at your door", "Clean, folded clothes by 8 pm the next day. Need it sooner? Express is back the same day."],
];
const WHY: [string, string, string][] = [
  ["heart-handshake", "A Laundry Pro you can see", "You know who has your clothes: their name, rating and level. Rate every order."],
  ["wallet", "Pay by the kilo", "No subscriptions and no hidden charges. Pickup and delivery are free."],
  ["shield-check", "If something goes wrong", "Tell us within 48 hours. We wash again for free, or pay for damage up to ₹2,000."],
  ["clock", "On time, or we pay", "Late next-day orders get ₹50 credit. Late express orders get the express extra back."],
];
function StoreButton({ label, icon, url }: { label: string; icon: any; url: string }) {
  const { colors } = useTheme();
  const { t } = useT();
  const live = !!url;
  return (
    <Pressable testID={`store-${label.toLowerCase().replace(/\s/g, "-")}`} disabled={!live} onPress={() => Linking.openURL(url)}
      style={{ flexDirection: "row", alignItems: "center", gap: space.md, minHeight: 60, paddingHorizontal: space.lg, borderRadius: radius.md, backgroundColor: live ? colors.surfaceInverse : colors.surfaceSecondary, borderWidth: 1, borderColor: live ? colors.surfaceInverse : colors.border, opacity: live ? 1 : 0.9 }}>
      <Icon name={icon} size={26} color={live ? "#fff" : colors.muted} />
      <View>
        <T v="caption" color={live ? "#E8D5EC" : colors.muted}>{live ? t("Download on") : t("Coming soon")}</T>
        <T weight="bold" color={live ? "#fff" : colors.muted}>{label}</T>
      </View>
    </Pressable>
  );
}

const TRACK: [string, string][] = [["shopping-bag", "Picked up from your door"], ["scale", "Weighed on camera"], ["sparkles", "Washed, dried and folded"], ["truck", "Back by 8 pm next day"]];

/** A picture of the order journey that sits beside the headline on a wide screen. */
function HeroPanel() {
  const { colors } = useTheme();
  const { t } = useT();
  return (
    <View testID="hero-panel" style={{ flex: 1, minWidth: 340, backgroundColor: colors.brandTertiary, borderRadius: radius.xl, padding: space.xl, gap: space.lg }}>
      <T v="caption" weight="bold" color={colors.brandPrimary}>{t("YOUR ORDER, STEP BY STEP")}</T>
      {TRACK.map(([icon, label], n) => (
        <View key={label} style={{ flexDirection: "row", alignItems: "center", gap: space.md, backgroundColor: "#fff", borderRadius: radius.lg, padding: space.md }}>
          <View style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: n === 3 ? colors.success : colors.brandPrimary, alignItems: "center", justifyContent: "center" }}><Icon name={icon as any} size={22} color="#fff" /></View>
          <T weight="semibold" style={{ flex: 1 }}>{t(label)}</T>
          <Icon name="check" size={18} color={colors.success} />
        </View>
      ))}
      <T color={colors.muted}>{t("Free pickup and delivery. You pay only for the weight on the scale.")}</T>
    </View>
  );
}

/** Landing page for people who are not signed in. */
export default function Welcome() {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const wide = useWide(960);
  const prices = usePoll<any>("/laundry/prices", [], 600);
  const startOrder = () => router.push({ pathname: "/auth/login", params: { next: "/home" } });
  const p = prices.data?.prices;
  const rows: [string, any, any][] = p ? [["Wash + Fold", p.wash_fold.next_day, p.wash_fold.express], ["Wash + Iron", p.wash_iron.next_day, p.wash_iron.express]] : [];

  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }} contentContainerStyle={{ paddingBottom: insets.bottom }}>
      {/* top bar */}
      <View style={{ paddingTop: insets.top + space.md, paddingHorizontal: space.xl, paddingBottom: space.md, flexDirection: "row", alignItems: "center", justifyContent: "space-between", maxWidth: 1160 + 2 * space.xl, width: "100%", alignSelf: "center" }}>
        <Logo size={40} />
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.lg }}>
          {wide ? <T testID="nav-pro" weight="semibold" color={colors.brandPrimary} onPress={() => router.push("/auth/pro")}>{t("Become a Laundry Pro")}</T> : null}
          <Button testID="nav-login" small variant="outline" title={t("Log in")} onPress={() => router.push("/auth/login")} />
        </View>
      </View>

      {/* hero */}
      <Section>
       <View style={{ flexDirection: wide ? "row" : "column", alignItems: wide ? "center" : "stretch", gap: space.xxl }}>
        <View style={{ gap: space.lg, flex: wide ? 1.15 : undefined, maxWidth: wide ? undefined : 640 }}>
          <T v="caption" weight="bold" color={colors.brandPrimary}>{t("ON-DEMAND LAUNDRY")}</T>
          <T style={{ fontSize: wide ? 56 : 40, lineHeight: wide ? 64 : 46 }} weight="extrabold">{t("The smart way to do laundry.")}</T>
          <T color={colors.muted} style={{ fontSize: 18, lineHeight: 27 }}>{t("Book a verified Laundry Pro near you. They collect your clothes, wash and fold or iron them, and bring them back. Free pickup and delivery, and you pay only by the kilo.")}</T>
          <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
            <Button testID="start-order" title={t("Start your order")} onPress={startOrder} style={{ minWidth: 200 }} />
            <Button testID="hero-login" variant="outline" title={t("Log in")} onPress={() => router.push("/auth/login")} />
          </View>
          <PincodeCheck onOrder={startOrder} />
          <T v="caption" color={colors.muted}>{t("Back by 8 pm next day · Express same day · Free pickup and delivery")}</T>
        </View>
        {wide ? <HeroPanel /> : null}
       </View>
      </Section>

      {/* how it works */}
      <Section tone="alt">
        <T v="h1" style={{ fontSize: 28 }}>{t("How it works")}</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
          {STEPS.map(([i, h, b], n) => (
            <Card key={h} style={{ flexGrow: 1, flexBasis: 220, gap: space.sm }}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
                <View style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center" }}><Icon name={i as any} size={20} color={colors.brandPrimary} /></View>
                <T v="caption" weight="bold" color={colors.muted}>{n + 1}</T>
              </View>
              <T v="h3">{t(h)}</T>
              <T color={colors.muted}>{t(b)}</T>
            </Card>
          ))}
        </View>
      </Section>

      <ProsSection />

      {/* prices */}
      <Section>
        <View style={{ gap: 6 }}>
          <T v="h1" style={{ fontSize: 28 }}>{t("Simple prices, by the kilo")}</T>
          <T color={colors.muted}>{t("Dry weight, rounded up to the next half kilo. Minimum 4 kg.")}</T>
        </View>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
          {rows.map(([name, nd, ex]) => (
            <Card key={name} style={{ flexGrow: 1, flexBasis: 260, gap: space.md }}>
              <T v="h2">{name}</T>
              <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T>{t("Next-day")}</T><T weight="extrabold" color={colors.brandPrimary}>{rupees(nd.customer)} / kg</T></View>
              <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T>{t("Express (same day)")}</T><T weight="extrabold" color={colors.brandPrimary}>{rupees(ex.customer)} / kg</T></View>
            </Card>
          ))}
        </View>
        <T color={colors.success} weight="bold">{t("New here? Use code FIRSTWASH for ₹100 off your first order.")}</T>
      </Section>

      {/* why */}
      <Section tone="alt">
        <T v="h1" style={{ fontSize: 28 }}>{t("Why people pick TezHelp")}</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
          {WHY.map(([i, h, b]) => (
            <View key={h} style={{ flexGrow: 1, flexBasis: 220, gap: space.sm }}>
              <Icon name={i as any} size={28} color={colors.brandPrimary} />
              <T v="h3">{t(h)}</T>
              <T color={colors.muted}>{t(b)}</T>
            </View>
          ))}
        </View>
      </Section>

      <Testimonials />

      {/* app */}
      <Section tone="alt">
        <View style={{ gap: 6 }}>
          <T v="h1" style={{ fontSize: 28 }}>{t("Get the app")}</T>
          <T color={colors.muted}>{t("The mobile apps are on their way. Until then, you can book from this website.")}</T>
        </View>
        <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
          <StoreButton label="App Store" icon="apple" url={APP_STORE_URL} />
          <StoreButton label="Google Play" icon="smartphone" url={PLAY_STORE_URL} />
        </View>
      </Section>

      <FaqSection />
      <Section>
        <Button testID="start-order-2" title={t("Start your order")} onPress={startOrder} style={{ alignSelf: "flex-start", minWidth: 200 }} />
      </Section>

      <View style={{ padding: space.xl, alignItems: "center", gap: space.sm, borderTopWidth: 1, borderTopColor: colors.border }}>
        <Logo size={30} />
        <T v="caption" color={colors.muted}>{t("TezHelp · On-demand laundry · Gurugram")}</T>
        <View style={{ flexDirection: "row", gap: space.lg, flexWrap: "wrap", justifyContent: "center" }}>
          {(["privacy", "terms", "refund"] as const).map((k) => <T key={k} v="caption" weight="bold" color={colors.brandPrimary} testID={`footer-${k}`} onPress={() => Linking.openURL(legalUrl(k))}>{t(LEGAL_LABEL[k])}</T>)}
        </View>
      </View>
    </ScrollView>
  );
}
