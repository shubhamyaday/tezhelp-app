/**
 * Firebase Analytics for the website (project tezhelp-care). The web config below is public by design:
 * it only says which Firebase project to send events to. Access is controlled in the Firebase console.
 * Single-page apps do not reload on navigation, so every route change is sent as a page_view by hand.
 */
import { initializeApp, getApps } from "firebase/app";
import { getAnalytics, isSupported, logEvent, type Analytics } from "firebase/analytics";

const config = {
  apiKey: "AIzaSyDhMgOhzMcwzF2wCQHc9OPtakxz5IA_Nzo",
  authDomain: "tezhelp-care.firebaseapp.com",
  projectId: "tezhelp-care",
  storageBucket: "tezhelp-care.firebasestorage.app",
  messagingSenderId: "1077253763165",
  appId: "1:1077253763165:web:0424d9c1e38a75e7b65db4",
  measurementId: "G-43K5QBV5KG",
};

let analytics: Analytics | null = null;
const ready: Promise<Analytics | null> = (async () => {
  try {
    if (typeof window === "undefined" || !(await isSupported())) return null;   // blocked by the browser or an ad blocker
    const app = getApps()[0] || initializeApp(config);
    analytics = getAnalytics(app);
    return analytics;
  } catch { return null; }
})();

export const track = (event: string, params?: Record<string, any>) => { ready.then((a) => { if (a) logEvent(a, event as any, params); }).catch(() => {}); };
export const trackPage = (path: string) => track("page_view", { page_path: path, page_location: typeof window !== "undefined" ? window.location.href : path, page_title: typeof document !== "undefined" ? document.title : "" });
