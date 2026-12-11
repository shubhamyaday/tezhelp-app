import React, { useEffect, useRef, useState } from "react";
import { Animated, Easing, Pressable, View } from "react-native";
import { useRouter } from "expo-router";

import { useT } from "@/src/i18n";
import { FAQS, PROS, QUOTES } from "@/src/laundry/landing/content";
import { radius, space, useTheme } from "@/src/theme";
import { api } from "@/src/api";
import { Button, Card, Icon, Input, T } from "@/src/ui";

export function Wrap({ children, tone }: { children: React.ReactNode; tone?: "alt" | "plum" }) {
  const { colors } = useTheme();
  const bg = tone === "alt" ? colors.brandTertiary : tone === "plum" ? colors.surfaceInverse : "transparent";
  return (
    <View style={{ backgroundColor: bg, paddingVertical: space.xxl, paddingHorizontal: space.xl }}>
      <View style={{ maxWidth: 960, width: "100%", alignSelf: "center", gap: space.xl }}>{children}</View>
    </View>
  );
}

const Initial = ({ name, size = 56, bg, fg }: { name: string; size?: number; bg: string; fg: string }) => (
  <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: bg, alignItems: "center", justifyContent: "center" }}>
    <T style={{ fontSize: size * 0.42, lineHeight: size * 0.5 }} weight="extrabold" color={fg}>{name[0]}</T>
  </View>
);

/** "Laundry is their love language": the women who do the washing. */
export function ProsSection() {
  const { colors } = useTheme();
  const { t } = useT();
  const router = useRouter();
  const sample = PROS.some((p) => p.sample);
  return (
    <Wrap tone="plum">
      <View style={{ gap: space.md, maxWidth: 620 }}>
        <T v="caption" weight="bold" color="#F7C6D5">{t("LAUNDRY PROS")}</T>
        <T style={{ fontSize: 34, lineHeight: 40 }} weight="extrabold" color="#fff">{t("Laundry is their love language.")}</T>
        <T color="#E8D5EC" style={{ fontSize: 17, lineHeight: 26 }}>{t("Your Laundry Pro lives in your own neighbourhood. Taking care of other people's clothes comes naturally to her, and she is proud of every fold. Every Pro is checked and approved by TezHelp, and rated by you after every order.")}</T>
      </View>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
        {PROS.map((p) => (
          <View key={p.name} testID={`pro-card-${p.name}`} style={{ flexGrow: 1, flexBasis: 260, backgroundColor: colors.surfaceSecondary, borderRadius: radius.lg, padding: space.lg, gap: space.md }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <Initial name={p.name} bg={colors.brandTertiary} fg={colors.brandPrimary} />
              <View style={{ flex: 1 }}>
                <T v="h3">{p.name}</T>
                <T v="caption" color={colors.muted}>{p.society} · {t("Laundry Pro since")} {p.since}</T>
              </View>
            </View>
            <T style={{ fontStyle: "italic" }}>“{t(p.quote)}”</T>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 6, alignSelf: "flex-start", backgroundColor: "#FDF1DC", paddingHorizontal: 10, paddingVertical: 4, borderRadius: radius.sm }}>
              <Icon name="star" size={14} color="#B7791F" /><T v="caption" weight="bold" color="#B7791F">{p.rating} {t("average rating")}</T>
            </View>
          </View>
        ))}
      </View>
      {sample ? <T v="caption" color="#B9A6BD">{t("Sample profiles shown until our first Pros go live.")}</T> : null}
      <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap", alignItems: "center" }}>
        <Button testID="pros-apply" variant="light" title={t("Become a Laundry Pro")} onPress={() => router.push("/auth/pro")} />
        <T color="#E8D5EC">{t("Set your own hours. Paid to your UPI every day.")}</T>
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
  const sample = QUOTES.some((q) => q.sample);
  useEffect(() => {
    if (!w) return;
    x.setValue(0);
    const loop = Animated.loop(Animated.timing(x, { toValue: -w, duration: Math.max(20000, w * 28), easing: Easing.linear, useNativeDriver: true }));
    loop.start();
    return () => loop.stop();
  }, [w, x]);
  const row = (key: string, measure?: boolean) => (
    <View key={key} onLayout={measure ? (e) => setW(e.nativeEvent.layout.width) : undefined} style={{ flexDirection: "row", gap: space.md, paddingRight: space.md }}>
      {QUOTES.map((q) => (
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
      <View style={{ paddingHorizontal: space.xl, maxWidth: 960, width: "100%", alignSelf: "center", gap: 6 }}>
        <T v="h1" style={{ fontSize: 28 }}>{t("Neighbours love getting their weekends back")}</T>
        <T color={colors.muted}>{t("What families in our societies say.")}</T>
      </View>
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
  return (
    <Wrap>
      <View style={{ gap: 6 }}>
        <T v="h1" style={{ fontSize: 28 }}>{t("Questions, answered")}</T>
        <T color={colors.muted}>{t("Can't find yours? Call us from the Help section in the app.")}</T>
      </View>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
        {groups.map((g) => (
          <Pressable key={g} testID={`faq-group-${g}`} onPress={() => { setGroup(g); setOpen(""); }} style={{ minHeight: 40, paddingHorizontal: space.lg, borderRadius: radius.md, justifyContent: "center", backgroundColor: group === g ? colors.brandPrimary : colors.surfaceSecondary, borderWidth: 1, borderColor: group === g ? colors.brandPrimary : colors.border }}>
            <T weight="semibold" color={group === g ? "#fff" : colors.onSurface}>{t(g)}</T>
          </Pressable>
        ))}
      </View>
      <View style={{ gap: space.sm }}>
        {FAQS.filter((f) => f.group === group).map((f) => {
          const on = open === f.q;
          return (
            <Card key={f.q} testID="faq-item" style={{ padding: 0 }}>
              <Pressable accessibilityRole="button" accessibilityState={{ expanded: on }} onPress={() => setOpen(on ? "" : f.q)} style={{ minHeight: 56, padding: space.lg, flexDirection: "row", alignItems: "center", gap: space.md }}>
                <T weight="bold" style={{ flex: 1 }}>{t(f.q)}</T>
                <Icon name={on ? "minus" : "plus"} size={20} color={colors.brandPrimary} />
              </Pressable>
              {on ? <View style={{ paddingHorizontal: space.lg, paddingBottom: space.lg }}><T color={colors.muted}>{t(f.a)}</T></View> : null}
            </Card>
          );
        })}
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
    <Card testID="pincode-check" style={{ gap: space.md, maxWidth: 520 }}>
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
    </Card>
  );
}
