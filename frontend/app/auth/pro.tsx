import React, { useState } from "react";
import { Image, View } from "react-native";
import { useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { BACKEND_URL } from "@/src/api";
import { useAuth } from "@/src/auth";
import { useT } from "@/src/i18n";
import { AddressFields, Addr, addrOk, emptyAddr } from "@/src/laundry/address";
import { Logo } from "@/src/laundry/kit";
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

/** Earn from home: a neighbour signs up as a Laundry Pro with her address, map pin and ID. TezHelp approves her before she can take jobs. */
export default function ProSignup() {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { signIn } = useAuth();
  const [f, setF] = useState({ name: "", mobile: "", upi: "" });
  const [addr, setAddr] = useState<Addr>(emptyAddr);
  const [docs, setDocs] = useState<Record<string, Photo | null>>({});
  const [pin, setPin] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const set = (k: string) => (v: string) => setF((p) => ({ ...p, [k]: v }));
  const ok = f.name.trim().length >= 2 && f.mobile.replace(/\D/g, "").length >= 10 && addrOk(addr) && DOCS.every(([k]) => !!docs[k]) && pin.length === 4;
  const submit = async () => {
    setError(""); setLoading(true);
    try {
      const files: Record<string, Photo> = {};
      DOCS.forEach(([k]) => { files[k] = docs[k]!; });
      const r = await uploadForm(`${BACKEND_URL}/api/laundry/pro/signup`, {
        fields: { name: f.name.trim(), mobile: f.mobile, upi: f.upi, pin, confirm_pin: pin, pincode: addr.pincode, flat: addr.flat, address: addr.address, landmark: addr.landmark, lat: String(addr.lat), lng: String(addr.lng) },
        files,
      });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Something went wrong. Please try again.");
      await signIn(body.token);
      router.replace("/pro");
    } catch (e: any) { setError(e.message); } finally { setLoading(false); }
  };
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="" />
      <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.xl, gap: space.lg, paddingBottom: insets.bottom + space.xl, maxWidth: 520, width: "100%", alignSelf: "center" }}>
        <Logo size={48} />
        <View style={{ gap: space.sm }}>
          <T v="display" style={{ fontSize: 30 }}>{t("Earn from home")}</T>
          <T color={colors.muted} style={{ fontSize: 17, lineHeight: 25 }}>{t("Wash and iron for your neighbours. You get jobs from your own pincode only. Money comes to your UPI every day.")}</T>
        </View>
        <T v="h3">{t("About you")}</T>
        <Input label={t("Your name")} value={f.name} onChangeText={set("name")} testID="pro-name" />
        <Input label={t("Mobile number")} value={f.mobile} onChangeText={set("mobile")} keyboardType="phone-pad" testID="pro-mobile" />
        <T v="h3">{t("Your home address")}</T>
        <AddressFields value={addr} onChange={setAddr} />
        <T v="h3">{t("ID verification")}</T>
        <T color={colors.muted}>{t("We need your Aadhaar (both sides) and PAN card (front). Only the TezHelp team can see these.")}</T>
        {DOCS.map(([k, l, h]) => <IdPhoto key={k} id={k} label={l} hint={h} value={docs[k] ?? null} onChange={(p) => setDocs((d) => ({ ...d, [k]: p }))} />)}
        <T v="h3">{t("Get paid")}</T>
        <Input label={t("UPI ID (to get paid)")} value={f.upi} onChangeText={set("upi")} autoCapitalize="none" placeholder="name@upi" testID="pro-upi" />
        <PinInput testID="pro-pin" label={t("Choose a 4-digit PIN")} value={pin} onChange={setPin} />
        {error ? <T testID="pro-error" v="small" color={colors.error}>{error}</T> : null}
        <Button testID="pro-submit" title={t("Apply")} loading={loading} disabled={!ok} onPress={submit} />
        <T v="caption" color={colors.muted}>{t("TezHelp will check your details and ID, then approve you. You can start taking jobs after that.")}</T>
      </KeyboardAwareScrollView>
    </View>
  );
}
