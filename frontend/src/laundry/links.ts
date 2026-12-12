/** Where the store buttons on the landing page go. Leave empty until the apps are published: the page then shows "Coming soon".
 *  Set EXPO_PUBLIC_APP_STORE_URL and EXPO_PUBLIC_PLAY_STORE_URL at build time, or paste the links here. */
export const APP_STORE_URL = process.env.EXPO_PUBLIC_APP_STORE_URL || "";
export const PLAY_STORE_URL = process.env.EXPO_PUBLIC_PLAY_STORE_URL || "";

/** The policy pages are plain HTML at the root of the site. On the web a relative link keeps the visitor on whichever host they are on; the apps need the full address. */
import { Platform } from "react-native";
export type Legal = "privacy" | "terms" | "refund";
export const LEGAL_LABEL: Record<Legal, string> = { privacy: "Privacy Policy", terms: "Terms of Service", refund: "Refund Policy" };
export const legalUrl = (p: Legal) => (Platform.OS === "web" ? `/${p}.html` : `https://app.tezhelp.com/${p}.html`);
