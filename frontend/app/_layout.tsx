import React, { useEffect, useState } from "react";
import { Platform, StyleSheet, View } from "react-native";
import { QueryClientProvider } from "@tanstack/react-query";
import { Stack, usePathname, useRouter } from "expo-router";
import { trackPage } from "@/src/analytics";
import { setSeo } from "@/src/seo";
import { useFonts } from "expo-font";
import * as Notifications from "expo-notifications";
import * as Linking from "expo-linking";
import { LogBox } from "react-native";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { KeyboardProvider } from "react-native-keyboard-controller";

import { AuthProvider } from "@/src/auth";
import { ErrorBoundary } from "@/src/components/error-boundary";
import { LangProvider } from "@/src/i18n";
import { queryClient } from "@/src/query-client";
import { colors } from "@/src/theme";
import { Button, Sheet, T, ToastHost } from "@/src/ui";
import { storage } from "@/src/utils/storage";
import { useWide } from "@/src/useWide";

LogBox.ignoreAllLogs(true);

if (Platform.OS !== "web") {
  Notifications.setNotificationHandler({
    handleNotification: async () => ({ shouldShowAlert: true, shouldPlaySound: true, shouldSetBadge: false, shouldShowBanner: true, shouldShowList: true }),
  });
}
if (Platform.OS === "android") {
  Notifications.setNotificationChannelAsync("default", { name: "Default", importance: Notifications.AndroidImportance.MAX, sound: "default" });
}

function PushHandlers() {
  const router = useRouter();
  const [nudge, setNudge] = useState(false);
  useEffect(() => {
    if (Platform.OS === "web") return;
    const open = (data: any) => {
      const url = data?.deeplink || data?.action_url;
      if (!url) return;
      url.startsWith("http") ? Linking.openURL(url) : router.push(url);
    };
    const tapSub = Notifications.addNotificationResponseReceivedListener((r) => open(r.notification.request.content.data || {}));
    Notifications.getLastNotificationResponseAsync().then((r) => r && open(r.notification.request.content.data || {}));
    (async () => {
      const { status, canAskAgain } = await Notifications.getPermissionsAsync();
      if (status !== "denied" || canAskAgain) return;
      const last = await storage.getItem("pushNudgeAt", 0);
      if (last && Date.now() - Number(last) <= 7 * 24 * 3600 * 1000) return;
      setNudge(true);
    })();
    return () => tapSub.remove();
  }, [router]);
  const close = async (settings: boolean) => {
    await storage.setItem("pushNudgeAt", Date.now());
    setNudge(false);
    if (settings) Linking.openSettings();
  };
  return (
    <Sheet visible={nudge} onClose={() => close(false)} title="Turn on notifications" testID="push-nudge-sheet">
      <T color={colors.muted}>Get booking confirmations, visit reminders and Tez updates on your phone.</T>
      <Button testID="push-nudge-settings-button" title="Open Settings" onPress={() => close(true)} />
      <Button testID="push-nudge-later-button" variant="ghost" title="Later" onPress={() => close(false)} />
    </Sheet>
  );
}

/** On a desktop browser the customer app is held at phone width in the middle of the page; the admin dashboard uses the full window. */
function WebFrame({ children }: { children: React.ReactNode }) {
  const wide = useWide(700);
  const path = usePathname();
  useEffect(() => { setSeo(path); trackPage(path); }, [path]);
  if (!wide) return <>{children}</>;
  if (path === "/admin" || path === "/admin/" || path === "/welcome" || path === "/pros") return <>{children}</>;     // the landing page is a full website on a desktop
  const admin = path.startsWith("/admin");
  return (
    <View style={{ flex: 1, backgroundColor: "#E9EEEA", alignItems: "center" }}>
      <View style={{ flex: 1, width: "100%", maxWidth: admin ? 900 : 480, backgroundColor: colors.surface, ...(admin ? {} : { borderLeftWidth: 1, borderRightWidth: 1, borderColor: colors.border }) }}>{children}</View>
    </View>
  );
}

export default function RootLayout() {
  const [loaded, fontError] = useFonts({
    "PJS-Regular": require("../assets/fonts/PlusJakartaSans-Regular.ttf"),
    "PJS-Medium": require("../assets/fonts/PlusJakartaSans-Medium.ttf"),
    "PJS-SemiBold": require("../assets/fonts/PlusJakartaSans-SemiBold.ttf"),
    "PJS-Bold": require("../assets/fonts/PlusJakartaSans-Bold.ttf"),
    "PJS-ExtraBold": require("../assets/fonts/PlusJakartaSans-ExtraBold.ttf"),
  });
  // The website never waits for the fonts. On a first visit over a slow connection the five font files can take longer than the font loader's 6 second limit, which left a blank page
  // until the visitor reloaded. Now the page shows at once in the phone's own font and switches to Plus Jakarta Sans the moment it arrives. The phone apps still wait briefly.
  if (Platform.OS !== "web" && !loaded && !fontError) return <View style={{ flex: 1, backgroundColor: colors.surface }} />;
  return (
      <GestureHandlerRootView style={styles.root}>
        <ErrorBoundary>
          <QueryClientProvider client={queryClient}>
            <KeyboardProvider>
              <AuthProvider>
                <LangProvider>
                  <WebFrame>
                    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.surface } }} />
                  </WebFrame>
                  <PushHandlers />
                  <ToastHost />
                </LangProvider>
              </AuthProvider>
            </KeyboardProvider>
          </QueryClientProvider>
        </ErrorBoundary>
      </GestureHandlerRootView>
  );
}

const styles = StyleSheet.create({ root: { flex: 1 } });
