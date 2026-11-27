import React, { useEffect, useState } from "react";
import { Platform, Pressable, TextInput, View } from "react-native";
import { useAuth as useClerkAuth, useSignIn, useSignUp } from "@clerk/expo";

import { api } from "@/src/api";
import { font, radius, space, useTheme } from "@/src/theme";
import { Button, T } from "@/src/ui";

const RESEND_SECONDS = 30; // Clerk sends one code per number per 30 s; every code is a billed SMS

export type Verified = { verification_token: string; mobile: string; account_status: string; name?: string };

// Mobile OTP via Clerk. On success exchanges the Clerk session for a short-lived
// backend verification token, then signs out of Clerk (Tez sessions use mobile + PIN).
export default function PhoneVerify({ phoneNumber, onVerified }: { phoneNumber: string; onVerified: (v: Verified) => void }) {
  const { colors } = useTheme();
  const { signIn, fetchStatus } = useSignIn();
  const { signUp } = useSignUp();
  const { getToken, isSignedIn, signOut } = useClerkAuth();
  const [code, setCode] = useState("");
  const [mode, setMode] = useState<"idle" | "sign-in-code" | "sign-up-code" | "exchanging">("idle");
  const [message, setMessage] = useState("");
  const [resendIn, setResendIn] = useState(0);
  const busy = fetchStatus === "fetching" || mode === "exchanging";

  useEffect(() => {
    if (resendIn <= 0) return;
    const t = setTimeout(() => setResendIn((s) => s - 1), 1000);
    return () => clearTimeout(t);
  }, [resendIn]);

  useEffect(() => {
    // stale Clerk session from an earlier verification
    if (isSignedIn && mode === "idle") signOut().catch(() => {});
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const exchange = async () => {
    setMode("exchanging");
    try {
      let token: string | null = null;
      for (let i = 0; i < 10 && !token; i++) {
        token = await getToken();
        if (!token) await new Promise((r) => setTimeout(r, 300));
      }
      const v = await api<Verified>("/auth/phone-verified", { body: { clerk_token: token }, auth: false });
      await signOut().catch(() => {});
      onVerified(v);
    } catch (e: any) {
      setMessage(e.message);
      setMode("idle");
    }
  };

  const friendly = (m: string) => (/captcha|bot|human/i.test(m) ? "We couldn't confirm this request. Please try again, or use the mobile app." : m);

  const sendCode = async () => {
    setMessage("");
    if (isSignedIn) await signOut().catch(() => {});
    const { error } = await signIn.create({ identifier: phoneNumber });
    if (!error) {
      await signIn.phoneCode.sendCode({ phoneNumber });
      setResendIn(RESEND_SECONDS);
      return setMode("sign-in-code");
    }
    if ((error as any).errors?.[0]?.code === "form_identifier_not_found") {
      const up = await signUp.create({ phoneNumber });
      if (up.error) return setMessage((up.error as any).errors?.[0]?.longMessage ?? "Could not send a code to that number.");
      await signUp.verifications.sendPhoneCode();
      setResendIn(RESEND_SECONDS);
      return setMode("sign-up-code");
    }
    setMessage(friendly((error as any).errors?.[0]?.longMessage ?? (error as any).longMessage ?? error.message ?? "Could not send a code to that number."));
  };

  const resendCode = async () => {
    if (resendIn > 0 || busy) return;
    setMessage("");
    const { error } = mode === "sign-in-code" ? await signIn.phoneCode.sendCode({ phoneNumber }) : await signUp.verifications.sendPhoneCode();
    if (error) return setMessage((error as any).errors?.[0]?.longMessage ?? "Could not send a new code yet. Try again shortly.");
    setResendIn(RESEND_SECONDS);
  };

  const verifyCode = async () => {
    setMessage("");
    if (mode === "sign-in-code") {
      const { error } = await signIn.phoneCode.verifyCode({ code });
      if (error) return setMessage("That code is not right. Try again.");
      if (signIn.status === "complete") await signIn.finalize({ navigate: () => {} });
      return exchange();
    }
    const { error } = await signUp.verifications.verifyPhoneCode({ code });
    if (error) return setMessage("That code is not right. Try again.");
    if (signUp.status === "complete") await signUp.finalize({ navigate: () => {} });
    return exchange();
  };

  if (mode === "idle") {
    return (
      <View style={{ gap: space.md }}>
        <T v="small" color={colors.muted}>We'll send a 6-digit code by SMS to {phoneNumber}.</T>
        <Button testID="send-code-button" title={busy ? "Please wait…" : "Send OTP"} loading={busy} onPress={sendCode} />
        {Platform.OS === "web" ? <View nativeID="clerk-captcha" /> : null}
        {message ? <T testID="otp-error" v="small" color={colors.error}>{message}</T> : null}
      </View>
    );
  }

  return (
    <View style={{ gap: space.md }}>
      <T v="small" color={colors.muted}>Enter the code sent to {phoneNumber}</T>
      <TextInput
        testID="code-input"
        value={code}
        onChangeText={(t) => setCode(t.replace(/\D/g, "").slice(0, 6))}
        placeholder="••••••"
        placeholderTextColor={colors.muted}
        keyboardType="number-pad"
        autoComplete="sms-otp"
        textContentType="oneTimeCode"
        autoFocus
        style={{ minHeight: 56, borderWidth: 1.5, borderColor: colors.border, borderRadius: radius.md, paddingHorizontal: space.lg, fontFamily: font.bold, fontSize: 22, letterSpacing: 8, color: colors.onSurface, backgroundColor: colors.surfaceSecondary }}
      />
      <Button testID="verify-code-button" title={mode === "exchanging" ? "Verifying…" : "Verify"} loading={busy} disabled={code.length < 6} onPress={verifyCode} />
      <Pressable testID="resend-code-button" disabled={busy || resendIn > 0} onPress={resendCode} style={{ opacity: busy || resendIn > 0 ? 0.5 : 1, paddingVertical: space.sm }}>
        <T v="small" weight="semibold" color={colors.brandPrimary} style={{ textAlign: "center" }}>{resendIn > 0 ? `Send a new code in ${resendIn}s` : "Send a new code"}</T>
      </Pressable>
      {message ? <T testID="code-error" v="small" color={colors.error}>{message}</T> : null}
    </View>
  );
}
