import React, { useState } from "react";
import { Linking, Platform } from "react-native";
import * as WebBrowser from "expo-web-browser";
import * as ExpoLinking from "expo-linking";
import { useRouter } from "expo-router";

import { useAuth } from "@/src/auth";
import { Button, toast } from "@/src/ui";

WebBrowser.maybeCompleteAuthSession();

const AUTH_URL = "https://auth.emergentagent.com/?redirect=";
const extract = (url?: string | null) => url?.match(/[?#&]session_id=([^&#]+)/)?.[1] ?? null;

// Google sign-in for both "Log in" and "Create account": a known email signs in, a new one continues to the profile step.
export default function GoogleButton({ label = "Continue with Google", testID = "google-signin-button" }: { label?: string; testID?: string }) {
  const router = useRouter();
  const { completeGoogle } = useAuth();
  const [busy, setBusy] = useState(false);

  const go = async () => {
    if (Platform.OS === "web") {
      window.location.href = AUTH_URL + encodeURIComponent(window.location.origin + "/");
      return;
    }
    setBusy(true);
    const redirect = ExpoLinking.createURL("");
    let captured: string | null = null;
    const sub = Linking.addEventListener("url", ({ url }) => { captured = url; });
    try {
      const res = await WebBrowser.openAuthSessionAsync(AUTH_URL + encodeURIComponent(redirect), redirect);
      const sid = extract(res.type === "success" ? res.url : null) || extract(captured) || extract(await Linking.getInitialURL());
      if (!sid) return;
      const out = await completeGoogle(decodeURIComponent(sid));
      router.replace(out === "signed_in" ? "/" : "/auth/register"); // "/" routes Google users without a PIN to create one
    } catch (e: any) {
      toast(e.message || "Google sign-in failed", "error");
    } finally {
      sub.remove();
      setBusy(false);
    }
  };

  return <Button testID={testID} variant="light" icon="mail" title={label} loading={busy} onPress={go} style={{ borderWidth: 1.5 }} />;
}
