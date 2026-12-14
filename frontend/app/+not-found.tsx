import React from "react";
import { View } from "react-native";
import { useRouter, usePathname } from "expo-router";

import { LegalPage } from "@/src/laundry/legalPage";
import { Logo } from "@/src/laundry/kit";
import { space, useTheme } from "@/src/theme";
import { Button, T } from "@/src/ui";

/** Any address the app does not know. The Terms and Refund pages (with or without .html, or under /legal/) show their in-app copy instead of an error. /privacy and /account are not pages: they show this message. The real Privacy Policy is /privacy.html. */
export default function NotFound() {
  const { colors } = useTheme();
  const router = useRouter();
  const path = usePathname();
  const m = /^\/(?:legal\/)?(terms|refund)(?:\.html)?\/?$/.exec(path || "");
  if (m) return <LegalPage kind={m[1] as any} />;
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface, alignItems: "center", justifyContent: "center", padding: space.xl, gap: space.lg }}>
      <Logo size={44} />
      <T v="h1">We can't find that page</T>
      <T color={colors.muted} style={{ textAlign: "center" }}>The link may be old or mistyped.</T>
      <Button title="Go to TezHelp" onPress={() => router.replace("/")} />
    </View>
  );
}
