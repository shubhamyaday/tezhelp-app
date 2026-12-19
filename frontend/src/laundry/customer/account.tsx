import React from "react";
import { Linking, View } from "react-native";
import { useRouter } from "expo-router";

import { useAuth } from "@/src/auth";
import { LANGS, useT } from "@/src/i18n";
import { SERVICE, kgText, minWeightText, rupees, usePoll , OptionGrid } from "@/src/laundry/kit";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Chip, T, toast } from "@/src/ui";

const FAQ: [string, string][] = [
  ["What can I not send?", "Leather, shoes, carpets and dry-clean-only clothes."],
  ["What if my clothes are late?", "Next-day orders get ₹50 credit. Express orders get the express extra refunded."],
  ["What if something goes wrong?", "Report it within 48 hours of delivery. We will wash again for free, or pay for damage up to ₹2,000."],
  ["How is the price worked out?", "By the weight of your clothes, taken at your door when they are picked up, rounded up to the next half kilo. Minimum order {min}. Pickup and delivery are free on every order. Minimum order is 5 kg to start with, shown as you book."],
  ["Can I cancel?", "Yes, free of charge until your clothes are picked up. You can also move your pickup to a later time instead. If a cancellation fee ever applies, the app shows it before you confirm."],
];

export function AccountTab() {
  const { colors } = useTheme();
  const { t, lang, setLang } = useT();
  const router = useRouter();
  const { user, signOut } = useAuth();
  const { data: me } = usePoll<any>("/laundry/me", [], 60);
  const prices = usePoll<any>("/laundry/prices", [], 600);
  const amb = usePoll<any>("/laundry/ambassador", [], 120).data;
  return (
    <View style={{ gap: space.lg }}>
      <T v="h1">{user?.name}</T>
      <T color={colors.muted}>{user?.mobile}</T>
      {me ? (
        <Card style={{ gap: space.sm }}>
          <T v="label" color={colors.muted}>{t("ADDRESS")}</T>
          <T weight="bold">{me.flat}</T>
          <T color={colors.muted}>{me.address} · {me.pincode}</T>
        </Card>
      ) : null}
      {amb?.active ? (
        <Card tone="sage" style={{ gap: space.sm }} testID="ambassador-card">
          <T v="label" color={colors.muted}>{t("TEZHELP AMBASSADOR")}</T>
          <T weight="bold">{t("Free next-day laundry every month")}</T>
          {Object.keys(amb.free_grams).map((sv) => (
            <View key={sv} style={{ flexDirection: "row", justifyContent: "space-between" }}>
              <T>{(SERVICE as any)[sv]}</T>
              <T weight="bold" testID={`amb-left-${sv}`}>{t("{left} of {all} free left", { left: kgText(amb.left_grams[sv] ?? 0), all: kgText(amb.free_grams[sv]) })}</T>
            </View>
          ))}
          <T v="caption" color={colors.muted}>{t("After the free kilos, next-day orders are {rate} a kilo. Free kilos start again on {date}. Your benefit is valid until {until}.", { rate: rupees(Math.min(...(Object.values(amb.rate) as number[]))), date: new Date(amb.resets_on).toLocaleDateString("en-IN", { day: "numeric", month: "long", timeZone: "Asia/Kolkata" }), until: new Date(amb.valid_until).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric", timeZone: "Asia/Kolkata" }) })}</T>
        </Card>
      ) : null}
      {me ? (
        <Card tone="sage" style={{ gap: space.sm }}>
          <T v="label" color={colors.muted}>{t("WALLET")}</T>
          <T v="h1" color={colors.success}>{rupees(me.credits)}</T>
          <T weight="bold">{t("Refer a friend: you both get ₹100")}</T>
          <T color={colors.muted}>{t("Share your code")} <T weight="extrabold" color={colors.brandPrimary} testID="referral-code">{me.referral_code}</T>. {t("Credit comes after their first delivered order.")}</T>
        </Card>
      ) : null}
      <Card style={{ gap: space.md }}>
        <T v="label" color={colors.muted}>{t("LANGUAGE")}</T>
        <OptionGrid cols={2} minHeight={48} value={lang} onSelect={(k) => setLang(k as any)} items={LANGS.map((l) => ({ key: l.key, label: l.label }))} />
      </Card>
      <View style={{ gap: space.sm }}>
        <T v="h2">{t("Help")}</T>
        {FAQ.map(([q, a]) => <Card key={q} style={{ gap: 4 }}><T weight="bold">{t(q)}</T><T color={colors.muted}>{t(a, { min: minWeightText(prices.data) })}</T></Card>)}
        <Button variant="outline" icon="phone" title={`${t("Call support")} ${prices.data?.support_phone ?? ""}`} onPress={() => Linking.openURL(`tel:${(prices.data?.support_phone || "").replace(/\s/g, "")}`)} />
      </View>
      <Button testID="logout" variant="danger" title={t("Log out")} onPress={async () => { await signOut(); router.replace("/"); }} />
    </View>
  );
}
