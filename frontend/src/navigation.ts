import { Platform } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

export const usesNativeTabs = Platform.OS === "ios" && parseInt(String(Platform.Version), 10) >= 26;

export const TAB_BAR_HEIGHT = 64;

// Space a tab screen must leave at the bottom so content clears the floating tab bar.
export function useTabBarSpace() {
  const insets = useSafeAreaInsets();
  return usesNativeTabs ? insets.bottom : TAB_BAR_HEIGHT + Math.max(insets.bottom, 16) + 8;
}
