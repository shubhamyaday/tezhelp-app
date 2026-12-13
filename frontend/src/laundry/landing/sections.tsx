import React, { useEffect, useRef, useState } from "react";
import { Animated, Easing, Pressable, View } from "react-native";
import { useRouter } from "expo-router";

import { useT } from "@/src/i18n";
import { useWide } from "@/src/useWide";
import { FAQS, PROS, QUOTES } from "@/src/laundry/landing/content";
import { radius, space, useTheme } from "@/src/theme";
import { api } from "@/src/api";
import { Button, Card, Icon, Input, T } from "@/src/ui";

/** One hairline colour for the whole page: the ink colour at low strength, so rules read as drawn lines, not borders. */
export const useRule = () => { const { colors } = useTheme(); return colors.onSurface + "2E"; };

export function Wrap({ children, tone, first }: { children: React.ReactNode; tone?: "plum"; first?: boolean }) {
  const { colors } = useTheme();
  const rule = useRule();
  const dark = tone === "plum";
  return (
    <View style={{ backgroundColor: dark ? colors.surfaceInverse : "transparent", paddingVertical: space.xxl * 1.5, paddingHorizontal: space.xl, borderTopWidth: first ? 0 : 1, borderTopColor: dark ? "#FFFFFF33" : rule }}>
      <View style={{ maxWidth: 1160, width: "100%", alignSelf: "center", gap: space.xxl }}>{children}</View>
    </View>
  );
}

/** Section label (small caps, numbered) over a heading. */
export function Head({ n, label, title, sub, dark }: { n: string; label: string; title: string; sub?: string; dark?: boolean }) {
  const { colors } = useTheme();
  const { t } = useT();
  const wide = useWide(900);
  return (
    <View style={{ gap: space.md, maxWidth: 760 }}>
      <T v="caption" weight="bold" color={dark ? "#FFFFFFA6" : colors.muted} style={{ letterSpacing: 1.4, textTransform: "uppercase" }}>{n}  {t(label)}</T>
      <T weight="extrabold" color={dark ? "#fff" : colors.onSurface} style={{ fontSize: wide ? 40 : 30, lineHeight: wide ? 46 : 36, letterSpacing: -1 }}>{t(title)}</T>
      {sub ? <T color={dark ? "#FFFFFFCC" : colors.muted} style={{ fontSize: 17, lineHeight: 26 }}>{t(sub)}</T> : null}
    </View>
  );
}

const Initial = ({ name, size = 56, bg, fg }: { name: string; size?: number; bg: string; fg: string }) => (
  <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: bg, alignItems: "center", justifyContent: "center" }}>
    <T style={{ fontSize: size * 0.42, lineHeight: size * 0.5 }} weight="extrabold" color={fg}>{name[0]}</T>
  </View>
);

const PRO_FACTS: [string, string][] = [
  ["ID-verified", "Every Laundry Pro uploads ID and is approved by TezHelp before the first order."],
  ["From your area", "Each one takes orders only in their own pincode."],
  ["Rated by you", "You rate every order, and the rating stays on their profile."],
];

/** Who does the washing, stated plainly. Real profiles and quotes can be added to content.ts later; invented ones are not shown. */
export function ProsSection() {
  const { colors } = useTheme();
  const { t } = useT();
  const router = useRouter();
  const wide = useWide(900);
  return (
    <Wrap tone="plum">
      <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xxl }}>
        <View style={{ flex: wide ? 1 : undefined, gap: space.xl }}>
          <Head dark n="04" label="Laundry Pros" title="Your clothes go to someone from your area." sub="A Laundry Pro is a local person who washes, folds or irons, and delivers." />
          <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap", alignItems: "center" }}>
            <Button testID="pros-apply" variant="light" title={t("Become a Laundry Pro")} onPress={() => router.push("/auth/pro")} />
            <T color="#FFFFFFCC">{t("You choose your hours. Payouts go to your UPI every day.")}</T>
          </View>
        </View>
        <View style={{ flex: wide ? 1 : undefined, borderTopWidth: 1, borderTopColor: "#FFFFFF33" }}>
          {PRO_FACTS.map(([h, b]) => (
            <View key={h} style={{ flexDirection: wide ? "row" : "column", gap: space.sm, paddingVertical: space.lg, borderBottomWidth: 1, borderBottomColor: "#FFFFFF33" }}>
              <T weight="bold" color="#fff" style={{ width: wide ? 150 : undefined }}>{t(h)}</T>
              <T color="#FFFFFFCC" style={{ flex: 1 }}>{t(b)}</T>
            </View>
          ))}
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
  const groups = Array.from(new Set(FAQS.map((f) => f.group)));
  const [group, setGroup] = useState(groups[0]);
  const [open, setOpen] = useState<string>("");
  const rule = useRule();
  const wide = useWide(900);
  return (
    <Wrap>
      <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? space.xxl * 2 : space.xl }}>
        <View style={{ flex: wide ? 1 : undefined }}>
          <Head n="05" label="Questions" title="Before you book" sub="Not here? Call us from the Help section in the app." />
        </View>
        <View style={{ flex: wide ? 1.6 : undefined, gap: space.lg }}>
          <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: space.xl, rowGap: space.sm }}>
            {groups.map((g) => (
              <Pressable key={g} testID={`faq-group-${g}`} onPress={() => { setGroup(g); setOpen(""); }} style={{ paddingVertical: 6, borderBottomWidth: 2, borderBottomColor: group === g ? colors.onSurface : "transparent" }}>
                <T weight={group === g ? "bold" : "medium"} color={group === g ? colors.onSurface : colors.muted}>{t(g)}</T>
              </Pressable>
            ))}
          </View>
          <View style={{ borderTopWidth: 1, borderTopColor: rule }}>
            {FAQS.filter((f) => f.group === group).map((f) => {
              const on = open === f.q;
              return (
                <View key={f.q} testID="faq-item" style={{ borderBottomWidth: 1, borderBottomColor: rule }}>
                  <Pressable accessibilityRole="button" accessibilityState={{ expanded: on }} onPress={() => setOpen(on ? "" : f.q)} style={{ minHeight: 60, paddingVertical: space.md, flexDirection: "row", alignItems: "center", gap: space.md }}>
                    <T weight="bold" style={{ flex: 1 }}>{t(f.q)}</T>
                    <Icon name={on ? "minus" : "plus"} size={18} color={colors.onSurface} />
                  </Pressable>
                  {on ? <View style={{ paddingBottom: space.lg }}><T color={colors.muted}>{t(f.a)}</T></View> : null}
                </View>
              );
            })}
          </View>
        </View>
      </View>
    </Wrap>
  );
}


/** "Do you serve my area?" Anyone can check a pincode without signing in, and join the waitlist if nobody works there yet. */
export function PincodeCheck({ onOrder }: { onOrder: () => void }) {
  const { colors } = useTheme();
  const rule = useRule();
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
      const r = await api(`/laundry/availability?pincode=${pin}`, { auth: false });
      setChecked(pin); setState(r.serviceable ? "yes" : "no");
    } catch (e: any) { setErr(e.message || "Could not check right now. Please try again."); } finally { setBusy(false); }
  };
  const join = async () => {
    setErr(""); setBusy(true);
    try { await api("/laundry/waitlist", { auth: false, body: { pincode: checked, mobile } }); setState("joined"); }
    catch (e: any) { setErr(e.message || "Could not add you. Please try again."); } finally { setBusy(false); }
  };
  return (
    <View testID="pincode-check" style={{ gap: space.md, maxWidth: 560, borderWidth: 1, borderColor: rule, padding: space.lg, borderRadius: radius.sm }}>
      <T weight="bold">{t("Do we serve your area?")}</T>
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
    </View>
  );
}
