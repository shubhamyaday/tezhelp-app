import React, { useState } from "react";
import { View } from "react-native";
import { Image } from "expo-image";
import { useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import { space, useTheme } from "@/src/theme";
import { Button, Header, Input, PinInput, T } from "@/src/ui";

/** An office creates its own TezHelp account. It goes live at once; the TezHelp team is told and sets the plan. */
export default function Register() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { signIn } = useAuth();
  const [f, setF] = useState({ company: "", contact_name: "", mobile: "", email: "", address: "", gst_no: "" });
  const [pin, setPin] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const set = (k: string) => (v: string) => setF((p) => ({ ...p, [k]: v }));
  const ok = f.company.trim().length >= 2 && f.contact_name.trim().length >= 2 && f.mobile.replace(/\D/g, "").length >= 10 && pin.length === 4;

  const submit = async () => {
    setError(""); setLoading(true);
    try {
      const r = await api("/office/signup", { body: { ...f, company: f.company.trim(), contact_name: f.contact_name.trim(), pin }, auth: false });
      await signIn(r.token);
      router.replace("/office");
    } catch (e: any) {
      setError(e.message === "ACCOUNT_EXISTS" ? "This mobile number or email already has an account. Please sign in instead." : e.message);
    } finally { setLoading(false); }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="" />
      <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.xl, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        <Image source={require("../../assets/images/logo.png")} style={{ width: 64, height: 64, borderRadius: 16 }} />
        <View style={{ gap: space.sm }}>
          <T v="display">Create your office account</T>
          <T color={colors.muted}>Add your sites and your own cleaners and technicians, and see attendance, checklists, repairs and invoices in one place.</T>
        </View>
        <Input label="Company name *" value={f.company} onChangeText={set("company")} testID="reg-company" />
        <Input label="Your name *" value={f.contact_name} onChangeText={set("contact_name")} autoComplete="name" testID="reg-name" />
        <Input label="Your mobile number *" value={f.mobile} onChangeText={set("mobile")} keyboardType="phone-pad" autoComplete="username" placeholder="98765 43210" testID="reg-mobile" />
        <Input label="Work email (optional)" value={f.email} onChangeText={set("email")} autoCapitalize="none" keyboardType="email-address" />
        <Input label="Office address (optional)" value={f.address} onChangeText={set("address")} multiline />
        <Input label="GST number (optional, for your invoices)" value={f.gst_no} onChangeText={set("gst_no")} autoCapitalize="characters" maxLength={15} />
        <PinInput testID="reg-pin" label="Choose a 4-digit PIN *" value={pin} onChange={setPin} />
        {error ? <T testID="reg-error" v="small" color={colors.error}>{error}</T> : null}
        <Button testID="reg-submit" title="Create account" loading={loading} disabled={!ok} onPress={submit} />
        <T v="caption" color={colors.muted}>Your account is live straight away. The TezHelp team will call you to set up your plan.</T>
        <Button variant="ghost" title="I already have an account" onPress={() => router.replace("/auth/login")} />
      </KeyboardAwareScrollView>
    </View>
  );
}
