import React, { useEffect, useRef, useState } from "react";
import { Animated, Easing, Pressable, View } from "react-native";
import { useRouter } from "expo-router";

import { track } from "@/src/analytics";
import { useT } from "@/src/i18n";
import { useWide } from "@/src/useWide";
import { useMinWeight, usePoll } from "@/src/laundry/kit";
import { FAQS, PROS, QUOTES } from "@/src/laundry/landing/content";
import { space, useTheme } from "@/src/theme";
import { api } from "@/src/api";
import { Button, Card, Icon, Input, T } from "@/src/ui";

export { Band as Wrap, Head, useRule } from "@/src/laundry/landing/template";
import { Accordion, Band as Wrap, FactRow, Head, Panel } from "@/src/laundry/landing/template";

const Initial = ({ name, size = 56, bg, fg }: { name: string; size?: number; bg: string; fg: string }) => (
  <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: bg, alignItems: "center", justifyContent: "center" }}>
    <T style={{ fontSize: size * 0.42, lineHeight: size * 0.5 }} weight="extrabold" color={fg}>{name[0]}</T>
  </View>
);

const PRO_FACTS: [string, string, string, "brand" | "aqua" | "sun" | "lilac"][] = [
  ["badge-check", "ID-verified", "Every Laundry Pro uploads ID and is approved by TezHelp before the first order.", "aqua"],
  ["map-pin", "From your area", "Each one takes orders only in their own pincode.", "sun"],
  ["star", "Rated by you", "You rate every order, and the rating stays on their profile.", "lilac"],
];

/** Who does the washing, stated plainly. Real profiles and quotes can be added to content.ts later; invented ones are not shown. */
export function ProsSection() {
  const { t } = useT();
  const router = useRouter();
  const wide = useWide(900);
  return (
    <Wrap tone="plum">
      <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xxl, alignItems: wide ? "center" : "stretch" }}>
        <View style={{ flex: wide ? 1 : undefined, gap: space.xl }}>
          <Head dark n="05" label="Laundry Pros" title="Your clothes go to someone from your area." sub="A Laundry Pro is a local person who washes, folds or irons, and delivers." />
          <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap", alignItems: "center" }}>
            <Button testID="pros-apply" variant="light" title={t("See how it works for Pros")} onPress={() => router.push("/pros")} />
            <T color="#FFFFFFCC">{t("You choose your hours and you are paid per kilo.")}</T>
          </View>
        </View>
        <View style={{ flex: wide ? 1 : undefined }}>
          <Panel tone="dark" style={{ gap: space.xl }}>
            {PRO_FACTS.map(([icon, h, b, a]) => <FactRow key={h} dark icon={icon} accent={a} title={h} body={b} />)}
          </Panel>
        </View>
      </View>
    </Wrap>
  );
}

/** A row of quotes that drifts left on its own, forever. It is drawn twice end to end so the loop has no seam. */
export function Testimonials() {
  const { colors } = useTheme();
  const { t } = useT();
  const x = useRef(new Animated.Value(0)).current;
  const [w, setW] = useState(0);
  const quotes = QUOTES.filter((q) => !q.sample);     // invented reviews are never shown
  const sample = false;
  useEffect(() => {
    if (!w) return;
    x.setValue(0);
    const loop = Animated.loop(Animated.timing(x, { toValue: -w, duration: Math.max(20000, w * 28), easing: Easing.linear, useNativeDriver: true }));
    loop.start();
    return () => loop.stop();
  }, [w, x]);
  if (!quotes.length) return null;
  const row = (key: string, measure?: boolean) => (
    <View key={key} onLayout={measure ? (e) => setW(e.nativeEvent.layout.width) : undefined} style={{ flexDirection: "row", gap: space.md, paddingRight: space.md }}>
      {quotes.map((q) => (
        <Card key={key + q.name} style={{ width: 300, gap: space.md }}>
          <View style={{ flexDirection: "row", gap: 2 }}>{[1, 2, 3, 4, 5].map((n) => <Icon key={n} name="star" size={16} color="#F4A62A" />)}</View>
          <T style={{ minHeight: 88 }}>“{t(q.text)}”</T>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <Initial name={q.name} size={36} bg={colors.brandTertiary} fg={colors.brandPrimary} />
            <View><T weight="bold">{q.name}</T><T v="caption" color={colors.muted}>{q.place} · {t("TezHelp customer")}</T></View>
          </View>
        </Card>
      ))}
    </View>
  );
  return (
    <View style={{ paddingVertical: space.xxl, gap: space.xl }}>
      <View style={{ paddingHorizontal: space.xl, width: "100%", alignItems: "center" }}><View style={{ maxWidth: 1160, width: "100%", gap: 6 }}>
        <T v="h1" style={{ fontSize: 28 }}>{t("People love getting their weekends back")}</T>
        <T color={colors.muted}>{t("What our customers say.")}</T>
      </View></View>
      <View testID="testimonials" style={{ overflow: "hidden" }}>
        <Animated.View style={{ flexDirection: "row", width: w ? w * 2 : undefined, transform: [{ translateX: x }] }}>
          {row("a", true)}
          {w ? row("b") : null}
        </Animated.View>
      </View>
      {sample ? <T v="caption" color={colors.muted} style={{ paddingHorizontal: space.xl, textAlign: "center" }}>{t("Sample feedback shown until we have our first reviews.")}</T> : null}
    </View>
  );
}

/** Questions grouped by topic; tap one to open it. */
export function FaqSection() {
  const { colors } = useTheme();
  const { t } = useT();
  const minWeight = useMinWeight();
  const offers = usePoll<any[]>("/laundry/pilot/offers", [], 600);
  const offerText = offers.data === null ? "Ask us about the current offer." : offers.data.length ? offers.data.map((o) => `Use code ${o.code} for ${o.title}.`).join(" ") : "There is no offer running right now.";
  const groups = Array.from(new Set(FAQS.map((f) => f.group)));
  const [group, setGroup] = useState(groups[0]);
  const [open, setOpen] = useState<string>("");
  const wide = useWide(900);
  return (
    <Wrap tone="blush">
      <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xl }}>
        <View style={{ flex: wide ? 1 : undefined }}>
          <Head n="06" label="Questions" title="Before you book" sub="Not here? Call us from the Help section in the app." />
        </View>
        <View style={{ flex: wide ? 1.6 : undefined, gap: space.lg }}>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
            {groups.map((g) => (
              <Pressable key={g} testID={`faq-group-${g}`} onPress={() => { setGroup(g); setOpen(""); }} style={{ paddingVertical: 8, paddingHorizontal: 16, borderRadius: 999, backgroundColor: group === g ? colors.brandPrimary : colors.card, borderWidth: 1, borderColor: group === g ? colors.brandPrimary : colors.border }}>
                <T v="small" weight="bold" color={group === g ? "#fff" : colors.onSurface}>{t(g)}</T>
              </Pressable>
            ))}
          </View>
          <View style={{ gap: space.sm }}>
            {FAQS.filter((f) => f.group === group).map((f) => <Accordion key={f.q} testID="faq-item" q={f.q} a={f.a.replace("{min}", minWeight).replace("{offers}", offerText)} open={open === f.q} onToggle={() => setOpen(open === f.q ? "" : f.q)} />)}
          </View>
        </View>
      </View>
    </Wrap>
  );
}


/** "Do you serve my area?" Anyone can check a pincode without signing in, and join the waitlist if nobody works there yet. */
export function PincodeCheck({ onOrder }: { onOrder: () => void }) {
  const { colors } = useTheme();
  const { t } = useT();
  const [pin, setPin] = useState("");
  const [mobile, setMobile] = useState("");
  const [state, setState] = useState<"idle" | "yes" | "no" | "joined">("idle");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [checked, setChecked] = useState("");
  const check = async () => {
    setErr(""); setBusy(true);
    try {
      const r = await api(`/laundry/availability?pincode=${pin}&src=landing`, { auth: false });
      setChecked(pin); setState(r.serviceable ? "yes" : "no"); track("find_location", { pincode: pin, serviceable: !!r.serviceable });
    } catch (e: any) { setErr(e.message || "Could not check right now. Please try again."); } finally { setBusy(false); }
  };
  const join = async () => {
    setErr(""); setBusy(true);
    try { await api("/laundry/waitlist", { auth: false, body: { pincode: checked, mobile } }); setState("joined"); track("generate_lead", { pincode: checked }); }
    catch (e: any) { setErr(e.message || "Could not add you. Please try again."); } finally { setBusy(false); }
  };
  return (
    <Panel testID="pincode-check" style={{ gap: space.md, maxWidth: 560, padding: space.lg }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}><Icon name="map-pin" size={18} color={colors.brandPrimary} /><T weight="bold">{t("Do we serve your area?")}</T></View>
      <View style={{ flexDirection: "row", gap: space.sm, alignItems: "flex-end" }}>
        <View style={{ flex: 1 }}>
          <Input value={pin} onChangeText={(v) => { setPin(v.replace(/\D/g, "").slice(0, 6)); setState("idle"); setErr(""); }} keyboardType="number-pad" placeholder={t("Enter your pincode")} onSubmitEditing={() => pin.length === 6 && check()} testID="landing-pincode" />
        </View>
        <Button testID="landing-check" title={t("Check")} loading={busy && state === "idle"} disabled={!/^[1-9]\d{5}$/.test(pin)} onPress={check} />
      </View>
      {state === "yes" ? (
        <View style={{ gap: space.sm }} testID="landing-yes">
          <T weight="bold" color={colors.success}>{t("Good news! Laundry Pros work in {pin}.", { pin: checked })}</T>
          <Button testID="landing-order" title={t("Start your order")} onPress={onOrder} style={{ alignSelf: "flex-start" }} />
        </View>
      ) : null}
      {state === "no" ? (
        <View style={{ gap: space.sm }} testID="landing-no">
          <T weight="bold" color={colors.warning}>{t("We are not in {pin} yet.", { pin: checked })}</T>
          <T color={colors.muted}>{t("Leave your mobile number and we will message you the moment a Laundry Pro starts there.")}</T>
          <Input value={mobile} onChangeText={setMobile} keyboardType="phone-pad" placeholder={t("Mobile number")} testID="landing-mobile" />
          <Button testID="landing-join" title={t("Add me to the waitlist")} loading={busy} disabled={mobile.replace(/\D/g, "").length < 10} onPress={join} style={{ alignSelf: "flex-start" }} />
        </View>
      ) : null}
      {state === "joined" ? <T weight="bold" color={colors.success} testID="landing-joined">{t("You are on the list for {pin}. We will message you.", { pin: checked })}</T> : null}
      {err ? <T v="small" color={colors.error}>{err}</T> : null}
    </Panel>
  );
}
