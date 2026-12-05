import React, { useCallback, useEffect, useRef, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { Redirect, useFocusEffect, useRouter } from "expo-router";

import { api, fmtDate, money, newKey } from "@/src/api";
import { useAuth } from "@/src/auth";
import PriceBreakup from "@/src/components/PriceBreakup";
import { radius, space, useTheme } from "@/src/theme";
import { usePayment } from "@/src/usePayment";
import { Badge, Button, Card, Chip, Empty, ErrorView, Footer, Header, Icon, Loading, Row, T, toast } from "@/src/ui";

type Sel = { units: number; frequency: string };

// Compare the home with the plan, then choose the units and frequency you want. Prices come from the admin's rate card.
export default function CustomizePlan() {
  const { colors } = useTheme();
  const router = useRouter();
  const { user, ready } = useAuth();
  const { pay, element } = usePayment();
  const [ov, setOv] = useState<any>(null);
  const [error, setError] = useState("");
  const [sel, setSel] = useState<Record<string, Sel>>({});
  const [quote, setQuote] = useState<any>(null);
  const [when, setWhen] = useState<"renewal" | "now">("renewal");
  const [busy, setBusy] = useState(false);
  const idem = useRef(newKey());

  const load = useCallback(async () => {
    try {
      const o = await api("/home-plan");
      setOv(o);
      const init: Record<string, Sel> = {};
      const saved = o.home_addons?.items || [];
      saved.forEach((i: any) => { init[i.service_id] = { units: i.units, frequency: i.frequency }; });
      setSel(init);
    } catch (e: any) { setError(e.message); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const items = Object.entries(sel).map(([service_id, v]) => ({ service_id, units: v.units, frequency: v.frequency }));
  useEffect(() => {
    if (!items.length) return;
    let live = true;
    api("/home-plan/quote", { body: { items, when } }).then((q) => live && setQuote(q)).catch((e) => live && toast(e.message, "error"));
    return () => { live = false; };
  }, [JSON.stringify(items), when]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!ready) return <Loading />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: "/customize-plan" } }} />;
  if (error) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title="Customise your plan" /><ErrorView message={error} onRetry={load} /></View>;
  if (!ov) return <Loading />;
  if (!ov.membership) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title="Customise your plan" /><Empty icon="sparkles" title="No active membership" text="Join a membership to customise it for your home." /></View>;

  const freq = (k: string) => ov.frequencies.find((f: any) => f.key === k);
  const set = (sid: string, patch: Partial<Sel>) => setSel((p) => ({ ...p, [sid]: { ...(p[sid] ?? { units: 1, frequency: ov.frequencies[0]?.key }), ...patch } }));
  const clear = (sid: string) => setSel((p) => { const n = { ...p }; delete n[sid]; return n; });
  const rows: any[] = ov.coverage;
  const extraServices: any[] = ov.services.filter((s: any) => !rows.some((r) => r.service_id === s.id));

  const save = async () => {
    setBusy(true);
    try {
      const r = await api("/home-plan/adjust", { body: { items, when, idempotency_key: idem.current } });
      if (r.payment) {
        const out = await pay(r.payment);
        if (out.status !== "paid") { if (out.status === "failed") toast(out.reason || "Payment failed. Please try again.", "error"); return; }
        toast("Paid. Extra visits added");
        idem.current = newKey();
        router.replace("/membership/included");
      } else { toast(items.length ? "Saved for your next renewal" : "Customisation removed"); router.replace("/membership/included"); }
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  const Stepper = ({ sid, max, value }: { sid: string; max: number; value: number }) => (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
      <Pressable testID={`cust-minus-${sid}`} accessibilityLabel="Fewer" onPress={() => (value <= 1 ? clear(sid) : set(sid, { units: value - 1 }))} style={{ width: 36, height: 36, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border, alignItems: "center", justifyContent: "center" }}><Icon name="minus" size={16} color={colors.onSurface} /></Pressable>
      <T v="h3" style={{ minWidth: 24, textAlign: "center" }} testID={`cust-units-${sid}`}>{value}</T>
      <Pressable testID={`cust-plus-${sid}`} accessibilityLabel="More" disabled={value >= max} onPress={() => set(sid, { units: Math.min(max, value + 1) })} style={{ width: 36, height: 36, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border, alignItems: "center", justifyContent: "center", opacity: value >= max ? 0.4 : 1 }}><Icon name="plus" size={16} color={colors.onSurface} /></Pressable>
    </View>
  );

  const card = (sid: string, name: string, unitLabel: string, max: number, covered: number, vpm: number | null, home: number | null, gap: number | null) => {
    const on = sel[sid];
    return (
      <Card key={sid} style={{ gap: space.sm }} testID={`cust-${sid}`}>
        <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.sm }}>
          <T v="h3" style={{ flex: 1 }}>{name}</T>
          {gap ? <Badge label={`${gap} more ${unitLabel}${gap > 1 ? "s" : ""} in your home`} /> : null}
        </View>
        <T v="small" color={colors.muted}>
          {covered ? `Your plan covers ${covered} ${unitLabel}${covered > 1 ? "s" : ""} per visit, ${vpm ?? 1} visit(s) a month.` : "Not in your plan."}
          {home != null ? ` Your home has ${home}.` : ""}
        </T>
        {on ? (
          <>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
              <T v="small" weight="semibold">{unitLabel}s per visit</T>
              <Stepper sid={sid} max={max} value={on.units} />
            </View>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
              {ov.frequencies.map((f: any) => <Chip key={f.key} label={f.label} selected={on.frequency === f.key} onPress={() => set(sid, { frequency: f.key })} testID={`cust-freq-${sid}-${f.key}`} />)}
            </View>
            {(() => { const l = shown?.lines?.find((x: any) => x.service_id === sid); return l ? <T v="small" color={l.already_covered ? colors.brandPrimary : colors.onSurface} testID={`cust-price-${sid}`}>{l.already_covered ? "Already covered by your plan" : `+ ${money(l.monthly_extra_ex_gst * (1 + l.gst_rate / 100))} per month incl. GST`}</T> : null; })()}
            <Button small variant="secondary" title="Remove" onPress={() => clear(sid)} />
          </>
        ) : (
          <Button small variant="secondary" title={gap ? `Cover all ${home} ${unitLabel}s` : "Customise"} testID={`cust-start-${sid}`}
            onPress={() => set(sid, { units: Math.max(home ?? 0, covered, 1), frequency: ov.frequencies.find((f: any) => f.visits_per_month === vpm)?.key || ov.frequencies[0]?.key })} />
        )}
      </Card>
    );
  };

  const shown = items.length ? quote : null;
  const due = shown?.due_today || 0;
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="Customise your plan" />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.md, paddingBottom: 140 }}>
        <Card tone="sage" style={{ gap: 2 }}>
          <T weight="bold">{ov.membership.plan_name}</T>
          <T v="small" color={colors.muted}>Renews {fmtDate(ov.membership.end_date, { day: "numeric", month: "short", year: "numeric" })} · {ov.membership.days_left} day(s) left</T>
          {Object.keys(ov.home_units || {}).length ? <T v="small">Your home: {Object.entries(ov.home_units).filter(([k]) => ["bathrooms", "kitchens", "bedrooms"].includes(k)).map(([k, v]) => `${v} ${k}`).join(", ")}</T> : <T v="small" color={colors.muted}>Add your rooms in My Home so we can match the plan to your home.</T>}
        </Card>
        {rows.map((r) => card(r.service_id, r.name, r.unit_label, ov.services.find((s: any) => s.id === r.service_id)?.max_units || 10, r.covered_units_per_visit, r.visits_per_month, r.home_units, r.gap))}
        {extraServices.length ? <T v="label" color={colors.onSurfaceTertiary}>ADD ANOTHER SERVICE</T> : null}
        {extraServices.map((s) => card(s.id, s.name, s.unit_label, s.max_units, 0, null, null, null))}
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <Chip label="From next renewal" selected={when === "renewal"} onPress={() => setWhen("renewal")} testID="cust-when-renewal" />
          <Chip label="Add now (prorated)" selected={when === "now"} onPress={() => setWhen("now")} testID="cust-when-now" />
        </View>
        {shown ? <T v="caption" color={colors.muted}>{shown.note}</T> : null}
        {shown && when === "now" && shown.breakup ? <Card testID="cust-breakup"><PriceBreakup b={shown.breakup} title="Price breakup (due now)" totalLabel="Pay now" zeroLabel="Nothing to pay" /></Card> : null}
        {shown && (when === "renewal" || !shown.breakup) ? (
          <Card testID="cust-monthly-breakup" style={{ gap: 2 }}>
            <T v="h3" style={{ marginBottom: space.xs }}>Extra each month</T>
            <Row label="Price before GST" value={money(shown.monthly_ex_gst)} />
            <Row label="GST" value={money(shown.monthly_gst)} />
            <Row label="Total each month" value={money(shown.monthly_total)} bold />
            <T v="caption" color={colors.muted}>{when === "renewal" ? "Nothing is charged now. This is added when your plan renews." : "Billed each month once added."}</T>
          </Card>
        ) : null}
        <T v="caption" color={colors.muted}>Extras are billed separately from your plan, and only when you pay. You can change this any time before renewal.</T>
      </ScrollView>
      <Footer>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <View style={{ flex: 1 }}>
            <T weight="bold" testID="cust-total">{shown ? `${money(shown.monthly_total)} / month extra` : "No changes"}</T>
            {shown && when === "now" ? <T v="caption" color={colors.muted}>Due now: {money(due)}</T> : null}
          </View>
          <Button title={when === "now" ? (due > 0 ? `Pay ${money(due)}` : "Nothing to pay") : "Save"} loading={busy} disabled={(!items.length && !ov.home_addons) || (when === "now" && due <= 0)} onPress={save} testID="cust-save" />
        </View>
      </Footer>
      {element}
    </View>
  );
}
