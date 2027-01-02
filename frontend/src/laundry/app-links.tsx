import React from "react";
import { Linking, View } from "react-native";

import { usePoll } from "@/src/laundry/kit";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Icon, T } from "@/src/ui";

/** "Get the app": Google Play and App Store buttons from Settings; a store with no link yet says Coming soon. In the app the customer logs in or creates an account, so orders are tracked there. */
export function AppLinks({ compact }: { compact?: boolean }) {
  const { colors } = useTheme();
  const info = usePoll<any>("/laundry/pilot/info", [], 600);
  const a = info.data?.apps || {};
  const store = (url: string, label: string, icon: string, testID: string) => url
    ? <Button key={testID} testID={testID} icon={icon as any} title={label} onPress={() => Linking.openURL(url)} style={{ flex: 1 }} />
    : <View key={testID} testID={testID} style={{ flex: 1, minHeight: 48, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border, alignItems: "center", justifyContent: "center", paddingVertical: 6 }}>
        <T weight="bold" color={colors.muted}>{label}</T><T v="caption" color={colors.muted}>Coming soon</T>
      </View>;
  return (
    <View style={{ gap: space.sm, padding: space.md, borderRadius: radius.md, backgroundColor: colors.brandTertiary }} testID="app-links">
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <Icon name="smartphone" size={20} color={colors.brandPrimary} />
        <T weight="bold">Get the TezHelp app</T>
      </View>
      {compact ? null : <T color={colors.muted}>Log in or create an account in the app. Your bookings, live updates, Pro details and payment all stay in one place.</T>}
      <View style={{ flexDirection: "row", gap: space.sm }}>
        {store(a.android_url, "Google Play", "play", "app-android")}
        {store(a.ios_url, "App Store", "apple", "app-ios")}
      </View>
    </View>
  );
}
