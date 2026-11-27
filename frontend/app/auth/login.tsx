import React, { useState } from "react";
import { Pressable, View } from "react-native";
import { Image } from "expo-image";
import { useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, toE164 } from "@/src/api";
import { useAuth } from "@/src/auth";
import { LOGO_URL, space, useTheme } from "@/src/theme";
import { Button, Header, Mascot, PhoneInput, PinInput, T } from "@/src/ui";

export default function Login() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { next } = useLocalSearchParams<{ next?: string }>();
  const { signIn } = useAuth();
  const [mobile, setMobile] = useState("");
  const [pin, setPin] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [needsActivation, setNeedsActivation] = useState(false);

  const submit = async () => {
    setError("");
    setNeedsActivation(false);
    setLoading(true);
    try {
      const r = await api("/auth/login", { body: { mobile, pin }, auth: false });
      await signIn(r.token);
      if (r.user.role === "admin") router.replace("/admin");
      else router.replace((next as any) || "/(tabs)/home");
    } catch (e: any) {
      if (e.message === "ACTIVATION_REQUIRED") {
        setNeedsActivation(true);
        setError("Your account was set up by TezHelp. Verify your mobile number to activate it and create your PIN.");
      } else setError(e.message);
      setPin("");
    } finally {
      setLoading(false);
    }
  };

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
          <T color={colors.muted}>Log in with your mobile number and 4-digit PIN.</T>
        </View>
        <PhoneInput testID="login-mobile-input" value={mobile} onChangeText={setMobile} />
        <PinInput testID="login-pin-input" label="4-digit PIN" value={pin} onChange={setPin} />
        {error ? <T testID="login-error" v="small" color={colors.error}>{error}</T> : null}
        {needsActivation ? (
          <Button testID="login-activate-button" variant="secondary" title="Activate my account" onPress={() => router.push({ pathname: "/auth/verify", params: { purpose: "activate", mobile: toE164(mobile) } })} />
        ) : null}
        <Button testID="login-submit-button" title="Log in" loading={loading} disabled={mobile.length < 10 || pin.length !== 4} onPress={submit} />
        <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
          <Pressable testID="login-forgot-pin-link" onPress={() => router.push({ pathname: "/auth/verify", params: { purpose: "reset", mobile: mobile ? toE164(mobile) : "" } })} style={{ paddingVertical: space.sm }}>
            <T v="small" weight="bold" color={colors.brandPrimary}>Forgot PIN?</T>
          </Pressable>
          <Pressable testID="login-activate-link" onPress={() => router.push({ pathname: "/auth/verify", params: { purpose: "activate", mobile: mobile ? toE164(mobile) : "" } })} style={{ paddingVertical: space.sm }}>
            <T v="small" weight="bold" color={colors.brandPrimary}>Activate account</T>
          </Pressable>
        </View>
        <View style={{ height: 1, backgroundColor: colors.divider }} />
        <View style={{ gap: space.sm }}>
          <T v="small" color={colors.muted} style={{ textAlign: "center" }}>New to TezHelp?</T>
          <Button testID="login-register-button" variant="outline" title="Create an account" onPress={() => router.push({ pathname: "/auth/register", params: { next: next || "" } })} />
        </View>
      </KeyboardAwareScrollView>
    </View>
  );
}
