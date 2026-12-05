import { storage } from "@/src/utils/storage";

export const BACKEND_URL = process.env.EXPO_PUBLIC_BACKEND_URL;
export const TOKEN_KEY = "tez_session";
// Uploaded images are stored as "/api/files/<id>"; external links pass through unchanged.
export const fileUrl = (u?: string) => (u && u.startsWith("/api/") ? `${BACKEND_URL}${u}` : u || "");

let memToken: string | null = null;
let tokenLoad: Promise<string | null> | null = null;
let onUnauthorized: (() => void) | null = null;

// Loads the stored session once; every api() call waits for it so a reload never sends an unauthenticated request.
export async function loadToken() {
  tokenLoad ??= (async () => {
    memToken = (await storage.secureGet(TOKEN_KEY, null)) as string | null;
    return memToken;
  })();
  await tokenLoad;
  return memToken; // always the current session (it changes after sign-in / sign-out)
}
export async function saveToken(t: string | null) {
  await loadToken();
  memToken = t;
  if (t) await storage.secureSet(TOKEN_KEY, t);
  else await storage.secureRemove(TOKEN_KEY);
}
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function api<T = any>(path: string, opts: { method?: string; body?: any; auth?: boolean } = {}): Promise<T> {
  await loadToken();
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (memToken && opts.auth !== false) headers.Authorization = `Bearer ${memToken}`;
  let res: Response;
  try {
    res = await fetch(`${BACKEND_URL}/api${path}`, {
      method: opts.method || (opts.body ? "POST" : "GET"),
      headers,
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
  } catch {
    throw new ApiError(0, "You seem to be offline. Check your connection and try again.");
  }
  const text = await res.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    let msg = data?.detail ?? "Something went wrong. Please try again.";
    if (Array.isArray(msg)) msg = msg.map((d: any) => d.msg?.replace("Value error, ", "")).join("\n");
    if (res.status === 401 && headers.Authorization && headers.Authorization === `Bearer ${memToken}`) onUnauthorized?.();
    throw new ApiError(res.status, String(msg));
  }
  return data as T;
}

export const money = (n: number | undefined | null) =>
  "₹" + (Number(n || 0) % 1 === 0 ? Number(n || 0).toLocaleString("en-IN") : Number(n || 0).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));

/** Customers always see prices with GST included. The server sends `<field>_incl_gst`; this falls back to adding GST to the ex-GST field. */
export const withGst = (o: any, key = "price") => {
  const v = o?.[key + "_incl_gst"];
  if (v != null) return Number(v);
  return Math.round(Number(o?.[key] || 0) * (1 + Number(o?.gst_rate || 0) / 100) * 100) / 100;
};

export function fmtDate(ds?: string, opts: Intl.DateTimeFormatOptions = { weekday: "short", day: "numeric", month: "short" }) {
  if (!ds) return "";
  const [y, m, d] = ds.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-IN", opts);
}

/** A real timestamp (with its time), shown in the viewer's time zone. */
export function fmtDateTime(iso?: string | null) {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d.getTime()) ? "" : d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

export function fmtSlot(t?: string) {
  if (!t) return "";
  const [h, m] = t.split(":").map(Number);
  const ap = h >= 12 ? "PM" : "AM";
  return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${ap}`;
}

export function newKey() {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}-${Math.random().toString(36).slice(2, 8)}`;
}

export function toE164(raw: string) {
  const s = raw.replace(/[\s\-()]/g, "");
  if (s.startsWith("+")) return s;
  return "+91" + s.replace(/^0/, "").replace(/^91(?=\d{10}$)/, "");
}

/** "per bathroom" -> "bathroom": service unit labels are written for price lines, we also need them in sentences. */
export const unitName = (label?: string) => String(label || "unit").replace(/^per\s+/i, "");
