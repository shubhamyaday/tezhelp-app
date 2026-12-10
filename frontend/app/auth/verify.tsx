import React, { useState } from "react";
import { View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import GoogleButton from "@/src/components/GoogleButton";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Header, Input, PinInput, T, toast } from "@/src/ui";

// Activation of admin-created accounts and PIN reset with the 6-digit code shared by TezHelp.
export default function Verify() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const params = useLocalSearchParams<{ purpose?: string; identifier?: string }>();
  const purpose = params.purpose === "reset" ? "reset" : "activate";
  const { signIn } = useAuth();
  const [identifier, setIdentifier] = useState(params.identifier || "");
  const [code, setCode] = useState("");
  const [pin, setPin] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const save = async () => {
    setError("");
    if (pin !== confirm) return setError("PINs do not match.");
    setLoading(true);
    try {
      const r = await api("/auth/set-pin", { auth: false, body: { identifier: identifier.trim(), code, pin, confirm_pin: confirm } });
      await signIn(r.token);
      toast(purpose === "activate" ? "Account activated" : "PIN updated");
      router.replace(r.user.role === "admin" ? "/admin" : r.user.role === "partner" ? "/partner" : r.user.role === "client" ? "/office" : "/offices");
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={purpose === "reset" ? "Reset your PIN" : "Activate your account"} />
      <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.xl, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        <T color={colors.muted}>
          {purpose === "reset"
            ? "Enter the 6-digit reset code from TezHelp support, then choose a new 4-digit PIN. If your account has an email, you can also just log in with Google."
            : "Enter the mobile number TezHelp registered and the 6-digit code we sent you on WhatsApp, then choose your 4-digit PIN."}
        </T>
        <Input testID="verify-identifier-input" label="Mobile number or email" value={identifier} onChangeText={setIdentifier} autoCapitalize="none" keyboardType="email-address" placeholder="98765 43210" />
        <Input testID="verify-code-input" label="6-digit code" value={code} onChangeText={(t) => setCode(t.replace(/\D/g, "").slice(0, 6))} keyboardType="number-pad" maxLength={6} placeholder="••••••" />
        <PinInput testID="verify-pin-input" label="New 4-digit PIN" value={pin} onChange={setPin} />
        <PinInput testID="verify-confirm-pin-input" label="Confirm PIN" value={confirm} onChange={setConfirm} />
        {error ? <T testID="verify-error" v="small" color={colors.error}>{error}</T> : null}
        <Button testID="verify-save-pin-button" title={purpose === "reset" ? "Save new PIN" : "Activate account"} loading={loading} disabled={identifier.trim().length < 5 || code.length !== 6 || pin.length !== 4 || confirm.length !== 4} onPress={save} />
        <Card tone="sage" style={{ gap: space.sm }}>
          <T v="small" weight="bold">Don't have a code?</T>
          <T v="small" color={colors.muted}>Contact TezHelp support and we'll send you one.</T>
          <Button small variant="light" title="Help & support" onPress={() => router.push("/support")} testID="verify-support-button" />
        </Card>
        <GoogleButton label="Continue with Google instead" testID="verify-google-button" />
      </KeyboardAwareScrollView>
    </View>
  );
}
