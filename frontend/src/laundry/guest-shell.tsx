import React from "react";
import { Platform, View } from "react-native";
import { usePathname, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useT } from "@/src/i18n";
import { BottomTabs, Logo } from "@/src/laundry/kit";
import { space, useTheme } from "@/src/theme";
import { Button } from "@/src/ui";

/** In the phone app, a visitor who is not signed in gets a top bar and a bottom bar around the login, create account and booking screens. On the website the pages stay as they are. */
export const IN_APP = Platform.OS !== "web";

export function GuestTop({ action = true }: { action?: boolean }) {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  return (
    <View style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.lg, paddingBottom: space.sm, flexDirection: "row", alignItems: "center", justifyContent: "space-between", backgroundColor: colors.surface, borderBottomWidth: 1, borderBottomColor: colors.border }} testID="guest-top">
      <Logo size={32} />
      {action ? <Button small variant="outline" title={t("Create account")} testID="guest-create" onPress={() => router.push("/auth/register")} /> : null}
    </View>
  );
}

export function GuestTabs() {
  const { t } = useT();
  const router = useRouter();
  const path = usePathname();
  const value = path.startsWith("/order") ? "book" : path.startsWith("/support") ? "help" : "login";
  const go = (k: string) => router.replace((k === "book" ? "/order" : k === "help" ? "/support" : "/auth/login") as any);
  return <BottomTabs value={value} onChange={go} tabs={[["book", t("Book"), "washing-machine"], ["login", t("Log in"), "log-in"], ["help", t("Help"), "life-buoy"]]} />;
}

/** Wraps a guest screen with the top and bottom bars in the phone app; passes it through on the website. */
export function GuestFrame({ children, action = true }: { children: React.ReactNode; action?: boolean }) {
  const { colors } = useTheme();
  if (!IN_APP) return <>{children}</>;
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <GuestTop action={action} />
      <View style={{ flex: 1 }}>{children}</View>
      <GuestTabs />
    </View>
  );
}
