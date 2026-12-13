import { LEGAL_LABEL, legalUrl } from "@/src/laundry/links";
import React, { useState } from "react";
import { Linking, Pressable, ScrollView, View } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useT } from "@/src/i18n";
import { Logo, Stepper, rupees, usePoll } from "@/src/laundry/kit";
import { Head, Wrap as Section, useRule } from "@/src/laundry/landing/sections";
import { space, useTheme } from "@/src/theme";
import { Button, Icon, T } from "@/src/ui";
import { useWide } from "@/src/useWide";

const DAY: [string, string][] = [
  ["An offer arrives", "You see the pincode and distance, not the address. Next-day offers stay open for 15 minutes and express offers for 5, so accept only what you can do."],
  ["You accept, then you see the address", "After you accept you get the full address, the landmark and a map link, and a chat opens with the customer."],
  ["Pickup", "Collect the bag in the slot the customer chose. Pickup windows run 7 to 11 am and 5 to 9 pm."],
  ["Weigh on a scale and take a photo", "Weigh the dry clothes and photograph the scale. The customer sees the photo and pays for the real weight only."],
  ["Wash, dry, fold or iron", "Follow the care note the customer left. Leather, shoes, carpets and dry-clean-only clothes are not accepted."],
  ["Deliver by 8 pm the next day", "Express orders are delivered the same day, by 9 pm. The customer gives you a 4-digit code at the door."],
  ["The money is yours", "Your per-kg rate is added to your balance when the order is delivered. Tips are added in full."],
];
const NEED: [string, string][] = [
  ["A phone with a camera", "You use it for the app, the scale photo and ID photos."],
  ["A washing machine and a place to dry", "You wash at home or in your shop. Ironing needs an iron and a board, and Wash + Iron orders open up once you reach the Trusted level."],
  ["A scale", "Weighing is part of every order, and the photo is the proof."],
  ["Your ID", "Aadhaar (front and back) and PAN (front), as photos taken in the app."],
  ["A UPI ID", "Where TezHelp sends your payouts."],
  ["An address in the area", "You get orders only from your own pincode, so your address and map pin matter."],
];
const SIGNUP: [string, string][] = [
  ["01", "Create your account with your mobile number and a 4-digit PIN."],
  ["02", "Add your details, your address and a map pin, and your UPI ID."],
  ["03", "Take photos of your Aadhaar and PAN. Only TezHelp admins can open them, and each time they do it is logged."],
  ["04", "TezHelp checks your photos by hand. Approval usually happens within 24 hours, and you get a notification."],
  ["05", "Go online in the app when you want orders. Go offline or set a holiday when you do not."],
];
const POINTS: [string, string, string][] = [
  ["A 5-star rating", "+10", "up"], ["A 4-star rating", "+3", "up"], ["A tip", "+5", "up"], ["Delivered on time", "+2", "up"],
  ["A 3-star rating", "−50", "down"], ["Delivered late", "−20", "down"], ["Dropping an accepted order", "−40", "down"], ["A claim upheld against you", "−150", "down"],
];
const FAQ: [string, string][] = [
  ["Does it cost anything to join?", "No. Joining is free."],
  ["Do I need experience?", "No. You need to wash, dry and fold carefully and be on time. Customers rate every order, and the rating stays on your profile."],
  ["How long does approval take?", "Usually within 24 hours of sending your details. You get a notification in the app when your account is approved."],
  ["Can I do this part time?", "Yes. You choose when you are online, and you can set a holiday. Orders you accept have a delivery time, so only accept what you can finish."],
  ["Who sets the price?", "TezHelp sets the customer price and your rate per kg. The rates on this page are the current ones and are already after TezHelp's share. A change applies to new orders only."],
  ["When do I get paid?", "Your earnings are added to your balance in the app when an order is delivered. From ₹200 you can ask for a payout, up to twice a day. TezHelp sends the money to your UPI ID and marks the request paid in the app."],
  ["What if a customer reports a problem?", "Customers have 48 hours after delivery to report one. If a claim is upheld, TezHelp pays the customer, not you. It does lower your points, so check pockets, labels and care notes."],
  ["Are my ID photos safe?", "They are stored privately. The public link to them does not work, and only a TezHelp admin can open them. Each time one is opened it is recorded."],
  ["What can I not wash?", "Leather, shoes, carpets and dry-clean-only clothes."],
];

/** The page a person reads before applying to be a Laundry Pro. Every rate and limit shown here comes from the same settings the app uses. */
export default function ProsPage() {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const wide = useWide(900);
  const rule = useRule();
  const prices = usePoll<any>("/laundry/prices", [], 600);
  const [kg, setKg] = useState(20);
  const [days, setDays] = useState(5);
  const [open, setOpen] = useState("");
  const p = prices.data?.prices;
  const apply = () => router.push("/auth/pro");
  const rows: [string, any][] = p ? [["Wash + Fold", p.wash_fold], ["Wash + Iron", p.wash_iron]] : [];
  const rate = p ? p.wash_fold.next_day.pro : 0;
  const cell = { width: 92, textAlign: "right" as const };
  const big = (n: number) => ({ fontSize: wide ? n : n * 0.72, lineHeight: wide ? n + 6 : (n + 6) * 0.72, letterSpacing: -1 });

  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }} contentContainerStyle={{ paddingBottom: insets.bottom }}>
      <View style={{ borderBottomWidth: 1, borderBottomColor: rule }}>
        <View style={{ paddingTop: insets.top + space.md, paddingHorizontal: space.xl, paddingBottom: space.md, flexDirection: "row", alignItems: "center", justifyContent: "space-between", maxWidth: 1160 + 2 * space.xl, width: "100%", alignSelf: "center" }}>
          <Pressable onPress={() => router.push("/welcome")} accessibilityRole="link"><Logo size={40} /></Pressable>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.xl }}>
            {wide ? <T weight="semibold" testID="pros-nav-customers" onPress={() => router.push("/welcome")}>{t("For customers")}</T> : null}
            <Button testID="pros-nav-apply" small title={t("Apply now")} onPress={apply} />
          </View>
        </View>
      </View>

      {/* hero */}
      <Section first>
        <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xxl, alignItems: wide ? "flex-start" : "stretch" }}>
          <View style={{ flex: wide ? 1.25 : undefined, gap: space.xl }}>
            <T v="caption" weight="bold" color={colors.muted} style={{ letterSpacing: 1.4, textTransform: "uppercase" }}>{t("Become a Laundry Pro")}</T>
            <T weight="extrabold" style={{ fontSize: wide ? 58 : 40, lineHeight: wide ? 62 : 44, letterSpacing: wide ? -2.2 : -1.5 }}>{t("Wash clothes for people in your area and get paid per kilo.")}</T>
            <T color={colors.muted} style={{ fontSize: 18, lineHeight: 28, maxWidth: 560 }}>{t("TezHelp sends you orders from your own pincode and takes the payment. You pick up, weigh, wash, fold or iron, and deliver. Joining is free. Read how it works here, then apply when you are sure.")}</T>
            <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
              <Button testID="pros-hero-apply" title={t("Apply now")} onPress={apply} style={{ minWidth: 200 }} />
              <Button testID="pros-hero-login" variant="outline" title={t("I already applied")} onPress={() => router.push("/auth/login")} />
            </View>
          </View>
          <View testID="pro-rates" style={{ flex: wide ? 1 : undefined, borderTopWidth: 2, borderTopColor: colors.onSurface }}>
            <View style={{ flexDirection: "row", paddingVertical: space.sm, borderBottomWidth: 1, borderBottomColor: rule }}>
              <T v="caption" weight="bold" color={colors.muted} style={{ flex: 1, letterSpacing: 1.2, textTransform: "uppercase" }}>{t("You earn per kg")}</T>
              <T v="caption" weight="bold" color={colors.muted} style={cell}>{t("Next day")}</T>
              <T v="caption" weight="bold" color={colors.muted} style={cell}>{t("Same day")}</T>
            </View>
            {rows.map(([name, r]) => (
              <View key={name} style={{ flexDirection: "row", alignItems: "baseline", paddingVertical: space.lg, borderBottomWidth: 1, borderBottomColor: rule }}>
                <T weight="bold" style={{ flex: 1, fontSize: 17 }}>{t(name)}</T>
                <T weight="extrabold" style={{ ...cell, fontSize: 22 }}>{rupees(r.next_day.pro)}</T>
                <T weight="extrabold" style={{ ...cell, fontSize: 22 }}>{rupees(r.express.pro)}</T>
              </View>
            ))}
            {!p ? <View style={{ height: 120 }} /> : null}
            <T v="caption" color={colors.muted} style={{ paddingTop: space.md, lineHeight: 18 }}>{t("These are today's rates, after TezHelp's share. Tips are on top and all yours. Wash + Iron opens at the Trusted level and Express at the Star level.")}</T>
          </View>
        </View>
      </Section>

      {/* earnings example */}
      <Section>
        <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xl }}>
          <View style={{ flex: wide ? 1 : undefined }}>
            <Head n="02" label="Earnings" title="Work out what a week could look like." sub="Pick how many kilos you could wash on a working day and how many days you would work." />
          </View>
          <View testID="earn-calc" style={{ flex: wide ? 1.2 : undefined, gap: space.xl, borderTopWidth: 1, borderTopColor: rule, paddingTop: space.xl }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.md }}>
              <T weight="bold">{t("Kilos on a working day")}</T>
              <Stepper value={kg} onChange={setKg} min={5} max={60} step={5} unit="kg" />
            </View>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.md }}>
              <T weight="bold">{t("Working days a week")}</T>
              <Stepper value={days} onChange={setDays} min={1} max={7} step={1} unit={t("days")} />
            </View>
            <View style={{ borderTopWidth: 1, borderTopColor: rule, paddingTop: space.lg, gap: 4 }}>
              <T color={colors.muted}>{t("Wash + Fold, next day, at {rate} per kg", { rate: rupees(rate) })}</T>
              <T testID="earn-week" weight="extrabold" style={big(44)}>{p ? rupees(rate * kg * days) : "…"} <T color={colors.muted} style={{ fontSize: 17 }}>{t("a week")}</T></T>
              <T v="caption" color={colors.muted}>{t("That is {kg} kg × {days} days × {rate}. It is an example, not a promise: how many orders you get depends on the customers in your pincode.", { kg, days, rate: rupees(rate) })}</T>
            </View>
          </View>
        </View>
      </Section>

      {/* a day on the job */}
      <Section>
        <Head n="03" label="The work" title="What one order looks like." />
        <View style={{ borderTopWidth: 1, borderTopColor: rule }}>
          {DAY.map(([h, b], i) => (
            <View key={h} style={{ flexDirection: wide ? "row" : "column", gap: space.sm, paddingVertical: space.lg, borderBottomWidth: 1, borderBottomColor: rule }}>
              <T weight="extrabold" color={colors.muted} style={{ width: 48, letterSpacing: 1 }}>{String(i + 1).padStart(2, "0")}</T>
              <T weight="bold" style={{ width: wide ? 320 : undefined }}>{t(h)}</T>
              <T color={colors.muted} style={{ flex: 1 }}>{t(b)}</T>
            </View>
          ))}
        </View>
      </Section>

      {/* what you need */}
      <Section>
        <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xl }}>
          <View style={{ flex: wide ? 1 : undefined }}><Head n="04" label="Before you apply" title="What you need to have." /></View>
          <View style={{ flex: wide ? 1.6 : undefined, borderTopWidth: 1, borderTopColor: rule }}>
            {NEED.map(([h, b]) => (
              <View key={h} style={{ flexDirection: wide ? "row" : "column", gap: space.sm, paddingVertical: space.lg, borderBottomWidth: 1, borderBottomColor: rule }}>
                <T weight="bold" style={{ width: wide ? 240 : undefined }}>{t(h)}</T>
                <T color={colors.muted} style={{ flex: 1 }}>{t(b)}</T>
              </View>
            ))}
          </View>
        </View>
      </Section>

      {/* sign-up steps */}
      <Section tone="plum">
        <Head dark n="05" label="Getting started" title="From sign-up to your first order." />
        <View style={{ flexDirection: wide ? "row" : "column", borderTopWidth: 1, borderTopColor: "#FFFFFF33" }}>
          {SIGNUP.map(([n, b], i) => (
            <View key={n} style={{ flex: 1, gap: space.sm, paddingVertical: space.xl, paddingRight: space.lg, paddingLeft: wide && i > 0 ? space.lg : 0, borderLeftWidth: wide && i > 0 ? 1 : 0, borderLeftColor: "#FFFFFF33", borderBottomWidth: wide ? 0 : 1, borderBottomColor: "#FFFFFF33" }}>
              <T weight="extrabold" color="#FFFFFFA6" style={{ fontSize: 15, letterSpacing: 1 }}>{n}</T>
              <T color="#fff">{t(b)}</T>
            </View>
          ))}
        </View>
        <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap", alignItems: "center" }}>
          <Button testID="pros-apply-2" variant="light" title={t("Apply now")} onPress={apply} />
          <T color="#FFFFFFCC">{t("Have your Aadhaar and PAN ready to photograph.")}</T>
        </View>
      </Section>

      {/* levels and points */}
      <Section>
        <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xl }}>
          <View style={{ flex: wide ? 1 : undefined, gap: space.xl }}>
            <Head n="06" label="Levels" title="Good work opens more orders." sub="You earn points on every order. Points set your level, and your level decides which services you can take." />
            <View style={{ borderTopWidth: 1, borderTopColor: rule }}>
              {[["New", "From 0 points", "Wash + Fold, next day"], ["Trusted", "From 200 points", "Adds Wash + Iron"], ["Star", "From 600 points", "Adds Express, the same-day service"]].map(([l, pts, w]) => (
                <View key={l} style={{ flexDirection: "row", gap: space.md, paddingVertical: space.md, borderBottomWidth: 1, borderBottomColor: rule }}>
                  <T weight="bold" style={{ width: 80 }}>{t(l)}</T><T color={colors.muted} style={{ width: 130 }}>{t(pts)}</T><T style={{ flex: 1 }}>{t(w)}</T>
                </View>
              ))}
            </View>
          </View>
          <View testID="points-table" style={{ flex: wide ? 1 : undefined, borderTopWidth: 2, borderTopColor: colors.onSurface }}>
            <T v="caption" weight="bold" color={colors.muted} style={{ letterSpacing: 1.2, textTransform: "uppercase", paddingVertical: space.sm, borderBottomWidth: 1, borderBottomColor: rule }}>{t("Points")}</T>
            {POINTS.map(([h, v, d]) => (
              <View key={h} style={{ flexDirection: "row", justifyContent: "space-between", paddingVertical: space.md, borderBottomWidth: 1, borderBottomColor: rule }}>
                <T>{t(h)}</T>
                <T weight="extrabold" color={d === "up" ? colors.success : colors.error}>{v}</T>
              </View>
            ))}
          </View>
        </View>
      </Section>

      {/* faq */}
      <Section>
        <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xl }}>
          <View style={{ flex: wide ? 1 : undefined }}>
            <Head n="07" label="Questions" title="Before you decide." sub={`${t("Not here? Call TezHelp support on")} ${prices.data?.support_phone || ""}.`} />
          </View>
          <View style={{ flex: wide ? 1.6 : undefined, borderTopWidth: 1, borderTopColor: rule }}>
            {FAQ.map(([q, a]) => {
              const on = open === q;
              return (
                <View key={q} testID="pro-faq-item" style={{ borderBottomWidth: 1, borderBottomColor: rule }}>
                  <Pressable accessibilityRole="button" accessibilityState={{ expanded: on }} onPress={() => setOpen(on ? "" : q)} style={{ minHeight: 60, paddingVertical: space.md, flexDirection: "row", alignItems: "center", gap: space.md }}>
                    <T weight="bold" style={{ flex: 1 }}>{t(q)}</T>
                    <Icon name={on ? "minus" : "plus"} size={18} color={colors.onSurface} />
                  </Pressable>
                  {on ? <View style={{ paddingBottom: space.lg }}><T color={colors.muted}>{t(a)}</T></View> : null}
                </View>
              );
            })}
          </View>
        </View>
      </Section>

      <Section>
        <View style={{ flexDirection: wide ? "row" : "column", alignItems: wide ? "center" : "flex-start", justifyContent: "space-between", gap: space.xl }}>
          <T weight="extrabold" style={{ fontSize: wide ? 40 : 30, lineHeight: wide ? 46 : 36, letterSpacing: -1, maxWidth: 640 }}>{t("Ready to apply?")}</T>
          <Button testID="pros-apply-3" title={t("Apply now")} onPress={apply} style={{ minWidth: 220 }} />
        </View>
      </Section>

      <View style={{ borderTopWidth: 1, borderTopColor: rule }}>
        <View style={{ maxWidth: 1160 + 2 * space.xl, width: "100%", alignSelf: "center", padding: space.xl, flexDirection: wide ? "row" : "column", justifyContent: "space-between", alignItems: wide ? "center" : "flex-start", gap: space.lg }}>
          <View style={{ gap: space.sm }}><Logo size={30} /><T v="caption" color={colors.muted}>{t("TezHelp · Laundry pickup and delivery · Gurugram")}</T></View>
          <View style={{ flexDirection: "row", gap: space.xl, flexWrap: "wrap" }}>
            {(["privacy", "terms", "refund"] as const).map((k) => <T key={k} v="caption" weight="bold" onPress={() => Linking.openURL(legalUrl(k))}>{t(LEGAL_LABEL[k])}</T>)}
          </View>
        </View>
      </View>
    </ScrollView>
  );
}
