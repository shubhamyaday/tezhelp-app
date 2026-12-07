import React, { useState } from "react";
import { Platform, ScrollView, View } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Chip, Icon, Input, T } from "@/src/ui";
import { useWide } from "@/src/useWide";

const MAX = 1040;

const NEEDS: [string, string][] = [
  ["daily_cleaning", "Daily office cleaning"], ["washrooms", "Washroom care"], ["pantry", "Pantry and tea"], ["deep_clean", "Deep cleaning"],
  ["pest", "Pest control"], ["helpers", "Office helpers"], ["not_sure", "Not sure yet"],
];
const SIZES = ["1-10", "11-25", "26-60", "60+"];

const POINTS: [string, string, string][] = [
  ["clipboard-check", "One accountable team", "One contact for cleaning, washrooms and pantry. If something is missed, one call fixes it."],
  ["camera", "Proof of every visit", "Check-in, check-out and before and after photos for each visit, so you see what was done without walking around."],
  ["receipt", "Pay for what is done", "A fixed monthly plan agreed after a free site visit. Missed visits are credited, not argued about."],
  ["users", "No contractor headache", "No chasing absent staff or arranging replacements. We keep a cover plan for sick days and leave."],
];

const STEPS: [string, string][] = [
  ["Tell us about your office", "Area, team size and what you need. Takes a minute."],
  ["Free site visit", "We walk the space, agree the checklist and give a fixed monthly quote."],
  ["Two week trial", "Start with a short trial. Continue only if you are happy with the results."],
];

const WHO: [string, string][] = [
  ["Offices of 10 to 60 people", "Too small for a facility management company, too big to rely on one cleaner."],
  ["Co-working and serviced floors", "Shared washrooms and pantries that need steady attention through the day."],
  ["Clinics, studios and showrooms", "Customer-facing places where cleanliness is seen at once."],
];

export default function Offices() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const wide = useWide(800);
  const [f, setF] = useState({ company: "", contact_name: "", mobile: "", area: "", note: "" });
  const [size, setSize] = useState("11-25");
  const [needs, setNeeds] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [done, setDone] = useState("");

  const set = (k: keyof typeof f) => (v: string) => setF((p) => ({ ...p, [k]: v }));
  const toggle = (k: string) => setNeeds((n) => (n.includes(k) ? n.filter((x) => x !== k) : [...n, k]));

  const submit = async () => {
    setErr("");
    if (f.company.trim().length < 2 || f.contact_name.trim().length < 2 || f.area.trim().length < 2) return setErr("Please fill in company, your name and the area of your office.");
    setBusy(true);
    try {
      const r = await api<{ message: string }>("/offices/enquiry", { auth: false, body: { ...f, size, needs } });
      setDone(r.message);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };

  const toForm = () => {
    if (Platform.OS === "web" && typeof document !== "undefined") document.getElementById("office-form")?.scrollIntoView({ behavior: "smooth" });
  };

  const cols = wide ? { flexDirection: "row" as const, gap: space.lg } : { gap: space.md };
  const wrap = { width: "100%" as const, maxWidth: MAX, alignSelf: "center" as const, paddingHorizontal: space.lg };

  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }} contentContainerStyle={{ paddingBottom: insets.bottom + space.xxxl }} keyboardShouldPersistTaps="handled" testID="offices-page">
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", ...wrap, paddingTop: insets.top + space.lg, paddingBottom: space.md }}>
        <T v="h2" color={colors.brandPrimary}>TezHelp</T>
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <Button small variant="ghost" title="Sign in" onPress={() => router.push("/auth/login")} testID="offices-signin" />
          <Button small title="Get a quote" onPress={toForm} testID="offices-quote-top" />
        </View>
      </View>

      <View style={{ backgroundColor: colors.surfaceInverse, paddingVertical: wide ? 72 : space.xxl }}>
        <View style={{ ...wrap, gap: space.lg }}>
          <T v="label" color="#BFD8CB">TEZHELP FOR OFFICES · GURGAON</T>
          <T v="display" color={colors.onSurfaceInverse} style={wide ? { fontSize: 44, lineHeight: 52, maxWidth: 720 } : undefined}>A clean, cared-for office. One team to call.</T>
          <T color="#D5E4DB" style={{ maxWidth: 620, fontSize: wide ? 17 : 15, lineHeight: wide ? 26 : 22 }}>
            Cleaning, washrooms, pantry and helpers for your office, with proof of every visit and one fixed monthly bill. Get a free site visit and start with a two week trial.
          </T>
          <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
            <Button title="Get a free site visit" variant="light" onPress={toForm} testID="offices-hero-cta" />
          </View>
        </View>
      </View>

      <View style={{ ...wrap, paddingTop: space.xxl, gap: space.lg }}>
        <T v="h1">Why offices choose TezHelp</T>
        <View style={{ gap: space.md, ...(wide ? { flexDirection: "row", flexWrap: "wrap" } : {}) }}>
          {POINTS.map(([ic, t, d]) => (
            <Card key={t} style={{ gap: space.sm, ...(wide ? { width: "48.8%" } : {}) }}>
              <Icon name={ic as any} size={22} color={colors.brandPrimary} />
              <T v="h3">{t}</T>
              <T color={colors.muted}>{d}</T>
            </Card>
          ))}
        </View>
      </View>

      <View style={{ ...wrap, paddingTop: space.xxl, gap: space.lg }}>
        <T v="h1">How it works</T>
        <View style={cols}>
          {STEPS.map(([t, d], i) => (
            <Card key={t} tone="sage" style={{ gap: space.sm, flex: wide ? 1 : undefined }}>
              <T v="label" color={colors.brandPrimary}>STEP {i + 1}</T>
              <T v="h3">{t}</T>
              <T color={colors.muted}>{d}</T>
            </Card>
          ))}
        </View>
      </View>

      <View style={{ ...wrap, paddingTop: space.xxl, gap: space.lg }}>
        <T v="h1">Built for</T>
        <View style={cols}>
          {WHO.map(([t, d]) => (
            <Card key={t} style={{ gap: space.sm, flex: wide ? 1 : undefined }}>
              <T v="h3">{t}</T>
              <T color={colors.muted}>{d}</T>
            </Card>
          ))}
        </View>
      </View>

      <View nativeID="office-form" style={{ ...wrap, paddingTop: space.xxl }}>
        <Card tone="sage" style={{ gap: space.md, padding: wide ? space.xl : space.lg }}>
          {done ? (
            <View style={{ gap: space.sm }} testID="offices-done">
              <Icon name="check-circle" size={28} color={colors.success} />
              <T v="h2">Request received</T>
              <T color={colors.muted}>{done}</T>
            </View>
          ) : (
            <>
              <T v="h2">Get a free site visit</T>
              <T color={colors.muted}>Tell us a little about your office. We will call you within one working day.</T>
              <View style={{ gap: space.md, ...(wide ? { flexDirection: "row" } : {}) }}>
                <View style={{ flex: 1 }}><Input label="Company" value={f.company} onChangeText={set("company")} placeholder="Company name" testID="offices-company" /></View>
                <View style={{ flex: 1 }}><Input label="Your name" value={f.contact_name} onChangeText={set("contact_name")} placeholder="Name" testID="offices-name" /></View>
              </View>
              <View style={{ gap: space.md, ...(wide ? { flexDirection: "row" } : {}) }}>
                <View style={{ flex: 1 }}><Input label="Mobile number" value={f.mobile} onChangeText={set("mobile")} keyboardType="phone-pad" placeholder="10 digit mobile" maxLength={14} testID="offices-mobile" /></View>
                <View style={{ flex: 1 }}><Input label="Office area" value={f.area} onChangeText={set("area")} placeholder="e.g. Cyber City, Sector 44" testID="offices-area" /></View>
              </View>
              <T v="label" color={colors.onSurfaceTertiary}>TEAM SIZE</T>
              <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
                {SIZES.map((s) => <Chip key={s} label={s} selected={size === s} onPress={() => setSize(s)} testID={`offices-size-${s}`} />)}
              </View>
              <T v="label" color={colors.onSurfaceTertiary}>WHAT DO YOU NEED?</T>
              <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
                {NEEDS.map(([k, l]) => <Chip key={k} label={l} selected={needs.includes(k)} onPress={() => toggle(k)} testID={`offices-need-${k}`} />)}
              </View>
              <Input label="Anything else? (optional)" value={f.note} onChangeText={set("note")} multiline maxLength={400} testID="offices-note" />
              {err ? <T color={colors.error} testID="offices-error">{err}</T> : null}
              <Button title="Request a site visit" onPress={submit} loading={busy} testID="offices-submit" />
              <T v="caption" color={colors.muted}>We use your details only to contact you about this request.</T>
            </>
          )}
        </Card>
      </View>

      <View style={{ ...wrap, paddingTop: space.xxl, gap: space.sm, alignItems: "flex-start" }}>
        <T color={colors.muted}>Looking for home services such as cleaning, repairs and pest control?</T>
        <Button small variant="secondary" title="Open the TezHelp home app" onPress={() => router.push("/auth/login")} testID="offices-home-link" />
        <T v="caption" color={colors.muted} style={{ marginTop: space.md }}>© TezHelp · Gurgaon</T>
      </View>
    </ScrollView>
  );
}
