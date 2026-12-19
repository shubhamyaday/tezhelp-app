/**
 * Website analytics and ad tracking. One call, `track(event, params)`, goes to Google Analytics (Firebase, project tezhelp-care)
 * and to the Meta Pixel. Both IDs below are public: they only say which account receives the events.
 *
 * Events, in the order a customer meets them (GA4 name -> Meta standard event):
 *   page_view         every route change              -> PageView
 *   find_location     pincode checked on the landing  -> FindLocation        {pincode, serviceable}
 *   generate_lead     joined the waitlist             -> Lead                {pincode}
 *   sign_up           customer account created        -> CompleteRegistration
 *   begin_checkout    reached the "Almost done" step  -> InitiateCheckout    {value}
 *   add_payment_info  wallet money added              -> AddPaymentInfo      {value}
 *   purchase          an order is booked              -> Purchase            {value, transaction_id}   <- the conversion to optimise ads for
 *   pro_application   a Laundry Pro applied           -> SubmitApplication
 * Staff screens (/admin) are never tracked, so your own team does not pollute the numbers.
 */
import { initializeApp, getApps } from "firebase/app";
import { initializeAnalytics, isSupported, logEvent, type Analytics } from "firebase/analytics";

const config = {
  apiKey: "AIzaSyDhMgOhzMcwzF2wCQHc9OPtakxz5IA_Nzo",
  authDomain: "tezhelp-care.firebaseapp.com",
  projectId: "tezhelp-care",
  storageBucket: "tezhelp-care.firebasestorage.app",
  messagingSenderId: "1077253763165",
  appId: "1:1077253763165:web:0424d9c1e38a75e7b65db4",
  measurementId: "G-43K5QBV5KG",
};

/** Meta (Facebook and Instagram) Pixel ID from Events Manager. Empty = Meta tracking stays off. */
export const META_PIXEL_ID = (process.env.EXPO_PUBLIC_META_PIXEL_ID || "2211759389692954").trim();

const META_EVENT: Record<string, string> = {
  find_location: "FindLocation", generate_lead: "Lead", sign_up: "CompleteRegistration", begin_checkout: "InitiateCheckout",
  add_payment_info: "AddPaymentInfo", purchase: "Purchase", pro_application: "SubmitApplication", whatsapp_click: "Contact",
};

const staff = () => typeof window !== "undefined" && /^\/admin/.test(window.location.pathname);

const ready: Promise<Analytics | null> = (async () => {
  try {
    if (typeof window === "undefined" || !(await isSupported())) return null;   // blocked by the browser or an ad blocker
    return initializeAnalytics(getApps()[0] || initializeApp(config), { config: { send_page_view: false } });   // page views are sent by trackPage on every route, so the automatic first one is turned off
  } catch { return null; }
})();

function loadPixel() {
  const w = window as any;
  if (!META_PIXEL_ID || w.fbq) return;
  const n: any = (w.fbq = function (...a: any[]) { n.callMethod ? n.callMethod(...a) : n.queue.push(a); });
  if (!w._fbq) w._fbq = n;
  n.push = n; n.loaded = true; n.version = "2.0"; n.queue = [];
  const s = document.createElement("script");
  s.async = true; s.src = "https://connect.facebook.net/en_US/fbevents.js";
  document.head.appendChild(s);
  w.fbq("init", META_PIXEL_ID);
}
if (typeof window !== "undefined") { try { loadPixel(); } catch {} }

const fb = (kind: "track" | "trackCustom", name: string, params?: Record<string, any>, eventID?: string) => {
  try { const w = window as any; if (META_PIXEL_ID && w.fbq) w.fbq(kind, name, params || {}, eventID ? { eventID } : undefined); } catch {}
};

export const track = (event: string, params?: Record<string, any>) => {
  if (staff()) return;
  ready.then((a) => { if (a) logEvent(a, event as any, params); }).catch(() => {});
  const meta = META_EVENT[event];
  if (meta) {
    const p: Record<string, any> = { ...(params || {}) };
    if (typeof p.value === "number") p.currency = p.currency || "INR";
    const id = p.transaction_id ? String(p.transaction_id) : undefined;
    delete p.transaction_id;
    delete p.new_customer;
    fb("track", meta, p, id);          // the order id doubles as Meta's event ID, so a later server-side copy is not counted twice
    if (event === "purchase" && params?.new_customer) fb("trackCustom", "FirstPurchase", p, id ? `first-${id}` : undefined);   // a separate event for new customers, so ads can be credited for them and not for regulars
  }
};

const ATTR_KEYS = ["utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "fbclid"];
/** Where the visitor came from. The first visit with ad tags wins and is kept for 30 days, so an order placed later is still credited to the ad. */
export function attribution(): Record<string, string> {
  try {
    const now = Date.now();
    const q = new URLSearchParams(window.location.search);
    const fresh: Record<string, string> = {};
    for (const k of ATTR_KEYS) { const v = q.get(k); if (v) fresh[k] = v.slice(0, 100); }
    const saved = JSON.parse(window.localStorage.getItem("tz_attr") || "null");
    if (Object.keys(fresh).length && !(saved && now - saved.at < 30 * 86400000 && !fresh.fbclid)) {
      window.localStorage.setItem("tz_attr", JSON.stringify({ at: now, v: fresh }));
      return fresh;
    }
    return saved && now - saved.at < 30 * 86400000 ? saved.v : {};
  } catch { return {}; }
}
if (typeof window !== "undefined") attribution();                  // save the tags on the very first page load

export const trackPage = (path: string) => {
  if (staff()) return;
  track("page_view", { page_path: path, page_location: window.location.href, page_title: document.title });
  fb("track", "PageView");
};
