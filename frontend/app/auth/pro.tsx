import React, { useState } from "react";
import { Pressable, View } from "react-native";
import { useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import { useT } from "@/src/i18n";
import { Logo, usePoll } from "@/src/laundry/kit";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Chip, Header, Icon, Input, Loading, PinInput, T } from "@/src/ui";

/** Earn from home: a neighbour signs up as a Laundry Pro. TezHelp approves her before she can take jobs. */
export default function ProSignup() {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { signIn } = useAuth();
  const { data: list } = usePoll<any[]>("/laundry/complexes", [], 600);
  const [f, setF] = useState({ name: "", mobile: "", complex_id: "", tower: "", flat: "", upi: "" });
  const [pin, setPin] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const set = (k: string) => (v: string) => setF((p) => ({ ...p, [k]: v }));
  const comp = list?.find((c) => c.id === f.complex_id);
  const ok = f.name.trim().length >= 2 && f.mobile.replace(/\D/g, "").length >= 10 && !!f.complex_id && !!f.flat.trim() && pin.length === 4;
  const submit = async () => {
    setError(""); setLoading(true);
    try {
      const r = await api("/laundry/pro/signup", { body: { ...f, name: f.name.trim(), pin, confirm_pin: pin }, auth: false });
      await signIn(r.token);
      router.replace("/pro");
    } catch (e: any) { setError(e.message); } finally { setLoading(false); }
  };
  if (!list) return <Loading />;
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="" />
      <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.xl, gap: space.lg, paddingBottom: insets.bottom + space.xl, maxWidth: 520, width: "100%", alignSelf: "center" }}>
        <Logo size={48} />
        <View style={{ gap: space.sm }}>
          <T v="display" style={{ fontSize: 30 }}>{t("Earn from home")}</T>
          <T color={colors.muted} style={{ fontSize: 17, lineHeight: 25 }}>{t("Wash and iron for your neighbours. Be your own boss. Money comes to your UPI every day.")}</T>
        </View>
        <Input label={t("Your name")} value={f.name} onChangeText={set("name")} testID="pro-name" />
        <Input label={t("Mobile number")} value={f.mobile} onChangeText={set("mobile")} keyboardType="phone-pad" testID="pro-mobile" />
        <T v="label" color={colors.onSurfaceTertiary}>{t("Your society")}</T>
        {list.map((c) => (
          <Card key={c.id} testID={`pro-society-${c.id}`} onPress={() => setF((p) => ({ ...p, complex_id: c.id, tower: "" }))} style={{ flexDirection: "row", gap: space.md, alignItems: "center", borderColor: f.complex_id === c.id ? colors.brandPrimary : colors.border, borderWidth: f.complex_id === c.id ? 2 : 1 }}>
            <Icon name="building-2" size={22} color={colors.brandPrimary} /><T weight="bold" style={{ flex: 1 }}>{c.name}</T>
          </Card>
        ))}
        {comp?.towers.length ? <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{comp.towers.map((x: string) => <Chip key={x} label={x} selected={f.tower === x} onPress={() => set("tower")(x)} />)}</View> : null}
        <Input label={t("Flat number")} value={f.flat} onChangeText={set("flat")} testID="pro-flat" />
        <Input label={t("UPI ID (to get paid)")} value={f.upi} onChangeText={set("upi")} autoCapitalize="none" placeholder="name@upi" testID="pro-upi" />
        <PinInput testID="pro-pin" label={t("Choose a 4-digit PIN")} value={pin} onChange={setPin} />
        {error ? <T testID="pro-error" v="small" color={colors.error}>{error}</T> : null}
        <Button testID="pro-submit" title={t("Apply")} loading={loading} disabled={!ok} onPress={submit} />
        <T v="caption" color={colors.muted}>{t("TezHelp will check your details and approve you. You can start taking jobs after that.")}</T>
      </KeyboardAwareScrollView>
    </View>
  );
}
