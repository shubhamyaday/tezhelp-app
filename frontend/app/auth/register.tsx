import React, { useState } from "react";
import { View } from "react-native";
import { useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import { track } from "@/src/analytics";
import { useT } from "@/src/i18n";
import { CUSTOMER_INTRO, IntroStack } from "@/src/laundry/intro";
import { GuestFrame, IN_APP } from "@/src/laundry/guest-shell";
import { AgreeBox, Logo } from "@/src/laundry/kit";
import { space, useTheme } from "@/src/theme";
import { Button, Header, Input, PinInput, T } from "@/src/ui";

/** A customer creates an account: name, mobile, a 4-digit PIN. No OTP. */
export default function Register() {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { signIn, user } = useAuth();
  const [name, setName] = useState("");
  const [mobile, setMobile] = useState("");
  const [pin, setPin] = useState("");
  const [agree, setAgree] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [intro, setIntro] = useState(!user && !IN_APP);        // a person already signed in (Google) goes straight to the form
  const ok = name.trim().length >= 2 && mobile.replace(/\D/g, "").length >= 10 && pin.length === 4 && agree;
  const submit = async () => {
    setError(""); setLoading(true);
    try {
      const r = await api("/auth/register", { body: { name: name.trim(), mobile, pin, confirm_pin: pin, accept_terms: agree }, auth: false });
      await signIn(r.token);
      track("sign_up", { method: "mobile" });
      router.replace("/home");
    } catch (e: any) {
      setError(e.message === "ACCOUNT_EXISTS" ? t("This mobile number already has an account. Please sign in instead.") : e.message);
    } finally { setLoading(false); }
  };
  if (intro) return <IntroStack testID="reg-intro" steps={CUSTOMER_INTRO} cta="Create my account" onDone={() => { track("intro_done", { who: "customer" }); setIntro(false); }} onBack={() => (router.canGoBack() ? router.back() : router.replace("/auth/login"))} />;
  return (
    <GuestFrame action={false}>
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="" onBack={() => setIntro(true)} />
      <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.xl, gap: space.lg, paddingBottom: insets.bottom + space.xl, maxWidth: 520, width: "100%", alignSelf: "center" }}>
        {IN_APP ? null : <Logo size={48} />}
        <View style={{ gap: space.sm }}>
          <T v="display">{t("Create your account")}</T>
          <T color={colors.muted}>{t("Three things, then you can book your first wash.")}</T>
        </View>
        <Input label={t("Your name")} value={name} onChangeText={setName} autoComplete="name" testID="reg-name" />
        <Input label={t("Mobile number")} value={mobile} onChangeText={setMobile} keyboardType="phone-pad" autoComplete="username" placeholder="98765 43210" testID="reg-mobile" />
        <PinInput testID="reg-pin" label={t("Choose a 4-digit PIN")} value={pin} onChange={setPin} />
        <AgreeBox value={agree} onChange={setAgree} />
        {error ? <T testID="reg-error" v="small" color={colors.error}>{error}</T> : null}
        <Button testID="reg-submit" title={t("Create account")} loading={loading} disabled={!ok} onPress={submit} />
        <Button variant="ghost" title={t("I already have an account")} onPress={() => router.replace("/auth/login")} />
      </KeyboardAwareScrollView>
    </View>
    </GuestFrame>
  );
}
