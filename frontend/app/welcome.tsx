import React from "react";
import { Linking, Platform, Pressable, ScrollView, View } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { track } from "@/src/analytics";
import { useT } from "@/src/i18n";
import { PIECE_GRAMS, minWeightText, rupees, usePoll } from "@/src/laundry/kit";
import { FaqSection, PincodeCheck, ProsSection, Testimonials } from "@/src/laundry/landing/sections";
import { Band, Chip, CtaBand, FactRow, FeatureCard, Head, NavBar, Panel, SiteFooter, gradient } from "@/src/laundry/landing/template";
import { elevation, palette, radius, space, type, useTheme } from "@/src/theme";
import { Button, Icon, T } from "@/src/ui";
import { HairlineFigure } from "@/src/laundry/landing/HairlineFigure";

import { useWide } from "@/src/useWide";

const STEPS: [string, string, string, string, "brand" | "aqua" | "sun" | "lilac"][] = [
  ["01", "calendar-check", "Book", "Pick wash + fold, wash + iron or ironing, roughly how much, and a pickup time. The estimate is paid from your TezHelp wallet.", "brand"],
  ["02", "truck", "Pickup", "A Laundry Pro from your area collects the bag at the time you chose. Pickup is free on every order.", "aqua"],
  ["03", "scale", "Weighing", "They weigh your clothes on a scale at your door when they collect them, and send you the photo. You pay for the real weight.", "sun"],
  ["04", "package-check", "Delivery", "Clean, folded clothes by 8\u00A0pm the next day. Express orders come back the same day, and Tez ironing within 120 minutes of pickup.", "lilac"],
];
const COMMIT: [string, string, string, "brand" | "aqua" | "sun" | "lilac"][] = [
  ["badge-check", "You can see who has your clothes", "The name, rating and level of your Laundry Pro are on the order. You rate every order.", "aqua"],
  ["hand-coins", "No subscription", "You pay by the kilo, or by the piece for ironing. Pickup and delivery are free on every order.", "sun"],
  ["refresh-cw", "A problem with your order", "Tell us within 48 hours. We wash it again for free, or pay for damage up to ₹2,000.", "brand"],
  ["clock", "A late delivery", "Next-day orders that arrive late get ₹50 credit. Late express orders get the express extra back.", "lilac"],
];

/** "10:00" -> "10 am", "21:00" -> "9 pm". */
const hourText = (hm?: string) => { const h = parseInt((hm || "0").split(":")[0], 10); return `${h % 12 || 12} ${h < 12 ? "am" : "pm"}`; };

/** Three ways to order, straight under the hero. */
function OfferStrip({ onPress }: { onPress: () => void }) {
  const { colors } = useTheme();
  const { t } = useT();
  const wide = useWide(900);
  const prices = usePoll<any>("/laundry/prices", [], 600);
  const p = prices.data?.prices;
  const tiles: [string, string, string, string, string, "aqua" | "brand" | "sun"][] = [
    ["shirt", "Wash + Fold", "Washed, dried, folded", p ? `${rupees(p.wash_fold.next_day.customer)}` : "", "/kg · back by 8 pm next day", "aqua"],
    ["sparkles", "Wash + Iron", "Washed, dried, ironed", p ? `${rupees(p.wash_iron.next_day.customer)}` : "", "/kg · back by 8 pm next day", "brand"],
    ["zap", "Ironing only", "Your clean clothes, ironed", p?.iron_piece ? `${rupees(p.iron_piece.next_day.customer)}` : "", p?.iron_piece?.tez ? `/piece · Tez ${rupees(p.iron_piece.tez.customer)} in 120 min` : "/piece", "sun"],
  ];
  return (
    <View testID="offer-strip" style={{ flexDirection: wide ? "row" : "column", gap: space.md }}>
      {tiles.map(([icon, name, tag, price, unit, a]) => (
        <Pressable key={name} onPress={onPress} style={[{ flex: wide ? 1 : undefined, backgroundColor: colors.card, borderRadius: radius.xl, padding: space.lg, flexDirection: "row", alignItems: "center", gap: space.lg, borderWidth: 1, borderColor: colors.border }, elevation.md]}>
          <View style={{ width: 52, height: 52, borderRadius: 16, backgroundColor: a === "aqua" ? colors.aquaMid : a === "sun" ? colors.sunMid : colors.blushMid, alignItems: "center", justifyContent: "center" }}><Icon name={icon as any} size={26} color={a === "aqua" ? colors.aquaInk : a === "sun" ? colors.sunInk : colors.brandInk} /></View>
          <View style={{ flex: 1, gap: 2 }}>
            <T v="h3">{t(name)}</T>
            <T v="caption" color={colors.muted}>{t(tag)}</T>
            <View style={{ flexDirection: "row", alignItems: "baseline", gap: 6, flexWrap: "wrap" }}>
              <T weight="extrabold" style={{ fontSize: 24, lineHeight: 30, letterSpacing: -0.5 }}>{price}</T>
              <T v="caption" color={colors.muted}>{t(unit)}</T>
            </View>
          </View>
          <Icon name="chevron-right" size={22} color={colors.muted} />
        </Pressable>
      ))}
    </View>
  );
}

/** Tez: the ironing that comes back in 120 minutes, with the hours it runs. */
function TezBand({ onPress }: { onPress: () => void }) {
  const { t } = useT();
  const wide = useWide(900);
  const prices = usePoll<any>("/laundry/prices", [], 600);
  const d = prices.data, tez = d?.prices?.iron_piece?.tez;
  const hours = d?.tez_hours ? `${hourText(d.tez_hours.from)} to ${hourText(d.tez_hours.to)}` : "10 am to 9 pm";
  const mins = d?.tez_minutes ?? 120;
  const lo = (d?.min_order_grams?.iron_piece?.tez ?? 1250) / PIECE_GRAMS, hi = d?.max_pieces?.tez ?? 15;
  return (
    <Band tone="brand" style={{ ...gradient(135, palette.raspberry[500], palette.raspberry[800] || palette.raspberry[700]) }}>
      <View testID="tez-band" style={{ flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xxl, alignItems: wide ? "center" : "stretch" }}>
        <View style={{ flex: 1, gap: space.lg }}>
          <Head dark accent="sun" label="Tez ironing" title={`Ironed and back in ${mins} minutes.`} sub="For the shirts you need today. A Pro collects them, irons them and brings them back, all within two hours of pickup." />
          <Button testID="start-tez" variant="light" title={t("Book Tez ironing")} onPress={onPress} style={{ minWidth: 220, alignSelf: "flex-start" }} />
        </View>
        <View style={{ flex: 1, gap: space.xl }}>
          <FactRow dark accent="sun" icon="clock" title={`Pickups ${hours}`} body="Choose the hour that suits you, today or tomorrow." />
          <FactRow dark accent="aqua" icon="zap" title={`Back within ${mins} minutes of pickup`} body="The clock starts when the Pro collects your clothes." />
          <FactRow dark accent="lilac" icon="hand-coins" title={tez ? `${rupees(tez.customer)} a piece` : "By the piece"} body={`${lo} to ${hi} pieces in one order. Free pickup and delivery.`} />
        </View>
      </View>
    </Band>
  );
}

const TAGLINE: Record<string, string> = { "Wash + Fold": "Washed, dried and folded", "Wash + Iron": "Washed, dried and ironed", "Iron only": "Your clean clothes, ironed" };

/** The price list as three cards. The numbers come from the same prices the app charges. */
function PriceCards() {
  const { colors } = useTheme();
  const { t } = useT();
  const wide = useWide(900);
  const prices = usePoll<any>("/laundry/prices", [], 600);
  const offers = usePoll<any[]>("/laundry/pilot/offers", [], 600);
  const p = prices.data?.prices;
  const rows: [string, string, any, "brand" | "aqua"][] = p ? [["Wash + Fold", "shirt", p.wash_fold, "aqua"], ["Wash + Iron", "sparkles", p.wash_iron, "brand"], ...(p.iron_piece ? [["Iron only", "shirt", p.iron_piece, "aqua"]] : [])] as any : [];
  return (
    <View testID="price-table" style={{ gap: space.md }}>
      <View style={{ flexDirection: wide ? "row" : "column", gap: space.lg }}>
        {rows.map(([name, icon, r, a]) => (
          <Panel key={name} style={{ flex: wide ? 1 : undefined, gap: space.lg }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <View style={{ width: 44, height: 44, borderRadius: 14, backgroundColor: a === "aqua" ? colors.aquaMid : colors.blushMid, alignItems: "center", justifyContent: "center" }}><Icon name={icon as any} size={22} color={a === "aqua" ? colors.aquaInk : colors.brandInk} /></View>
              <View style={{ flex: 1 }}>
                <T v="h2">{t(name)}</T>
                <T v="caption" color={colors.muted}>{t(TAGLINE[name] || "")}</T>
              </View>
            </View>
            <View style={{ flexDirection: "row", gap: space.md }}>
              <View style={{ flex: 1, backgroundColor: colors.surface, borderRadius: radius.lg, padding: space.lg, gap: 2 }}>
                <T v="caption" weight="bold" color={colors.muted} style={{ textTransform: "uppercase", letterSpacing: 1 }}>{t("Next day")}</T>
                <View style={{ flexDirection: "row", alignItems: "baseline", gap: 6 }}><T weight="extrabold" style={{ fontSize: 34, lineHeight: 40, letterSpacing: -1 }}>{rupees(r.next_day.customer)}</T><T color={colors.muted} style={{ fontSize: 14 }}>{r.tez ? "/piece" : t("per kg")}</T></View>
              </View>
              <View style={{ flex: 1, backgroundColor: colors.sunSoft, borderRadius: radius.lg, padding: space.lg, gap: 2 }}>
                <T v="caption" weight="bold" color={colors.sunInk} style={{ textTransform: "uppercase", letterSpacing: 1 }}>{t("Same day")}</T>
                <View style={{ flexDirection: "row", alignItems: "baseline", gap: 6 }}><T weight="extrabold" style={{ fontSize: 34, lineHeight: 40, letterSpacing: -1 }}>{rupees(r.express.customer)}</T><T color={colors.muted} style={{ fontSize: 14 }}>{r.tez ? "/piece" : t("per kg")}</T></View>
              </View>
            </View>
            {name !== "Iron only" ? <T v="caption" color={colors.muted}>{t("Minimum order {min}. Weighed at your door.", { min: minWeightText(prices.data) })}</T> : null}
            {r.tez ? (
              <View testID="price-tez" style={{ backgroundColor: colors.blushMid, borderRadius: radius.lg, padding: space.lg, flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space.md }}>
                <View style={{ flex: 1 }}>
                  <T v="caption" weight="bold" color={colors.brandInk} style={{ textTransform: "uppercase", letterSpacing: 1 }}>{t("Tez")}</T>
                  <T color={colors.muted} style={{ fontSize: 14 }}>{t("Back in 120 minutes")}</T>
                </View>
                <View style={{ flexDirection: "row", alignItems: "baseline", gap: 6 }}><T weight="extrabold" style={{ fontSize: 34, lineHeight: 40, letterSpacing: -1 }}>{rupees(r.tez.customer)}</T><T color={colors.muted} style={{ fontSize: 14 }}>/piece</T></View>
              </View>
            ) : null}
          </Panel>
        ))}
        {!p ? <View style={{ height: 180, flex: 1 }} /> : null}
      </View>
      <T v="caption" color={colors.muted} style={{ lineHeight: 18 }}>{t("Washing: weight at pickup, rounded up to the next half kilo, minimum order {min}. Ironing: counted at pickup, minimum {pcs} pieces ({tez} for Tez). Pickup and delivery are free. Taxes and a small platform fee are added at checkout and shown before you confirm. {offer}", { min: minWeightText(prices.data), pcs: (prices.data?.min_order_grams?.iron_piece?.next_day ?? 3750) / PIECE_GRAMS, tez: (prices.data?.min_order_grams?.iron_piece?.tez ?? 1250) / PIECE_GRAMS, offer: !offers.data?.length ? "" : `New here? Code ${offers.data[0].code} takes ${offers.data[0].title}.` })}</T>
    </View>
  );
}

/** Soft coloured shapes behind the hero. */
function Blobs() {
  const { colors } = useTheme();
  return (
    <View pointerEvents="none" style={{ position: "absolute", top: 0, left: 0, right: 0, bottom: 0, overflow: "hidden" }}>
      <View style={{ position: "absolute", width: 520, height: 520, borderRadius: 260, right: -120, top: -140, backgroundColor: colors.aquaMid, opacity: 0.5 }} />
      <View style={{ position: "absolute", width: 360, height: 360, borderRadius: 180, left: -140, bottom: -160, backgroundColor: colors.sunMid, opacity: 0.45 }} />
      <View style={{ position: "absolute", width: 220, height: 220, borderRadius: 110, right: "38%", bottom: -120, backgroundColor: colors.blushMid, opacity: 0.8 }} />
    </View>
  );
}

/** Landing page for people who are not signed in. */
export default function Welcome() {
  const { colors } = useTheme();
  const { t } = useT();
  const router = useRouter();
  const pilot = usePoll<any>("/laundry/pilot/info", [], 600);
  const wide = useWide(900);
  const pilotOn = pilot.data?.mode === "pilot";                 // set in Admin > Settings > Ordering
  const startOrder = () => (pilotOn ? router.push("/order") : router.push({ pathname: "/auth/login", params: { next: "/home" } }));
  const i = wide ? 1 : 0;

  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }}>
      <NavBar
        links={[{ label: "Prices", onPress: () => {} }, { label: "Become a Laundry Pro", testID: "nav-pro", onPress: () => router.push("/pros") }]}
        action={{ label: "Log in", testID: "nav-login", onPress: () => router.push("/auth/login") }}
      />

      {/* hero */}
      <Band first pad={1.5} decor={<Blobs />} style={{ backgroundColor: colors.blushSoft, ...gradient(180, palette.raspberry[50], palette.cream[100]) }}>
        <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xxl, alignItems: wide ? "center" : "stretch" }}>
          <View style={{ flex: wide ? 1.25 : undefined, gap: space.xl }}>
            <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
              <Chip icon="map-pin" label={t("Gurugram")} accent="brand" />
              <Chip icon="badge-check" label={t("ID-verified Pros")} accent="aqua" />
              <Chip icon="zap" label={t("Ironing in 120 minutes")} accent="sun" />
            </View>
            <T weight="extrabold" style={{ fontSize: type.hero.size[i], lineHeight: type.hero.line[i], letterSpacing: type.hero.track[i] }}>
              {t("Your laundry, back by")} <T weight="extrabold" color={colors.brandPrimary} style={{ fontSize: type.hero.size[i], lineHeight: type.hero.line[i], letterSpacing: type.hero.track[i] }}>{t("8\u00A0pm the next day.")}</T>
            </T>
            <T color={colors.muted} style={{ fontSize: 18, lineHeight: 28, maxWidth: 560 }}>{t("Book a pickup and a verified person from your area collects your clothes, washes them, folds or irons them and brings them back. Pickup and delivery are free. You pay by the kilo, on the weight shown on a scale, or by the piece for ironing. Need shirts ironed fast? Tez brings them back in 120 minutes.")}</T>
            <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
              <Button testID="start-order" title={t("Start your order")} onPress={startOrder} style={{ minWidth: 200 }} />
              {!pilotOn ? <Button testID="hero-login" variant="outline" title={t("Log in")} onPress={() => router.push("/auth/login")} /> : null}
              {pilotOn && pilot.data?.whatsapp_url ? <Button testID="order-whatsapp" variant="outline" title={t("Order on WhatsApp")} onPress={() => { track("whatsapp_click", { source: "welcome" }); Platform.OS === "web" ? window.open(pilot.data.whatsapp_url, "_blank") : Linking.openURL(pilot.data.whatsapp_url); }} /> : null}
            </View>
            <PincodeCheck onOrder={startOrder} />
          </View>
          {wide ? (
            <View style={{ flex: 1 }}>
              <View style={[{ backgroundColor: colors.card, borderRadius: radius.xxl, padding: space.xl, borderWidth: 1, borderColor: colors.aquaMid }, elevation.lg]}>
                <HairlineFigure figure="basket" plate={colors.card} ink={colors.brandInk} label={t("A wire laundry basket that tilts toward your pointer")} />
                <View style={{ position: "absolute", left: -20, top: 36 }}><Chip icon="truck" label={t("Free pickup and delivery")} accent="aqua" /></View>
                <View style={{ position: "absolute", right: -16, bottom: 48 }}><Chip icon="clock" label={t("Back by 8 pm")} accent="sun" /></View>
              </View>
            </View>
          ) : null}
        </View>
      </Band>

      <Band tone="base" pad={0.9}><OfferStrip onPress={startOrder} /></Band>

      {/* prices */}
      <Band tone="aqua">
        <Head accent="aqua" label="Prices" title="Washing by the kilo. Ironing by the piece." sub="Pickup and delivery are free on every order." />
        <PriceCards />
      </Band>

      <TezBand onPress={startOrder} />

      {/* how it works */}
      <Band tone="base">
        <Head label="How it works" title="Four steps, from your door and back." />
        <View style={{ flexDirection: wide ? "row" : "column", gap: space.lg }}>
          {STEPS.map(([n, icon, h, b, a]) => <FeatureCard key={n} step={n} icon={icon} accent={a} title={h} body={b} style={{ flex: 1 }} />)}
        </View>
      </Band>

      {/* commitments */}
      <Band tone="lilac">
        <Head accent="lilac" label="Our terms" title="What we commit to." sub="Plain terms, written down before you book." />
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.lg }}>
          {COMMIT.map(([icon, h, b, a]) => <FeatureCard key={h} icon={icon} accent={a} title={h} body={b} style={{ flexBasis: wide ? "47%" : "100%", flexGrow: 1 }} />)}
        </View>
      </Band>

      <ProsSection />
      <Testimonials />
      <FaqSection />

      <CtaBand title="Check your pincode, then book a pickup." sub="Free pickup and delivery. Washing by the kilo, ironing by the piece, Tez ironing back in 120 minutes." button="Start your order" buttonTestID="start-order-2" onPress={startOrder} />
      <SiteFooter />
    </ScrollView>
  );
}
