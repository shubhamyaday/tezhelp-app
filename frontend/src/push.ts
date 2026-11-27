import { Platform } from "react-native";
import * as Notifications from "expo-notifications";

import { api } from "@/src/api";

// Requests permission only when not yet decided; re-registers token on every launch.
export async function registerForPush() {
  if (Platform.OS === "web") return;
  const current = await Notifications.getPermissionsAsync();
  let status = current.status;
  if (status !== "granted" && current.canAskAgain) {
    status = (await Notifications.requestPermissionsAsync()).status;
  }
  if (status !== "granted") return;
  const tokenResp = await Notifications.getDevicePushTokenAsync();
  await api("/register-push", { body: { platform: Platform.OS, device_token: String(tokenResp.data) } });
}
