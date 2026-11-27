import React, { useEffect, useState } from "react";
import { View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import GoogleButton from "@/src/components/GoogleButton";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Header, Input, PhoneInput, PinInput, T } from "@/src/ui";

export default function Register() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { next } = useLocalSearchParams<{ next?: string }>();
  const { signIn, googleProfile, setGoogleProfile } = useAuth();
  const [f, setF] = useState({ name: "", mobile: "", email: "", pin: "", confirm: "" });
  const [exists, setExists] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const set = (k: keyof typeof f) => (v: string) => setF((p) => ({ ...p, [k]: v }));

  useEffect(() => {
    if (googleProfile) setF((p) => ({ ...p, name: p.name || googleProfile.name, email: googleProfile.email }));
  }, [googleProfile]);

  const submit = async () => {
    setError("");
    if (f.name.trim().length < 2) return setError("Please enter your full name.");
    if (!/^(\+\d{8,15}|[6-9]\d{9})$/.test(f.mobile)) return setError("Enter a valid 10-digit mobile number.");
    if (f.email && !/^\S+@\S+\.\S+$/.test(f.email)) return setError("Enter a valid email or leave it empty.");
    if (!/^\d{4}$/.test(f.pin)) return setError("PIN must be exactly 4 digits.");
    if (f.pin !== f.confirm) return setError("PINs do not match.");
    setLoading(true);
    try {
      const r = await api("/auth/register", { auth: false, body: { name: f.name, mobile: f.mobile, email: f.email || null, pin: f.pin, confirm_pin: f.confirm, google_token: googleProfile?.google_token || null } });
      await signIn(r.token);
      setGoogleProfile(null);
      router.replace((next as any) || "/(tabs)/home");
    } catch (e: any) {
      if (e.message === "ACCOUNT_EXISTS") setExists(true);
      else setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="Create account" />
      <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.xl, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        {exists ? (
          <Card tone="sage" testID="register-account-exists" style={{ gap: space.md }}>
            <T v="h2">You already have a TezHelp account</T>
            <T color={colors.muted}>An account with this mobile number or email already exists. Log in with your PIN or Google, or reset your PIN.</T>
            <Button testID="register-exists-login-button" title="Log in" onPress={() => router.replace("/auth/login")} />
            <Button testID="register-exists-reset-button" variant="outline" title="Forgot PIN" onPress={() => router.replace({ pathname: "/auth/verify", params: { purpose: "reset", identifier: f.mobile } })} />
          </Card>
        ) : (
          <>
            <T v="h1">{googleProfile ? "Almost done" : "Join TezHelp"}</T>
            {googleProfile ? (
              <Card tone="sage" testID="register-google-card"><T v="small">Signed in with Google as <T v="small" weight="bold">{googleProfile.email}</T>. Add your mobile and a PIN to finish.</T></Card>
            ) : (
              <>
                <GoogleButton label="Sign up with Google" testID="register-google-button" />
                <T v="caption" color={colors.muted} style={{ textAlign: "center" }}>or fill in your details</T>
              </>
            )}
            <Input testID="register-name-input" label="Full name" value={f.name} onChangeText={set("name")} placeholder="Asha Mehta" autoComplete="name" />
            <PhoneInput testID="register-mobile-input" value={f.mobile} onChangeText={set("mobile")} />
            <Input testID="register-email-input" label={googleProfile ? "Email (from Google)" : "Email (optional)"} value={f.email} editable={!googleProfile} onChangeText={set("email")} placeholder="you@example.com" keyboardType="email-address" autoCapitalize="none" />
            <PinInput testID="register-pin-input" label="Create a 4-digit PIN" value={f.pin} onChange={set("pin")} />
            <PinInput testID="register-confirm-pin-input" label="Confirm PIN" value={f.confirm} onChange={set("confirm")} />
            {error ? <T testID="register-error" v="small" color={colors.error}>{error}</T> : null}
            <Button testID="register-submit-button" title="Create account" loading={loading} onPress={submit} />
            <Button variant="ghost" title="I already have an account" onPress={() => { setGoogleProfile(null); router.replace("/auth/login"); }} testID="register-login-link" />
          </>
        )}
      </KeyboardAwareScrollView>
    </View>
  );
}
