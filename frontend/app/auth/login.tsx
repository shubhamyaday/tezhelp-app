import React, { useState } from "react";
import { Pressable, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { GuestFrame, IN_APP } from "@/src/laundry/guest-shell";
import { Logo } from "@/src/laundry/kit";
import { useAuth } from "@/src/auth";
import { space, useTheme } from "@/src/theme";
import { Button, Header, Input, PinInput, T } from "@/src/ui";

export default function Login() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { next } = useLocalSearchParams<{ next?: string }>();
  const { signIn } = useAuth();
  const [identifier, setIdentifier] = useState("");
  const [pin, setPin] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const submit = async () => {
    setError("");
    setLoading(true);
    try {
      const r = await api("/auth/login", { body: { identifier: identifier.trim(), pin }, auth: false });
      await signIn(r.token);
      const safe = typeof next === "string" && /^\/(home|orders\/[\w-]{6,40})$/.test(next) ? next : "";
      if (r.user.role === "admin") router.replace("/admin");
      else if (r.user.role === "pro") router.replace("/pro");
      else router.replace((safe || "/home") as any);
    } catch (e: any) {
      setError(e.message === "ACTIVATION_REQUIRED" ? "Your account needs a new PIN. Tap Forgot PIN, or ask TezHelp support to set one." : e.message);
      setPin("");
    } finally {
      setLoading(false);
    }
  };

  const codeScreen = (purpose: string) => router.push({ pathname: "/auth/verify", params: { purpose, identifier: identifier.trim() } });

  return (
    <GuestFrame action={false}>
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      {IN_APP ? null : <Header title="" />}
      <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.xl, gap: space.xl, paddingBottom: insets.bottom + space.xl }}>
        {IN_APP ? null : <Logo size={56} />}
        <View style={{ gap: space.sm }}>
          <T v="display">Sign in to TezHelp</T>
          <T color={colors.muted}>Use your mobile number and 4-digit PIN.</T>
        </View>
        <Input testID="login-identifier-input" label="Mobile number" value={identifier} onChangeText={setIdentifier} placeholder="98765 43210" autoCapitalize="none" autoComplete="username" keyboardType="phone-pad" />
        <PinInput testID="login-pin-input" label="4-digit PIN" value={pin} onChange={setPin} />
        {error ? <T testID="login-error" v="small" color={colors.error}>{error}</T> : null}
        <Button testID="login-submit-button" title="Log in" loading={loading} disabled={identifier.trim().length < 5 || pin.length !== 4} onPress={submit} />
        <Pressable testID="login-forgot-pin-link" onPress={() => codeScreen("reset")} style={{ minHeight: 44, justifyContent: "center", alignSelf: "flex-start" }}>
          <T v="small" weight="bold" color={colors.brandPrimary}>Forgot PIN?</T>
        </Pressable>
        <View style={{ height: 1, backgroundColor: colors.border }} />
        <T weight="bold">New to TezHelp?</T>
        <Button testID="login-create-account" variant="light" title="Create an account" onPress={() => router.push("/auth/register")} />
        <Button testID="login-pro" variant="ghost" title="I want to earn as a Laundry Pro" onPress={() => router.push("/auth/pro")} />
      </KeyboardAwareScrollView>
    </View>
    </GuestFrame>
  );
}
