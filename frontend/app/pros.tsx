import React, { useState } from "react";
import { ScrollView, View } from "react-native";
import { useRouter } from "expo-router";

import { useT } from "@/src/i18n";
import { Stepper, rupees, usePoll } from "@/src/laundry/kit";
import { Accordion, Band, Chip, CtaBand, FactRow, FeatureCard, Head, IconBadge, NavBar, Panel, SiteFooter, gradient } from "@/src/laundry/landing/template";
import { elevation, palette, radius, space, type, useTheme } from "@/src/theme";
import { Button, T } from "@/src/ui";
import { useWide } from "@/src/useWide";

type A = "brand" | "aqua" | "sun" | "lilac";
const DAY_ICON: [string, A][] = [["bell", "brand"], ["lock-open", "aqua"], ["truck", "sun"], ["scale", "lilac"], ["washing-machine", "aqua"], ["package-check", "brand"], ["wallet", "sun"]];
const NEED_ICON: [string, A][] = [["smartphone", "brand"], ["washing-machine", "aqua"], ["scale", "sun"], ["id-card", "lilac"], ["indian-rupee", "aqua"], ["map-pin", "brand"]];
const LEVELS: [string, string, string, string, A][] = [
  ["New", "From 0 points", "Wash + Fold, next day", "shield", "aqua"],
  ["Trusted", "From 200 points", "Adds Wash + Iron", "badge-check", "sun"],
  ["Star", "From 600 points", "Adds Express, the same-day service", "star", "brand"],
];

const DAY: [string, string][] = [
  ["An offer arrives", "You see the pincode and distance, not the address. Next-day offers stay open for 15 minutes and express offers for 5, so accept only what you can do."],
  ["You accept, then you see the address", "After you accept you get the full address, the landmark and a map link, and a chat opens with the customer."],
  ["Pickup", "Collect the bag in the slot the customer chose. Pickup windows run 7 to 11 am and 5 to 9 pm. Tez ironing pickups run from 10 am to 9 pm, and those clothes go back within 120 minutes of pickup."],
  ["Weigh on a scale and take a photo", "Weigh the clothes at the customer's door when you pick them up, and photograph the scale. The customer sees the photo and pays for the real weight only."],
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
  const router = useRouter();
  const wide = useWide(900);
  const prices = usePoll<any>("/laundry/prices", [], 600);
  const [kg, setKg] = useState(20);
  const [days, setDays] = useState(5);
  const [open, setOpen] = useState("");
  const p = prices.data?.prices;
  const apply = () => router.push("/auth/pro");
  const rows: [string, string, any][] = p ? [["Wash + Fold", "shirt", p.wash_fold], ["Wash + Iron", "sparkles", p.wash_iron], ...(p.iron_piece ? [["Iron only", "shirt", p.iron_piece]] : [])] as any : [];
  const rate = p ? p.wash_fold.next_day.pro : 0;
  const i = wide ? 1 : 0;
  const two = { flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xl } as const;
  const grid = { flexDirection: "row", flexWrap: "wrap", gap: space.lg } as const;

  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }}>
      <NavBar
        links={[{ label: "For customers", testID: "pros-nav-customers", onPress: () => router.push("/welcome") }]}
        action={{ label: "Apply now", testID: "pros-nav-apply", onPress: apply, solid: true }}
      />

      {/* hero */}
      <Band first pad={1.5} decor={<View pointerEvents="none" style={{ position: "absolute", top: 0, left: 0, right: 0, bottom: 0, overflow: "hidden" }}>
        <View style={{ position: "absolute", width: 480, height: 480, borderRadius: 240, right: -100, top: -160, backgroundColor: colors.sunMid, opacity: 0.7 }} />
        <View style={{ position: "absolute", width: 320, height: 320, borderRadius: 160, left: -120, bottom: -150, backgroundColor: colors.aquaMid, opacity: 0.7 }} />
      </View>} style={{ ...gradient(180, palette.aqua[50], palette.cream[100]) }}>
        <View style={{ ...two, alignItems: wide ? "center" : "stretch" }}>
          <View style={{ flex: wide ? 1.25 : undefined, gap: space.xl }}>
            <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
              <Chip icon="badge-check" label={t("Joining is free")} accent="aqua" />
              <Chip icon="indian-rupee" label={t("Paid per kilo")} accent="sun" />
            </View>
            <T weight="extrabold" style={{ fontSize: type.hero.size[i] - 4, lineHeight: type.hero.line[i] - 4, letterSpacing: type.hero.track[i] }}>
              {t("Wash clothes for people in your area and get")} <T weight="extrabold" color={colors.aquaInk} style={{ fontSize: type.hero.size[i] - 4, lineHeight: type.hero.line[i] - 4, letterSpacing: type.hero.track[i] }}>{t("paid per kilo.")}</T>
            </T>
            <T color={colors.muted} style={{ fontSize: 18, lineHeight: 28, maxWidth: 560 }}>{t("TezHelp sends you orders from your own pincode and takes the payment. You pick up and weigh at the door, wash, fold or iron, and deliver. Joining is free. Read how it works here, then apply when you are sure.")}</T>
            <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
              <Button testID="pros-hero-apply" title={t("Apply now")} onPress={apply} style={{ minWidth: 200 }} />
              <Button testID="pros-hero-login" variant="outline" title={t("I already applied")} onPress={() => router.push("/auth/login")} />
            </View>
          </View>
          <View testID="pro-rates" style={{ flex: wide ? 1 : undefined }}>
            <Panel style={{ gap: space.lg }}>
              <T v="caption" weight="bold" color={colors.muted} style={{ letterSpacing: 1.2, textTransform: "uppercase" }}>{t("You earn per kg")}</T>
              {rows.map(([name, icon, r]) => (
                <View key={name} style={{ gap: space.sm }}>
                  <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}><IconBadge icon={icon} accent={name === "Wash + Fold" ? "aqua" : "brand"} size={36} /><T v="h3">{t(name)}</T></View>
                  <View style={{ flexDirection: "row", gap: space.md }}>
                    <View style={{ flex: 1, backgroundColor: colors.surface, borderRadius: radius.md, padding: space.md }}>
                      <T v="caption" weight="bold" color={colors.muted} style={{ textTransform: "uppercase", letterSpacing: 1 }}>{t("Next day")}</T>
                      <T weight="extrabold" style={{ fontSize: 28, lineHeight: 34, letterSpacing: -0.8 }}>{rupees(r.next_day.pro)}</T>
                    </View>
                    <View style={{ flex: 1, backgroundColor: colors.sunSoft, borderRadius: radius.md, padding: space.md }}>
                      <T v="caption" weight="bold" color={colors.sunInk} style={{ textTransform: "uppercase", letterSpacing: 1 }}>{t("Same day")}</T>
                      <T weight="extrabold" style={{ fontSize: 28, lineHeight: 34, letterSpacing: -0.8 }}>{rupees(r.express.pro)}</T>
                    </View>
                  </View>
                </View>
              ))}
              {!p ? <View style={{ height: 160 }} /> : null}
              <T v="caption" color={colors.muted} style={{ lineHeight: 18 }}>{t("These are today's rates, after TezHelp's share. Tips are on top and all yours. Wash + Iron opens at the Trusted level and Express at the Star level.")}</T>
            </Panel>
          </View>
        </View>
      </Band>

      {/* earnings example */}
      <Band tone="sun">
        <View style={{ ...two, alignItems: wide ? "center" : "stretch" }}>
          <View style={{ flex: wide ? 1 : undefined }}>
            <Head accent="sun" label="Earnings" title="Work out what a week could look like." sub="Pick how many kilos you could wash on a working day and how many days you would work." />
          </View>
          <Panel testID="earn-calc" style={{ flex: wide ? 1.2 : undefined, gap: space.xl }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.md }}>
              <T weight="bold">{t("Kilos on a working day")}</T>
              <Stepper value={kg} onChange={setKg} min={5} max={60} step={5} unit="kg" />
            </View>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.md }}>
              <T weight="bold">{t("Working days a week")}</T>
              <Stepper value={days} onChange={setDays} min={1} max={7} step={1} unit={t("days")} />
            </View>
            <View style={{ backgroundColor: colors.brandPrimary, ...gradient(135, palette.raspberry[500], palette.raspberry[700]), borderRadius: radius.lg, padding: space.xl, gap: 4 }}>
              <T color="#FFFFFFD9">{t("Wash + Fold, next day, at {rate} per kg", { rate: rupees(rate) })}</T>
              <T testID="earn-week" weight="extrabold" color="#fff" style={{ fontSize: wide ? 48 : 36, lineHeight: wide ? 54 : 42, letterSpacing: -1 }}>{p ? rupees(rate * kg * days) : "…"} <T color="#FFFFFFD9" style={{ fontSize: 17 }}>{t("a week")}</T></T>
            </View>
            <T v="caption" color={colors.muted}>{t("That is {kg} kg × {days} days × {rate}. It is an example, not a promise: how many orders you get depends on the customers in your pincode.", { kg, days, rate: rupees(rate) })}</T>
          </Panel>
        </View>
      </Band>

      {/* a day on the job */}
      <Band tone="base">
        <Head label="The work" title="What one order looks like." />
        <View style={grid}>
          {DAY.map(([h, b], n) => <FeatureCard key={h} step={String(n + 1).padStart(2, "0")} icon={DAY_ICON[n][0]} accent={DAY_ICON[n][1]} title={h} body={b} style={{ flexBasis: wide ? "30%" : "100%", flexGrow: 1 }} />)}
        </View>
      </Band>

      {/* what you need */}
      <Band tone="aqua">
        <Head accent="aqua" label="Before you apply" title="What you need to have." />
        <Panel style={{ ...grid, padding: space.xl, gap: space.xl }}>
          {NEED.map(([h, b], n) => <View key={h} style={{ flexBasis: wide ? "46%" : "100%", flexGrow: 1 }}><FactRow icon={NEED_ICON[n][0]} accent={NEED_ICON[n][1]} title={h} body={b} /></View>)}
        </Panel>
      </Band>

      {/* sign-up steps */}
      <Band tone="plum">
        <Head dark label="Getting started" title="From sign-up to your first order." />
        <View style={{ flexDirection: wide ? "row" : "column", gap: space.md }}>
          {SIGNUP.map(([n, b]) => (
            <Panel key={n} tone="dark" style={{ flex: 1, gap: space.sm, padding: space.lg }}>
              <T weight="extrabold" color={colors.sunMid} style={{ fontSize: 30, lineHeight: 34 }}>{n}</T>
              <T color="#fff">{t(b)}</T>
            </Panel>
          ))}
        </View>
        <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap", alignItems: "center" }}>
          <Button testID="pros-apply-2" variant="light" title={t("Apply now")} onPress={apply} />
          <T color="#FFFFFFCC">{t("Have your Aadhaar and PAN ready to photograph.")}</T>
        </View>
      </Band>

      {/* levels and points */}
      <Band tone="lilac">
        <Head accent="lilac" label="Levels" title="Good work opens more orders." sub="You earn points on every order. Points set your level, and your level decides which services you can take." />
        <View style={two}>
          <View style={{ flex: wide ? 1 : undefined, gap: space.md }}>
            {LEVELS.map(([l, pts, w, icon, a]) => (
              <Panel key={l} style={{ flexDirection: "row", alignItems: "center", gap: space.lg, padding: space.lg }}>
                <IconBadge icon={icon} accent={a} />
                <View style={{ flex: 1 }}><T v="h3">{t(l)} <T color={colors.muted} style={{ fontSize: 14 }}>· {t(pts)}</T></T><T color={colors.muted}>{t(w)}</T></View>
              </Panel>
            ))}
          </View>
          <Panel testID="points-table" style={{ flex: wide ? 1 : undefined, gap: 0, padding: space.lg }}>
            <T v="caption" weight="bold" color={colors.muted} style={{ letterSpacing: 1.2, textTransform: "uppercase", paddingBottom: space.sm }}>{t("Points")}</T>
            {POINTS.map(([h, v, d]) => (
              <View key={h} style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingVertical: space.md, borderTopWidth: 1, borderTopColor: colors.border }}>
                <T>{t(h)}</T>
                <View style={{ backgroundColor: d === "up" ? colors.aquaSoft : colors.errorSoft, borderRadius: 999, paddingHorizontal: 12, paddingVertical: 4 }}><T weight="extrabold" color={d === "up" ? colors.aquaInk : colors.error}>{v}</T></View>
              </View>
            ))}
          </Panel>
        </View>
      </Band>

      {/* faq */}
      <Band tone="blush">
        <View style={two}>
          <View style={{ flex: wide ? 1 : undefined }}>
            <Head label="Questions" title="Before you decide." sub={`${t("Not here? Call TezHelp support on")} ${prices.data?.support_phone || ""}.`} />
          </View>
          <View style={{ flex: wide ? 1.6 : undefined, gap: space.sm }}>
            {FAQ.map(([q, a]) => <Accordion key={q} testID="pro-faq-item" q={q} a={a} open={open === q} onToggle={() => setOpen(open === q ? "" : q)} />)}
          </View>
        </View>
      </Band>

      <CtaBand title="Ready to apply?" sub="Joining is free. Have your Aadhaar and PAN ready." button="Apply now" buttonTestID="pros-apply-3" onPress={apply} />
      <SiteFooter />
    </ScrollView>
  );
}
