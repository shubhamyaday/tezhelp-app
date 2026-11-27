import React, { useState } from "react";
import { View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, toE164 } from "@/src/api";
import { useAuth } from "@/src/auth";
import PhoneVerify, { Verified } from "@/src/components/PhoneVerify";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Header, Input, PhoneInput, PinInput, T } from "@/src/ui";

export default function Register() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { next } = useLocalSearchParams<{ next?: string }>();
  const { signIn } = useAuth();
  const [f, setF] = useState({ name: "", mobile: "", email: "", pin: "", confirm: "" });
  const [step, setStep] = useState<"form" | "otp" | "exists">("form");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const set = (k: keyof typeof f) => (v: string) => setF((p) => ({ ...p, [k]: v }));

  const toOtp = () => {
    setError("");
    if (f.name.trim().length < 2) return setError("Please enter your full name.");
    if (!/^(\+\d{8,15}|[6-9]\d{9})$/.test(f.mobile)) return setError("Enter a valid 10-digit mobile number.");
    if (f.email && !/^\S+@\S+\.\S+$/.test(f.email)) return setError("Enter a valid email or leave it empty.");
    if (!/^\d{4}$/.test(f.pin)) return setError("PIN must be exactly 4 digits.");
    if (f.pin !== f.confirm) return setError("PINs do not match.");
    setStep("otp");
  };

  const onVerified = async (v: Verified) => {
    if (v.account_status !== "none") return setStep("exists");
    setLoading(true);
    try {
      const r = await api("/auth/register", { body: { verification_token: v.verification_token, name: f.name, email: f.email || null, pin: f.pin, confirm_pin: f.confirm }, auth: false });
      await signIn(r.token);
      router.replace((next as any) || "/(tabs)/home");
    } catch (e: any) {
      if (e.message === "ACCOUNT_EXISTS") setStep("exists");
      else {
        setError(e.message);
        setStep("form");
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="Create account" subtitle={step === "otp" ? "Step 2 of 2 · Verify mobile" : "Step 1 of 2 · Your details"} />
      <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.xl, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        {step === "form" ? (
          <>
            <T v="h1">Join TezHelp</T>
            <Input testID="register-name-input" label="Full name" value={f.name} onChangeText={set("name")} placeholder="Asha Mehta" autoComplete="name" />
            <PhoneInput testID="register-mobile-input" value={f.mobile} onChangeText={set("mobile")} />
            <Input testID="register-email-input" label="Email (optional)" value={f.email} onChangeText={set("email")} placeholder="you@example.com" keyboardType="email-address" autoCapitalize="none" />
            <PinInput testID="register-pin-input" label="Create a 4-digit PIN" value={f.pin} onChange={set("pin")} />
            <PinInput testID="register-confirm-pin-input" label="Confirm PIN" value={f.confirm} onChange={set("confirm")} />
            {error ? <T testID="register-error" v="small" color={colors.error}>{error}</T> : null}
            <Button testID="register-continue-button" title="Continue" onPress={toOtp} />
            <Button variant="ghost" title="I already have an account" onPress={() => router.replace("/auth/login")} testID="register-login-link" />
          </>
        ) : step === "otp" ? (
          <>
            <T v="h1">Verify your mobile</T>
            {loading ? <T color={colors.muted}>Creating your account…</T> : <PhoneVerify phoneNumber={toE164(f.mobile)} onVerified={onVerified} />}
            <Button variant="ghost" title="Edit details" onPress={() => setStep("form")} testID="register-edit-button" />
          </>
        ) : (
          <Card tone="sage" testID="register-account-exists" style={{ gap: space.md }}>
            <T v="h2">You already have a TezHelp account</T>
            <T color={colors.muted}>We found an account for {toE164(f.mobile)}. Log in with your PIN, or set a new PIN to recover your account.</T>
            <Button testID="register-exists-login-button" title="Log in" onPress={() => router.replace("/auth/login")} />
            <Button testID="register-exists-reset-button" variant="outline" title="Recover account / set PIN" onPress={() => router.replace({ pathname: "/auth/verify", params: { purpose: "reset", mobile: toE164(f.mobile) } })} />
          </Card>
        )}
      </KeyboardAwareScrollView>
    </View>
  );
}
