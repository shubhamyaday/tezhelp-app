import React, { useEffect, useMemo, useState } from "react";
import { Alert, Platform, Pressable, Switch, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, money } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Chip, Header, Icon, Input, Loading, T, toast } from "@/src/ui";

type Item = { service_id: string; units: string; visits_per_month: string };

function Section({ icon, title, hint, children }: { icon: string; title: string; hint?: string; children: React.ReactNode }) {
  const { colors } = useTheme();
  return (
    <Card style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <View style={{ width: 32, height: 32, borderRadius: radius.pill, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
          <Icon name={icon as any} size={16} color={colors.brandPrimary} />
        </View>
        <View style={{ flex: 1 }}>
          <T v="h3">{title}</T>
          {hint ? <T v="caption" color={colors.muted}>{hint}</T> : null}
        </View>
      </View>
      {children}
    </Card>
  );
}

function Toggle({ id, label, hint, value, onChange }: { id: string; label: string; hint?: string; value: boolean; onChange: (x: boolean) => void }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
      <View style={{ flex: 1 }}>
        <T v="small" weight="semibold">{label}</T>
        {hint ? <T v="caption" color={colors.muted}>{hint}</T> : null}
      </View>
      <Switch testID={id} value={value} onValueChange={onChange} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
    </View>
  );
}

function Stepper({ label, value, onChange, step = 1, min = 0, testID }: { label: string; value: string; onChange: (x: string) => void; step?: number; min?: number; testID: string }) {
  const { colors } = useTheme();
  const n = Number(value) || 0;
  const set = (x: number) => onChange(String(Math.max(min, Math.round(x * 100) / 100)));
  return (
    <View style={{ flex: 1, gap: 4 }}>
      <T v="caption" color={colors.muted}>{label}</T>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <Pressable testID={`${testID}-minus`} accessibilityLabel={`Less ${label}`} onPress={() => set(n - step)} style={{ width: 32, height: 32, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border, alignItems: "center", justifyContent: "center" }}>
          <Icon name="minus" size={14} color={colors.onSurface} />
        </Pressable>
        <T v="h3" testID={testID} style={{ minWidth: 28, textAlign: "center" }}>{n}</T>
        <Pressable testID={`${testID}-plus`} accessibilityLabel={`More ${label}`} onPress={() => set(n + step)} style={{ width: 32, height: 32, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border, alignItems: "center", justifyContent: "center" }}>
          <Icon name="plus" size={14} color={colors.onSurface} />
        </Pressable>
      </View>
    </View>
  );
}

const TIERS = [["", "Standard"], ["premium", "Premium"], ["gold", "Gold"]] as const;

/** Structured membership plan editor. Lives under Admin > Memberships > Plans. Nothing is prefilled except neutral defaults. */
export default function PlanEditor() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id?: string }>();
  const [ready, setReady] = useState(false);
  const [saving, setSaving] = useState(false);
  const [services, setServices] = useState<any[]>([]);
  const [homeExtra, setHomeExtra] = useState<any>({});
  const [v, setV] = useState({
    name: "", headline: "", subheadline: "", description: "", price: "", gst_rate: "18", price_includes_gst: false,
    duration_days: "30", billing_label: "month", commitment_months: "1", billing: "monthly",
    benefits: "", complimentary: "", terms: "", renewal_rule: "", rollover_cap: "0",
    renewal_window_days: "7", cancel_cutoff_hours: "4", reschedule_cutoff_hours: "4",
    household_bound: true, customizable: false, discount_pct: "", simple: false,
    tier: "", setup_method: "self", inspection: false, active: false, archived: false, sort: "50",
  });
  const [items, setItems] = useState<Item[]>([]);
  const set = (k: string, x: any) => setV((p) => ({ ...p, [k]: x }));

  useEffect(() => {
    (async () => {
      const [list, svc] = await Promise.all([api("/admin/catalog/plans"), api("/admin/catalog/services")]);
      setServices(svc.filter((s: any) => s.active !== false));
      const p = id ? list.find((x: any) => x.id === id) : null;
      if (id && !p) throw new Error("Plan not found");
      if (p) {
        const h = p.home || {};
        setHomeExtra(h);
        setItems((p.items || []).map((i: any) => ({ service_id: i.service_id, units: String(i.units ?? 1), visits_per_month: String(i.visits_per_month ?? 1) })));
        setV({
          name: p.name || "", headline: p.headline || "", subheadline: p.subheadline || "", description: p.description || "",
          price: String(p.price ?? ""), gst_rate: String(p.gst_rate ?? 18), price_includes_gst: !!p.price_includes_gst,
          duration_days: String(p.duration_days ?? 30), billing_label: p.billing_label || "month", commitment_months: String(p.commitment_months ?? 1), billing: p.billing || "monthly",
          benefits: (p.benefits || []).join("\n"), complimentary: (p.complimentary || []).map((c: any) => (c.description ? `${c.name} — ${c.description}` : c.name)).join("\n"),
          terms: p.terms || "", renewal_rule: p.renewal_rule || "", rollover_cap: String(p.rollover_cap ?? 0),
          renewal_window_days: String(p.renewal_window_days ?? 7), cancel_cutoff_hours: String(p.cancel_cutoff_hours ?? 4), reschedule_cutoff_hours: String(p.reschedule_cutoff_hours ?? 4),
          household_bound: p.household_bound !== false, customizable: !!p.customizable, discount_pct: p.discount_pct ? String(p.discount_pct) : "", simple: !!p.simple,
          tier: h.tier || "", setup_method: h.setup_method || "self", inspection: !!h.inspection?.included,
          active: !!p.active, archived: !!p.archived, sort: String(p.sort ?? 50),
        });
      }
      setReady(true);
    })().catch((e) => { toast(e.message, "error"); router.canGoBack() ? router.back() : router.replace("/admin"); });
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  const visitsTotal = useMemo(() => items.reduce((a, i) => a + (Number(i.visits_per_month) || 0), 0), [items]);
  const gstNote = useMemo(() => {
    const price = Number(v.price) || 0;
    const rate = Number(v.gst_rate) || 0;
    if (!price) return "";
    return v.price_includes_gst ? `Customer pays ${money(price)} (GST included)` : `Customer pays about ${money(Math.round(price * (1 + rate / 100)))} incl. ${rate}% GST`;
  }, [v.price, v.gst_rate, v.price_includes_gst]);

  const toggleService = (sid: string) => setItems((p) => (p.some((i) => i.service_id === sid) ? p.filter((i) => i.service_id !== sid) : [...p, { service_id: sid, units: "1", visits_per_month: "1" }]));
  const patchItem = (sid: string, k: keyof Item, x: string) => setItems((p) => p.map((i) => (i.service_id === sid ? { ...i, [k]: x } : i)));

  const save = async () => {
    if (!v.name.trim()) return toast("Give the plan a name", "error");
    if (v.price === "" || Number(v.price) < 0) return toast("Enter the monthly price", "error");
    // A plan with no services is a "build your own" plan: it is priced by what the customer picks, so ₹0 is correct.
    if (v.active && !Number(v.price) && items.length) return toast("Set a price before publishing, or remove the services to make it a build-your-own plan", "error");
    setSaving(true);
    try {
      const body: any = {
        name: v.name.trim(), headline: v.headline.trim(), subheadline: v.subheadline.trim(), description: v.description.trim(),
        price: Number(v.price), gst_rate: Number(v.gst_rate) || 0, price_includes_gst: v.price_includes_gst,
        duration_days: Number(v.duration_days) || 30, billing_label: v.billing_label.trim() || "month",
        commitment_months: Number(v.commitment_months) || 1, billing: v.billing,
        items: items.map((i) => ({ service_id: i.service_id, units: Number(i.units) || 1, visits_per_month: Number(i.visits_per_month) || 1 })),
        visits_per_cycle: Math.round(visitsTotal),
        included_service_ids: items.map((i) => i.service_id),
        benefits: v.benefits.split("\n").map((l) => l.trim()).filter(Boolean),
        complimentary: v.complimentary.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => { const [n, ...d] = l.split("—"); return { name: n.trim(), description: d.join("—").trim() }; }),
        terms: v.terms.trim(), renewal_rule: v.renewal_rule.trim(), rollover_cap: Math.max(0, Math.floor(Number(v.rollover_cap) || 0)),
        renewal_window_days: Number(v.renewal_window_days) || 0, cancel_cutoff_hours: Number(v.cancel_cutoff_hours) || 0, reschedule_cutoff_hours: Number(v.reschedule_cutoff_hours) || 0,
        household_bound: v.household_bound, customizable: v.customizable, discount_pct: Number(v.discount_pct) || 0, simple: v.simple,
        active: v.active && !v.archived, archived: v.archived, sort: Number(v.sort) || 50,
      };
      const home = { ...homeExtra };
      if (v.tier) {
        home.tier = v.tier;
        home.setup_method = v.setup_method;
        home.inspection = { duration_mins: 90, reschedule_cutoff_hours: 24, max_reschedules: 2, ...(homeExtra.inspection || {}), included: v.inspection };
      } else { delete home.tier; delete home.setup_method; delete home.inspection; }
      body.home = home;
      if (id) await api(`/admin/catalog/plans/${id}`, { method: "PUT", body });
      else await api("/admin/catalog/plans", { body });
      toast(v.active ? "Plan saved and published" : "Plan saved as draft");
      router.canGoBack() ? router.back() : router.replace("/admin");
    } catch (e: any) { toast(e.message, "error"); } finally { setSaving(false); }
  };

  const remove = () => {
    const run = async () => {
      try { await api(`/admin/catalog/plans/${id}`, { method: "DELETE" }); toast("Plan deleted"); router.canGoBack() ? router.back() : router.replace("/admin"); } catch (e: any) { toast(e.message, "error"); }
    };
    const title = `Delete ${v.name || "this plan"}?`;
    const body = "Members still on it block deletion; unpublish it instead. Past memberships keep their details.";
    if (Platform.OS === "web") { if (window.confirm(`${title}\n\n${body}`)) run(); return; }
    Alert.alert(title, body, [{ text: "Keep", style: "cancel" }, { text: "Delete", style: "destructive", onPress: run }]);
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={id ? "Edit membership plan" : "New membership plan"} />
      {!ready ? <Loading /> : (
        <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.lg, gap: space.md, paddingBottom: insets.bottom + 96 }}>
          <Section icon="badge-check" title="Basics" hint="What customers see on the plan card">
            <Input testID="plan-name" label="Plan name" value={v.name} onChangeText={(x) => set("name", x)} />
            <Input testID="plan-headline" label="Headline" value={v.headline} onChangeText={(x) => set("headline", x)} />
            <Input testID="plan-subheadline" label="Subheadline" value={v.subheadline} onChangeText={(x) => set("subheadline", x)} multiline />
            <Input testID="plan-description" label="Description" value={v.description} onChangeText={(x) => set("description", x)} multiline />
            <T v="label" color={colors.onSurfaceTertiary}>Plan type</T>
            <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
              {TIERS.map(([k, label]) => <Chip key={k || "std"} label={label} selected={v.tier === k} onPress={() => set("tier", k)} testID={`plan-tier-${k || "standard"}`} />)}
            </View>
            {v.tier ? (
              <View style={{ gap: space.sm }}>
                <T v="label" color={colors.onSurfaceTertiary}>Home setup</T>
                <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
                  <Chip label="Customer sets up" selected={v.setup_method === "self"} onPress={() => set("setup_method", "self")} testID="plan-setup-self" />
                  <Chip label="TezHelp-assisted" selected={v.setup_method === "assisted"} onPress={() => set("setup_method", "assisted")} testID="plan-setup-assisted" />
                </View>
                <Toggle id="plan-inspection" label="Includes a home inspection" hint="Shown to members in My Home" value={v.inspection} onChange={(x) => set("inspection", x)} />
              </View>
            ) : null}
          </Section>

          <Section icon="indian-rupee" title="Pricing & billing">
            <View style={{ flexDirection: "row", gap: space.md }}>
              <View style={{ flex: 1 }}><Input testID="plan-price" label={items.length ? "Price (₹)" : "Price (₹), use 0 to let customers build their own"} value={v.price} onChangeText={(x) => set("price", x)} keyboardType="decimal-pad" /></View>
              <View style={{ flex: 1 }}><Input testID="plan-gst" label="GST %" value={v.gst_rate} onChangeText={(x) => set("gst_rate", x)} keyboardType="decimal-pad" /></View>
            </View>
            {gstNote ? <T v="caption" color={colors.muted} testID="plan-gst-note">{gstNote}</T> : null}
            <Toggle id="plan-price-includes-gst" label="Price already includes GST" value={v.price_includes_gst} onChange={(x) => set("price_includes_gst", x)} />
            <View style={{ flexDirection: "row", gap: space.md }}>
              <View style={{ flex: 1 }}><Input testID="plan-duration" label="Billing cycle (days)" value={v.duration_days} onChangeText={(x) => set("duration_days", x)} keyboardType="number-pad" /></View>
              <View style={{ flex: 1 }}><Input testID="plan-billing-label" label="Label (e.g. month)" value={v.billing_label} onChangeText={(x) => set("billing_label", x)} /></View>
            </View>
            <View style={{ flexDirection: "row", gap: space.sm }}>
              <Chip label="Monthly" selected={v.billing === "monthly"} onPress={() => set("billing", "monthly")} testID="plan-billing-monthly" />
              <Chip label="Upfront" selected={v.billing === "upfront"} onPress={() => set("billing", "upfront")} testID="plan-billing-upfront" />
            </View>
            <Input testID="plan-commitment" label="Commitment (months)" value={v.commitment_months} onChangeText={(x) => set("commitment_months", x)} keyboardType="number-pad" />
          </Section>

          <Section icon="sparkles" title="Included services" hint={items.length ? `${items.length} service(s) · ${visitsTotal} visit(s) per month in total` : "Tap services to include them"}>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
              {services.length ? services.map((s) => <Chip key={s.id} label={s.name} selected={items.some((i) => i.service_id === s.id)} onPress={() => toggleService(s.id)} testID={`plan-service-${s.id}`} />) : <T v="caption" color={colors.muted}>Add services in Services & plans first.</T>}
            </View>
            {items.map((i) => {
              const s = services.find((x) => x.id === i.service_id);
              return (
                <View key={i.service_id} testID={`plan-item-${i.service_id}`} style={{ borderWidth: 1, borderColor: colors.border, borderRadius: radius.md, padding: space.md, gap: space.sm }}>
                  <T v="small" weight="semibold">{s?.name || "Service removed"}</T>
                  <View style={{ flexDirection: "row", gap: space.lg }}>
                    <Stepper label="Units per visit" value={i.units} min={1} onChange={(x) => patchItem(i.service_id, "units", x)} testID={`plan-units-${i.service_id}`} />
                    <Stepper label="Visits / month" value={i.visits_per_month} step={0.5} min={0.5} onChange={(x) => patchItem(i.service_id, "visits_per_month", x)} testID={`plan-visits-${i.service_id}`} />
                  </View>
                </View>
              );
            })}
          </Section>

          <Section icon="gift" title="Benefits" hint="One per line. Use “Title — description” for a detail line.">
            <Input testID="plan-benefits" label="Benefits" value={v.benefits} onChangeText={(x) => set("benefits", x)} multiline />
            <Input testID="plan-complimentary" label="Complimentary extras (Name — description)" value={v.complimentary} onChangeText={(x) => set("complimentary", x)} multiline />
          </Section>

          <Section icon="settings-2" title="Rules">
            <Toggle id="plan-household-bound" label="Visits only at the membership home" value={v.household_bound} onChange={(x) => set("household_bound", x)} />
            <Toggle id="plan-customizable" label="Customers can customise services and frequency" value={v.customizable} onChange={(x) => set("customizable", x)} />
            {v.customizable ? <Input testID="plan-discount" label="Extra discount % when customised" value={v.discount_pct} onChangeText={(x) => set("discount_pct", x)} keyboardType="decimal-pad" /> : null}
            <Toggle id="plan-simple" label="Show as the main TezHelp Membership" hint="Used on the simple membership screen" value={v.simple} onChange={(x) => set("simple", x)} />
            <View style={{ flexDirection: "row", gap: space.md }}>
              <View style={{ flex: 1 }}><Input testID="plan-renewal-window" label="Renewal opens (days before end)" value={v.renewal_window_days} onChangeText={(x) => set("renewal_window_days", x)} keyboardType="number-pad" /></View>
              <View style={{ flex: 1 }}><Input testID="plan-cancel-cutoff" label="Cancel cut-off (hrs)" value={v.cancel_cutoff_hours} onChangeText={(x) => set("cancel_cutoff_hours", x)} keyboardType="number-pad" /></View>
            </View>
            <Input testID="plan-reschedule-cutoff" label="Reschedule cut-off (hrs)" value={v.reschedule_cutoff_hours} onChangeText={(x) => set("reschedule_cutoff_hours", x)} keyboardType="number-pad" />
            <Input testID="plan-rollover-cap" label="Unused visits that carry over (per service). 0 = use it or lose it" value={v.rollover_cap} onChangeText={(x) => set("rollover_cap", x.replace(/[^0-9]/g, ""))} keyboardType="number-pad" />
            <Input testID="plan-renewal-rule" label="Renewal rule shown to customers" value={v.renewal_rule} onChangeText={(x) => set("renewal_rule", x)} multiline />
            <Input testID="plan-terms" label="Terms" value={v.terms} onChangeText={(x) => set("terms", x)} multiline />
          </Section>

          <Section icon="eye" title="Visibility">
            <Toggle id="plan-active" label="Published" hint="Visible to customers and purchasable. Drafts stay hidden." value={v.active} onChange={(x) => set("active", x)} />
            <Toggle id="plan-archived" label="Archived" hint="Hidden everywhere; existing members keep their plan" value={v.archived} onChange={(x) => set("archived", x)} />
            <Input testID="plan-sort" label="Sort order" value={v.sort} onChangeText={(x) => set("sort", x)} keyboardType="number-pad" />
          </Section>

          {id ? <Button testID="plan-delete-button" variant="danger" icon="trash-2" title="Delete plan" onPress={remove} /> : null}
        </KeyboardAwareScrollView>
      )}
      <View style={{ position: "absolute", left: 0, right: 0, bottom: 0, padding: space.lg, paddingBottom: insets.bottom + space.md, backgroundColor: colors.surface, borderTopWidth: 1, borderTopColor: colors.border, flexDirection: "row", alignItems: "center", gap: space.md }}>
        <View style={{ flex: 1 }}>
          <T v="small" weight="semibold" numberOfLines={1}>{v.name || "Untitled plan"}</T>
          <T v="caption" color={colors.muted}>{v.active && !v.archived ? "Published" : "Draft"}{v.price ? ` · ${money(Number(v.price))}/${v.billing_label || "month"}` : ""}</T>
        </View>
        <Button testID="plan-save-button" title={id ? "Save plan" : "Create plan"} loading={saving} onPress={save} />
      </View>
    </View>
  );
}
