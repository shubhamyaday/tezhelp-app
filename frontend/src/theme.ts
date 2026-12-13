// Design tokens for Tez (TezHelp brand). Light theme only.
import { useMemo } from "react";
import { Appearance, Platform, StyleSheet, useColorScheme } from "react-native";

/**
 * TezHelp palette. Raw colours live here and nowhere else; screens use the roles in `light` below
 * (the same idea as Astryx's `--color-text-primary`, `--color-background-card`, `--color-accent`).
 *
 *  raspberry  the brand: buttons, links, the logo
 *  plum       ink and dark bands; warm, never pure black
 *  aqua       clean water: prices, delivery, anything "done"
 *  sun        warmth: offers, tips, ratings
 *  lilac      trust: verification, safety
 *  cream      page background
 */
export const palette = {
  raspberry: { 50: "#FFF1F5", 100: "#FBE6EC", 200: "#F6CCD9", 300: "#EE9FB7", 400: "#E06690", 500: "#C2335C", 600: "#A32A4D", 700: "#822140", 800: "#611933", 900: "#3F1022" },
  plum: { 50: "#F6F1F7", 100: "#E9DFEB", 300: "#A58AAB", 500: "#6B4F72", 700: "#43294A", 800: "#2B1B2E", 900: "#1C1120" },
  aqua: { 50: "#EAF8F6", 100: "#D3F1EC", 200: "#A9E3DA", 500: "#1E9E8F", 600: "#16847A", 700: "#106961" },
  sun: { 50: "#FFF7E3", 100: "#FFEDBA", 200: "#FFDD80", 500: "#E8A21C", 600: "#B7791F", 700: "#8A5A12" },
  lilac: { 50: "#F4F0FB", 100: "#E7DFF6", 200: "#CFC1EC", 500: "#7C65C0", 600: "#6450A8", 700: "#4D3D85" },
  cream: { 50: "#FFFCF9", 100: "#FFF8F3", 200: "#FBEEE5" },
};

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
  muted: "#6E5F72",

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

  // Accent families. `soft` is a tinted background, `ink` is readable text on that background (4.5:1 or better).
  aquaSoft: palette.aqua[50], aquaMid: palette.aqua[100], aqua: palette.aqua[500], aquaInk: palette.aqua[700],
  sunSoft: palette.sun[50], sunMid: palette.sun[100], sun: palette.sun[500], sunInk: palette.sun[700],
  lilacSoft: palette.lilac[50], lilacMid: palette.lilac[100], lilac: palette.lilac[500], lilacInk: palette.lilac[700],
  blushSoft: palette.raspberry[50], blushMid: palette.raspberry[100], brandInk: palette.raspberry[700],
  plum: palette.plum[800], plumDeep: palette.plum[900],
  surfaceWarm: palette.cream[200],
  card: "#FFFFFF",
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

/** Soft shadows, tinted with the plum ink so they read warm. Web gets boxShadow; native gets elevation. */
const shadowOf = (y: number, blur: number, a: number, elev: number) =>
  Platform.select<any>({
    web: { boxShadow: `0 ${y}px ${blur}px rgba(43,27,46,${a})` },
    default: { shadowColor: "#2B1B2E", shadowOffset: { width: 0, height: y }, shadowOpacity: a, shadowRadius: blur / 2, elevation: elev },
  });
export const elevation = { none: {}, sm: shadowOf(2, 8, 0.06, 1), md: shadowOf(8, 24, 0.09, 3), lg: shadowOf(20, 48, 0.14, 8) };

/** A CSS gradient on the web; nothing elsewhere (callers also set a flat backgroundColor). */
export const gradient = (angle: number, ...stops: string[]): any =>
  Platform.OS === "web" ? { backgroundImage: `linear-gradient(${angle}deg, ${stops.join(", ")})` } : {};

/** Type scale for page headings. Sizes are [mobile, desktop]. */
export const type = {
  hero: { size: [40, 60], line: [44, 62], track: [-1.4, -2.2] },
  h1: { size: [30, 42], line: [36, 48], track: [-0.8, -1.2] },
  lead: { size: [17, 19], line: [26, 30], track: [0, 0] },
} as const;

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32, xxxl: 48 };
export const radius = { sm: 8, md: 14, lg: 18, xl: 28, xxl: 36, pill: 14 };
export const font = {
  regular: "PJS-Regular",
  medium: "PJS-Medium",
  semibold: "PJS-SemiBold",
  bold: "PJS-Bold",
  extrabold: "PJS-ExtraBold",
};
export const LOGO_URL =
  "https://customer-assets-rejwkqb3.emergentagent.net/job_tezhelp-care--3wdwhjzd/artifacts/faa59c8b5762150a_Minimal%20White%20TH%20Monogram%20on%20Forest%20Green-modified.png";
