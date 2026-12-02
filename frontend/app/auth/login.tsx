import React, { useState } from "react";
import { Pressable, View } from "react-native";
import { Image } from "expo-image";
import { useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import GoogleButton from "@/src/components/GoogleButton";
import { LOGO_URL, space, useTheme } from "@/src/theme";
import { Button, Header, Input, Mascot, PinInput, T } from "@/src/ui";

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
  const [needsActivation, setNeedsActivation] = useState(false);

  const submit = async () => {
    setError("");
    setNeedsActivation(false);
    setLoading(true);
    try {
      const r = await api("/auth/login", { body: { identifier: identifier.trim(), pin }, auth: false });
      await signIn(r.token);
      if (r.user.role === "admin") router.replace("/admin");
      else if (r.user.role === "partner") router.replace("/partner");
      else router.replace((next as any) || "/(tabs)/home");
    } catch (e: any) {
      if (e.message === "ACTIVATION_REQUIRED") {
        setNeedsActivation(true);
        setError("Your account was set up by TezHelp. Activate it with the 6-digit code we sent you, or continue with Google.");
      } else setError(e.message);
      setPin("");
    } finally {
      setLoading(false);
    }
  };

  const codeScreen = (purpose: string) => router.push({ pathname: "/auth/verify", params: { purpose, identifier: identifier.trim() } });

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="" />
      <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.xl, gap: space.xl, paddingBottom: insets.bottom + space.xl }}>
        <View style={{ flexDirection: "row", alignItems: "flex-end", justifyContent: "space-between" }}>
          <Image source={{ uri: LOGO_URL }} style={{ width: 56, height: 56, borderRadius: 28 }} />
          <Mascot pose="welcome" size={140} />
        </View>
        <View style={{ gap: space.sm }}>
          <T v="display">Welcome to Tez</T>
          <T color={colors.muted}>Log in with your mobile number or email and your 4-digit PIN.</T>
        </View>
        <Input testID="login-identifier-input" label="Mobile number or email" value={identifier} onChangeText={setIdentifier} placeholder="98765 43210 or you@example.com" autoCapitalize="none" autoComplete="username" keyboardType="email-address" />
        <PinInput testID="login-pin-input" label="4-digit PIN" value={pin} onChange={setPin} />
        {error ? <T testID="login-error" v="small" color={colors.error}>{error}</T> : null}
        {needsActivation ? <Button testID="login-activate-button" variant="secondary" title="Activate my account" onPress={() => codeScreen("activate")} /> : null}
        <Button testID="login-submit-button" title="Log in" loading={loading} disabled={identifier.trim().length < 5 || pin.length !== 4} onPress={submit} />
        <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
          <Pressable testID="login-forgot-pin-link" onPress={() => codeScreen("reset")} style={{ minHeight: 44, justifyContent: "center" }}>
            <T v="small" weight="bold" color={colors.brandPrimary}>Forgot PIN?</T>
          </Pressable>
          <Pressable testID="login-activate-link" onPress={() => codeScreen("activate")} style={{ minHeight: 44, justifyContent: "center" }}>
            <T v="small" weight="bold" color={colors.brandPrimary}>Activate account</T>
          </Pressable>
        </View>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <View style={{ flex: 1, height: 1, backgroundColor: colors.divider }} />
          <T v="caption" color={colors.muted}>OR</T>
          <View style={{ flex: 1, height: 1, backgroundColor: colors.divider }} />
        </View>
        <GoogleButton label="Log in with Google" testID="login-google-button" />
        <View style={{ gap: space.sm }}>
          <T v="small" color={colors.muted} style={{ textAlign: "center" }}>New to TezHelp?</T>
          <Button testID="login-register-button" variant="outline" title="Create an account" onPress={() => router.push({ pathname: "/auth/register", params: { next: next || "" } })} />
        </View>
        <T v="caption" color={colors.muted} style={{ textAlign: "center" }}>TezHelp partners and vendors: sign in with the number and PIN TezHelp gave you. You'll land on your own work screen.</T>
      </KeyboardAwareScrollView>
    </View>
  );
}
