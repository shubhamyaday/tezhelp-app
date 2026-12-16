import React, { useState } from "react";
import { Image, View } from "react-native";
import { useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { BACKEND_URL } from "@/src/api";
import { useAuth } from "@/src/auth";
import { track } from "@/src/analytics";
import { useT } from "@/src/i18n";
import { AddressFields, Addr, addrOk, emptyAddr } from "@/src/laundry/address";
import { IntroStack, PRO_INTRO } from "@/src/laundry/intro";
import { AgreeBox, Logo } from "@/src/laundry/kit";
import { space, useTheme, radius } from "@/src/theme";
import { Button, Card, Header, Icon, Input, PinInput, T, toast } from "@/src/ui";
import { Photo, pickPhoto, takePhoto } from "@/src/utils/formPost";
import { uploadForm } from "@/src/utils/upload";

const DOCS: [string, string, string][] = [["aadhaar_front", "Aadhaar card: front", "Name, photo and Aadhaar number side"], ["aadhaar_back", "Aadhaar card: back", "Address side"], ["pan_front", "PAN card: front", "The side with your name and PAN number"]];

/** One ID photo: take it with the camera or choose it from the gallery. */
function IdPhoto({ id, label, hint, value, onChange }: { id: string; label: string; hint: string; value: Photo | null; onChange: (p: Photo | null) => void }) {
  const { colors } = useTheme();
  const { t } = useT();
  const camera = async () => { const r = await takePhoto(); if (r.denied) toast(t("Allow the camera in your phone settings, or choose from the gallery"), "error"); else if (r.photo) onChange(r.photo); };
  const gallery = async () => { const p = await pickPhoto(); if (p) onChange(p); };
  return (
    <Card testID={`id-${id}`} style={{ gap: space.md, borderColor: value ? colors.success : colors.border }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <Icon name={value ? "circle-check" : "id-card"} size={24} color={value ? colors.success : colors.brandPrimary} />
        <View style={{ flex: 1 }}><T weight="bold">{t(label)}</T><T v="caption" color={colors.muted}>{t(hint)}</T></View>
      </View>
      {value ? <Image source={{ uri: value.uri }} resizeMode="contain" style={{ width: "100%", height: 150, borderRadius: radius.md, backgroundColor: colors.border }} /> : null}
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <View style={{ flex: 1 }}><Button small variant="secondary" icon="camera" title={t("Camera")} onPress={camera} testID={`id-${id}-camera`} /></View>
        <View style={{ flex: 1 }}><Button small variant="secondary" icon="image" title={t("Gallery")} onPress={gallery} testID={`id-${id}-gallery`} /></View>
      </View>
    </Card>
  );
}

const STEPS = ["Your details", "Your address", "ID check"];

/** Earn from home, in three short steps: details and PIN, then address and map pin, then ID photos. TezHelp approves them before they can take jobs. */
export default function ProSignup() {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { signIn } = useAuth();
  const [step, setStep] = useState(0);
  const [intro, setIntro] = useState(true);
  const [agree, setAgree] = useState(false);
  const [f, setF] = useState({ name: "", mobile: "", upi: "" });
  const [addr, setAddr] = useState<Addr>(emptyAddr);
  const [docs, setDocs] = useState<Record<string, Photo | null>>({});
  const [pin, setPin] = useState("");
  const [pin2, setPin2] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const set = (k: string) => (v: string) => setF((p) => ({ ...p, [k]: v }));
  const ok1 = f.name.trim().length >= 2 && f.mobile.replace(/\D/g, "").length >= 10 && pin.length === 4 && pin2 === pin;
  const ok2 = addrOk(addr);
  const ok3 = DOCS.every(([k]) => !!docs[k]);
  const go = (n: number) => { setError(""); setStep(n); };
  const submit = async () => {
    setError(""); setLoading(true);
    try {
      const files: Record<string, Photo> = {};
      DOCS.forEach(([k]) => { files[k] = docs[k]!; });
      const r = await uploadForm(`${BACKEND_URL}/api/laundry/pro/signup`, {
        fields: { name: f.name.trim(), mobile: f.mobile, upi: f.upi, pin, confirm_pin: pin, pincode: addr.pincode, flat: addr.flat, address: addr.address, landmark: addr.landmark, lat: String(addr.lat), lng: String(addr.lng), accept_terms: agree ? "true" : "false" },
        files,
      });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Something went wrong. Please try again.");
      await signIn(body.token);
      track("pro_application");
      router.replace("/pro");
    } catch (e: any) { setError(e.message); } finally { setLoading(false); }
  };
  if (intro) return <IntroStack testID="pro-intro" steps={PRO_INTRO} cta="Start my application" onDone={() => { track("intro_done", { who: "pro" }); setIntro(false); }} onBack={() => (router.canGoBack() ? router.back() : router.replace("/pros"))} />;
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="" onBack={step > 0 ? () => go(step - 1) : () => setIntro(true)} />
      <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.xl, gap: space.lg, paddingBottom: insets.bottom + space.xl, maxWidth: 520, width: "100%", alignSelf: "center" }}>
        <Logo size={44} />
        <View style={{ gap: 6 }} testID="pro-progress">
          <View style={{ flexDirection: "row", gap: 6 }}>
            {STEPS.map((_, i) => <View key={i} style={{ flex: 1, height: 6, borderRadius: 3, backgroundColor: i <= step ? colors.brandPrimary : colors.border }} />)}
          </View>
          <T v="caption" weight="bold" color={colors.muted}>{t("Step {n} of 3", { n: step + 1 })} · {t(STEPS[step])}</T>
        </View>

        {step === 0 ? (
          <>
            <View style={{ gap: space.sm }}>
              <T v="display" style={{ fontSize: 30 }}>{t("Earn from home")}</T>
              <T color={colors.muted} style={{ fontSize: 17, lineHeight: 25 }}>{t("Wash and iron for customers near you. You get jobs from your own pincode only. Money comes to your UPI every day.")}</T>
            </View>
            <Input label={t("Your name")} value={f.name} onChangeText={set("name")} testID="pro-name" />
            <Input label={t("Mobile number")} value={f.mobile} onChangeText={set("mobile")} keyboardType="phone-pad" testID="pro-mobile" />
            <Input label={t("UPI ID to get paid (optional for now)")} value={f.upi} onChangeText={set("upi")} autoCapitalize="none" placeholder="name@upi" testID="pro-upi" />
            <PinInput testID="pro-pin" label={t("Choose a 4-digit PIN")} value={pin} onChange={setPin} />
            <PinInput testID="pro-pin2" label={t("Type the PIN again")} value={pin2} onChange={setPin2} />
            {pin.length === 4 && pin2.length === 4 && pin !== pin2 ? <T v="small" color={colors.error}>{t("The two PINs are different")}</T> : null}
            <Button testID="pro-next-1" title={t("Next: your address")} disabled={!ok1} onPress={() => go(1)} />
          </>
        ) : null}

        {step === 1 ? (
          <>
            <View style={{ gap: space.sm }}>
              <T v="h1">{t("Where do you live?")}</T>
              <T color={colors.muted}>{t("You will get orders from this pincode only. Customers never see your address.")}</T>
            </View>
            <AddressFields value={addr} onChange={setAddr} />
            <Button testID="pro-next-2" title={t("Next: ID check")} disabled={!ok2} onPress={() => go(2)} />
          </>
        ) : null}

        {step === 2 ? (
          <>
            <View style={{ gap: space.sm }}>
              <T v="h1">{t("ID verification")}</T>
              <T color={colors.muted}>{t("We need your Aadhaar (both sides) and PAN card (front). Only the TezHelp team can see these.")}</T>
            </View>
            {DOCS.map(([k, l, h]) => <IdPhoto key={k} id={k} label={l} hint={h} value={docs[k] ?? null} onChange={(p) => setDocs((d) => ({ ...d, [k]: p }))} />)}
            <AgreeBox value={agree} onChange={setAgree} testID="pro-agree" />
            {error ? <T testID="pro-error" v="small" color={colors.error}>{error}</T> : null}
            <Button testID="pro-submit" title={t("Send for approval")} loading={loading} disabled={!ok3 || !agree} onPress={submit} />
            <T v="caption" color={colors.muted}>{t("TezHelp will check your details and ID, then approve you. You can start taking jobs after that.")}</T>
          </>
        ) : null}
      </KeyboardAwareScrollView>
    </View>
  );
}
