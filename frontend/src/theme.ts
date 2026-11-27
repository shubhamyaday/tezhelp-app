// Design tokens for Tez (TezHelp brand). Light theme only.
import { useMemo } from "react";
import { Appearance, StyleSheet, useColorScheme } from "react-native";

export type ColorScheme = "light" | "dark";

const light = {
  surface: "#FDFCF8",
  onSurface: "#212523",
  surfaceSecondary: "#FFFFFF",
  onSurfaceSecondary: "#212523",
  surfaceTertiary: "#E6EDE8",
  onSurfaceTertiary: "#1C2E25",
  surfaceInverse: "#1C2E25",
  onSurfaceInverse: "#FFFFFF",
  muted: "#6F7571",

  brand: "#034C33",
  onBrand: "#FFFFFF",
  brandPrimary: "#034C33",
  onBrandPrimary: "#FFFFFF",
  brandSecondary: "#023B27",
  onBrandSecondary: "#FFFFFF",
  brandTertiary: "#E6EDE8",
  onBrandTertiary: "#034C33",

  success: "#2D7A5D",
  onSuccess: "#FFFFFF",
  warning: "#B88E2F",
  onWarning: "#FFFFFF",
  error: "#D34B4B",
  onError: "#FFFFFF",
  info: "#4A7A8C",
  onInfo: "#FFFFFF",

  border: "#E8EAE8",
  borderStrong: "#C2C9C5",
  divider: "#E8EAE8",
  overlay: "rgba(28,46,37,0.45)",
  warningSoft: "#FBF3E0",
  errorSoft: "#FBEAEA",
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
export const radius = { sm: 8, md: 16, lg: 24, xl: 32, pill: 999 };
export const font = {
  regular: "PJS-Regular",
  medium: "PJS-Medium",
  semibold: "PJS-SemiBold",
  bold: "PJS-Bold",
  extrabold: "PJS-ExtraBold",
};
export const LOGO_URL =
  "https://customer-assets-gfyr7b9c.emergentagent.net/job_76c2b281-5be3-4af2-97b4-8a2a335446c8/artifacts/49d070d489065b50_Minimal%20White%20TH%20Monogram%20on%20Forest%20Green-modified.png";
