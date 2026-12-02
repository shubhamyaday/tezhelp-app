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

// If the phone's push token changes while the app is open, tell the server.
export function watchPushToken() {
  if (Platform.OS === "web") return () => {};
  const sub = Notifications.addPushTokenListener((t) => {
    api("/register-push", { body: { platform: Platform.OS, device_token: String(t.data) } }).catch(() => {});
  });
  return () => sub.remove();
}

// On sign-out, so the next person using this phone doesn't get this person's notifications.
export async function unregisterPush() {
  if (Platform.OS === "web") return;
  try {
    const t = await Notifications.getDevicePushTokenAsync();
    await api("/unregister-push", { body: { device_token: String(t.data) } });
  } catch {}
}
