import { Platform, useWindowDimensions } from "react-native";

/** True on a desktop-sized browser window. Native apps are never "wide". */
export function useWide(min = 960) {
  const { width } = useWindowDimensions();
  return Platform.OS === "web" && width >= min;
}
