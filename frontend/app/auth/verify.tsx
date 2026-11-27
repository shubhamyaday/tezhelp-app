import React, { useState } from "react";
import { View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, toE164 } from "@/src/api";
import { useAuth } from "@/src/auth";
import PhoneVerify, { Verified } from "@/src/components/PhoneVerify";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Header, PhoneInput, PinInput, T, toast } from "@/src/ui";

// Activation of admin-created accounts and PIN reset: verify mobile by OTP, then set a PIN.
export default function Verify() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const params = useLocalSearchParams<{ purpose?: string; mobile?: string }>();
  const purpose = params.purpose === "reset" ? "reset" : "activate";
  const { signIn } = useAuth();
  const [mobile, setMobile] = useState(params.mobile || "");
  const [step, setStep] = useState<"mobile" | "otp" | "pin" | "none">(params.mobile ? "otp" : "mobile");
  const [v, setV] = useState<Verified | null>(null);
  const [pin, setPin] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const onVerified = (res: Verified) => {
    setV(res);
    if (res.account_status === "none") return setStep("none");
    if (res.account_status === "inactive") {
      setError("This account is inactive. Please contact TezHelp support.");
      return setStep("mobile");
    }
    setStep("pin");
  };

  const save = async () => {
    setError("");
    if (pin !== confirm) return setError("PINs do not match.");
    setLoading(true);
    try {
      const r = await api("/auth/set-pin", { body: { verification_token: v!.verification_token, pin, confirm_pin: confirm }, auth: false });
      await signIn(r.token);
      toast(v!.account_status === "pending_activation" ? "Account activated" : "PIN updated");
      router.replace(r.user.role === "admin" ? "/admin" : "/(tabs)/home");
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  const title = purpose === "reset" ? "Reset your PIN" : "Activate your account";
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={title} />
      <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.xl, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        <T color={colors.muted}>
          {purpose === "reset" ? "Verify your mobile number with an OTP, then choose a new 4-digit PIN." : "If TezHelp created your account, verify your mobile number to activate it and set your 4-digit PIN."}
        </T>
        {step === "mobile" ? (
          <>
            <PhoneInput testID="verify-mobile-input" value={mobile} onChangeText={setMobile} />
            {error ? <T v="small" color={colors.error}>{error}</T> : null}
            <Button testID="verify-continue-button" title="Continue" disabled={mobile.length < 10} onPress={() => { setError(""); setStep("otp"); }} />
          </>
        ) : step === "otp" ? (
          <>
            <PhoneVerify phoneNumber={toE164(mobile)} onVerified={onVerified} />
            <Button variant="ghost" title="Change number" onPress={() => setStep("mobile")} testID="verify-change-number-button" />
          </>
        ) : step === "pin" ? (
          <>
            <Card tone="sage"><T v="h3">{v?.name ? `Hi ${v.name.split(" ")[0]}, ` : ""}your number is verified.</T></Card>
            <PinInput testID="verify-pin-input" label="New 4-digit PIN" value={pin} onChange={setPin} autoFocus />
            <PinInput testID="verify-confirm-pin-input" label="Confirm PIN" value={confirm} onChange={setConfirm} />
            {error ? <T testID="verify-error" v="small" color={colors.error}>{error}</T> : null}
            <Button testID="verify-save-pin-button" title={purpose === "reset" ? "Save new PIN" : "Activate account"} loading={loading} disabled={pin.length !== 4 || confirm.length !== 4} onPress={save} />
          </>
        ) : (
          <Card tone="sage" testID="verify-no-account" style={{ gap: space.md }}>
            <T v="h2">No account found</T>
            <T color={colors.muted}>There's no TezHelp account for {toE164(mobile)} yet. Create one in a minute.</T>
            <Button title="Create account" onPress={() => router.replace("/auth/register")} testID="verify-register-button" />
          </Card>
        )}
      </KeyboardAwareScrollView>
    </View>
  );
}
