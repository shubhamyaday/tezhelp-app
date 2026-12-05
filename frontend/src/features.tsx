// Launch switches from the server (GET /api/config/features). Tez AI and the vendor marketplace are off until phase 2.
// Default is OFF while loading, so nothing flashes on and then disappears.
import React, { useEffect, useState } from "react";
import { Redirect } from "expo-router";

import { api } from "@/src/api";

export type Features = { tez_ai: boolean; vendor_marketplace: boolean; home_profile: boolean };
const OFF: Features = { tez_ai: false, vendor_marketplace: false, home_profile: false };
let current: Features = OFF;
let loaded = false;
let inflight: Promise<void> | null = null;
const listeners = new Set<(f: Features) => void>();

function load() {
  if (!inflight) {
    inflight = api<Features>("/config/features", { auth: false })
      .then((f) => { current = { ...OFF, ...f }; loaded = true; listeners.forEach((l) => l(current)); })
      .catch(() => { /* stay off */ })
      .finally(() => { inflight = null; });
  }
  return inflight;
}

export function useFeatures(): Features & { ready: boolean } {
  const [f, setF] = useState(current);
  useEffect(() => {
    listeners.add(setF);
    load();
    return () => { listeners.delete(setF); };
  }, []);
  return { ...f, ready: loaded };
}

/** Wrap a screen that belongs to a switched-off feature: shows nothing until known, then sends the visitor home when it is off. */
export function FeatureGuard({ feature, children }: { feature: keyof Features; children: React.ReactNode }) {
  const f = useFeatures();
  if (!f.ready) return null;
  if (!f[feature]) return <Redirect href="/(tabs)/home" />;
  return <>{children}</>;
}
