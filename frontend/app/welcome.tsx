import React from "react";
import { Linking, Pressable, ScrollView, View } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useT } from "@/src/i18n";
import { Logo, rupees, usePoll } from "@/src/laundry/kit";
import { APP_STORE_URL, PLAY_STORE_URL } from "@/src/laundry/links";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Icon, T } from "@/src/ui";

const STEPS: [string, string, string][] = [
  ["calendar-check", "Book in a minute", "Pick wash + fold or wash + iron, a rough weight and a pickup time. No payment now beyond a small hold."],
  ["shopping-bag", "A neighbour collects", "A Laundry Pro from your own society picks up your bag, free of charge."],
  ["scale", "Weighed and photographed", "We weigh your dry clothes on a scale, show you the photo, and charge only the real weight."],
  ["truck", "Back at your door", "Clean, folded clothes by 8 pm the next day. Need it sooner? Express is back the same day."],
];
const WHY: [string, string, string][] = [
  ["heart-handshake", "Someone you can see", "You see who has your clothes, her rating and her level. Rate her after every order."],
  ["wallet", "Pay by the kilo", "No subscriptions and no hidden charges. Pickup and delivery are free."],
  ["shield-check", "If something goes wrong", "Tell us within 48 hours. We wash again for free, or pay for damage up to ₹2,000."],
  ["clock", "On time, or we pay", "Late next-day orders get ₹50 credit. Late express orders get the express extra back."],
];
const FAQ: [string, string][] = [
  ["Which societies do you serve?", "We are starting in Gurugram. Pick your society when you sign up. If it is not listed, join the waitlist and we will tell you when we arrive."],
  ["What can I not send?", "Leather, shoes, carpets and dry-clean-only clothes."],
  ["Can I cancel?", "Yes, free of charge until your clothes are picked up."],
  ["How do I pay?", "A small hold is placed when you book. You are charged the real amount after your clothes are weighed."],
];

function Section({ children, tone }: { children: React.ReactNode; tone?: "alt" }) {
  const { colors } = useTheme();
  return (
    <View style={{ backgroundColor: tone === "alt" ? colors.brandTertiary : "transparent", paddingVertical: space.xxl, paddingHorizontal: space.xl }}>
      <View style={{ maxWidth: 960, width: "100%", alignSelf: "center", gap: space.xl }}>{children}</View>
    </View>
  );
}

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

/** Landing page for people who are not signed in. */
export default function Welcome() {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const prices = usePoll<any>("/laundry/prices", [], 600);
  const startOrder = () => router.push({ pathname: "/auth/login", params: { next: "/home" } });
  const p = prices.data?.prices;
  const rows: [string, any, any][] = p ? [["Wash + Fold", p.wash_fold.next_day, p.wash_fold.express], ["Wash + Iron", p.wash_iron.next_day, p.wash_iron.express]] : [];

  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }} contentContainerStyle={{ paddingBottom: insets.bottom }}>
      {/* top bar */}
      <View style={{ paddingTop: insets.top + space.md, paddingHorizontal: space.xl, paddingBottom: space.md, flexDirection: "row", alignItems: "center", justifyContent: "space-between", maxWidth: 1040, width: "100%", alignSelf: "center" }}>
        <Logo size={40} />
        <Button testID="nav-login" small variant="outline" title={t("Log in")} onPress={() => router.push("/auth/login")} />
      </View>

      {/* hero */}
      <Section>
        <View style={{ gap: space.lg, maxWidth: 640 }}>
          <T v="caption" weight="bold" color={colors.brandPrimary}>{t("LAUNDRY FOR YOUR SOCIETY")}</T>
          <T style={{ fontSize: 40, lineHeight: 46 }} weight="extrabold">{t("Laundry, done by a neighbour.")}</T>
          <T color={colors.muted} style={{ fontSize: 18, lineHeight: 27 }}>{t("A woman from your own housing society washes and irons your clothes. You see who, you rate her, and you pay by the kilo. Pickup and delivery are free.")}</T>
          <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
            <Button testID="start-order" title={t("Start your order")} onPress={startOrder} style={{ minWidth: 200 }} />
            <Button testID="hero-login" variant="outline" title={t("Log in")} onPress={() => router.push("/auth/login")} />
          </View>
          <T v="caption" color={colors.muted}>{t("Back by 8 pm next day · Express same day · Free pickup and delivery")}</T>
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
        <T v="h1" style={{ fontSize: 28 }}>{t("Why neighbours pick TezHelp")}</T>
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

      {/* pros */}
      <Section>
        <Card tone="brand" style={{ gap: space.md, padding: space.xl }}>
          <T v="h1" color="#fff" style={{ fontSize: 28 }}>{t("Earn from home")}</T>
          <T color="#FFE3EB" style={{ fontSize: 17, lineHeight: 25 }}>{t("Wash and iron for your neighbours, on your own time. See what you earn before you accept a job, and get paid to your UPI every day.")}</T>
          <Button testID="pro-apply" variant="light" title={t("Become a Laundry Pro")} onPress={() => router.push("/auth/pro")} style={{ alignSelf: "flex-start" }} />
        </Card>
      </Section>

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

      {/* faq */}
      <Section>
        <T v="h1" style={{ fontSize: 28 }}>{t("Questions")}</T>
        <View style={{ gap: space.md }}>
          {FAQ.map(([q, a]) => <Card key={q} style={{ gap: 4 }}><T weight="bold">{t(q)}</T><T color={colors.muted}>{t(a)}</T></Card>)}
        </View>
        <Button testID="start-order-2" title={t("Start your order")} onPress={startOrder} style={{ alignSelf: "flex-start", minWidth: 200 }} />
      </Section>

      <View style={{ padding: space.xl, alignItems: "center", gap: space.sm, borderTopWidth: 1, borderTopColor: colors.border }}>
        <Logo size={30} />
        <T v="caption" color={colors.muted}>{t("Laundry by neighbours · Gurugram")}</T>
      </View>
    </ScrollView>
  );
}
