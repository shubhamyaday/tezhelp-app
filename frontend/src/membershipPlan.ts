import { useCallback, useState } from "react";
import { useFocusEffect } from "expo-router";

import { api } from "@/src/api";

// The single customer-facing TezHelp Membership (configured in Admin → Catalog → Membership plans).
export function useMembershipPlan() {
  const [plan, setPlan] = useState<any>(null);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setError("");
    try {
      const plans = await api("/catalog/plans", { auth: false });
      setPlan(plans.find((p: any) => p.simple) || plans[0] || false);
    } catch (e: any) {
      setError(e.message);
    }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  return { plan, error, load };
}

export const planPrice = (p: any) => (p?.quote?.due_today ?? p?.price ?? 0) as number;

// Admin writes benefits as "Title — description", one per line.
export const parseBenefit = (b: string) => {
  const [title, ...rest] = b.split(/\s+[—–-]\s+/);
  return { title: title.trim(), text: rest.join(" — ").trim() };
};

export const BENEFIT_ICONS = ["receipt", "badge-percent", "calendar-clock", "house"];
