// Design tokens for Tez (TezHelp brand). Light theme only.
import { useMemo } from "react";
import { Appearance, StyleSheet, useColorScheme } from "react-native";

export type ColorScheme = "light" | "dark";

const light = {
  surface: "#FFF8F3",
  onSurface: "#2B1B2E",
  surfaceSecondary: "#FFFFFF",
  onSurfaceSecondary: "#212523",
  surfaceTertiary: "#F8E9EE",
  onSurfaceTertiary: "#2B1B2E",
  surfaceInverse: "#2B1B2E",
  onSurfaceInverse: "#FFFFFF",
  muted: "#7A6A7D",

  brand: "#C2335C",
  onBrand: "#FFFFFF",
  brandPrimary: "#C2335C",
  onBrandPrimary: "#FFFFFF",
  brandSecondary: "#A32A4D",
  onBrandSecondary: "#FFFFFF",
  brandTertiary: "#FBE6EC",
  onBrandTertiary: "#C2335C",

  success: "#2F7D5B",
  onSuccess: "#FFFFFF",
  warning: "#B7791F",
  onWarning: "#FFFFFF",
  error: "#B42318",
  onError: "#FFFFFF",
  info: "#8E7CC3",
  onInfo: "#FFFFFF",

  border: "#F2DDE3",
  borderStrong: "#E2C4CE",
  divider: "#F2DDE3",
  overlay: "rgba(43,27,46,0.45)",
  warningSoft: "#FDF1DC",
  errorSoft: "#FCE8E6",
};

export type ThemeColors = typeof light;
export const colors = light;
export const defaultScheme = "light" satisfies ColorScheme;
export const themes: { light: ThemeColors; dark?: ThemeColors } = { light };

export function setColorScheme(scheme: ColorScheme | null) {
  Appearance.setColorScheme?.(scheme ?? "unspecified");
}
setColorScheme?.(themes.dark ? null : defaultScheme);

export function useTheme(): { scheme: ColorScheme; colors: ThemeColors } {
  const system = useColorScheme();
  const scheme: ColorScheme = (system === "light" || system === "dark") && themes[system] ? system : defaultScheme;
  return { scheme, colors: themes[scheme] ?? themes.light };
}

export function makeStyles<T extends StyleSheet.NamedStyles<T> | StyleSheet.NamedStyles<any>>(
  factory: (colors: ThemeColors) => T & StyleSheet.NamedStyles<any>,
): () => T {
  return function useStyles(): T {
    const { colors } = useTheme();
    return useMemo(() => StyleSheet.create(factory(colors)), [colors]);
  };
}

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32, xxxl: 48 };
export const radius = { sm: 8, md: 14, lg: 18, xl: 28, pill: 14 };
export const font = {
  regular: "PJS-Regular",
  medium: "PJS-Medium",
  semibold: "PJS-SemiBold",
  bold: "PJS-Bold",
  extrabold: "PJS-ExtraBold",
};
export const LOGO_URL =
  "https://customer-assets-rejwkqb3.emergentagent.net/job_tezhelp-care--3wdwhjzd/artifacts/faa59c8b5762150a_Minimal%20White%20TH%20Monogram%20on%20Forest%20Green-modified.png";
