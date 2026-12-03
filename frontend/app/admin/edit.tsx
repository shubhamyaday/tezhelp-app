import React, { useEffect, useState } from "react";
import { Alert, Platform, Switch, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import ImageField from "@/src/components/ImageField";
import { space, useTheme } from "@/src/theme";
import { Button, Chip, Header, Input, Loading, T, toast } from "@/src/ui";

type F = { k: string; label: string; t: "text" | "multi" | "num" | "bool" | "lines" | "services" | "plans" | "weekdays" | "comp" | "json" | "image" };
const FORMS: Record<string, F[]> = {
  services: [
    { k: "name", label: "Service name", t: "text" }, { k: "description", label: "Description", t: "multi" }, { k: "category", label: "Category", t: "text" },
    { k: "price", label: "Price (₹, before GST)", t: "num" }, { k: "gst_rate", label: "GST %", t: "num" }, { k: "unit_label", label: "Unit name (bathroom, kitchen, kg, item…)", t: "text" },
    { k: "incentive_per_unit", label: "Partner incentive (₹ per unit, paid to full-time partners on top of salary — blank = none)", t: "num" }, { k: "member_price", label: "Member price (₹, before GST — blank = the default member discount from the rate card)", t: "num" }, { k: "coming_soon", label: "Show as Coming Soon (when not enabled)", t: "bool" },
    { k: "min_units", label: "Minimum units per booking", t: "num" }, { k: "max_units", label: "Maximum units per booking", t: "num" },
    { k: "duration_mins", label: "Duration (minutes)", t: "num" }, { k: "image_url", label: "Service poster (landscape 16:9)", t: "image" },
    { k: "includes", label: "What's included (one per line)", t: "lines" }, { k: "instructions", label: "Service instructions", t: "multi" },
    { k: "min_lead_hours", label: "Minimum booking notice (hours)", t: "num" }, { k: "slot_capacity", label: "Bookings per slot (0 = global setting)", t: "num" },
    { k: "available_weekdays", label: "Available days", t: "weekdays" }, { k: "blocked_dates", label: "Blocked dates (YYYY-MM-DD, one per line)", t: "lines" },
    { k: "one_time_enabled", label: "Available as one-time booking (off = members only)", t: "bool" }, { k: "active", label: "Enabled", t: "bool" }, { k: "sort", label: "Sort order", t: "num" },
  ],
  addons: [
    { k: "name", label: "Add-on name", t: "text" }, { k: "description", label: "Description", t: "multi" }, { k: "price", label: "Price (₹, before GST)", t: "num" },
    { k: "gst_rate", label: "GST %", t: "num" }, { k: "duration_mins", label: "Extra duration (minutes)", t: "num" }, { k: "max_qty", label: "Max quantity per booking", t: "num" },
    { k: "service_ids", label: "Linked services", t: "services" }, { k: "plan_ids", label: "Linked membership plans (eligibility)", t: "plans" },
    { k: "member_only", label: "Only for members of linked plans", t: "bool" }, { k: "active", label: "Enabled", t: "bool" }, { k: "sort", label: "Sort order", t: "num" },
  ],
  plans: [
    { k: "name", label: "Plan name", t: "text" }, { k: "simple", label: "This is the customer-facing TezHelp Membership", t: "bool" },
    { k: "headline", label: "Membership headline", t: "text" }, { k: "subheadline", label: "Membership subheadline", t: "multi" },
    { k: "description", label: "Description", t: "multi" }, { k: "price", label: "Price per month (₹)", t: "num" },
    { k: "price_includes_gst", label: "Price already includes GST", t: "bool" },
    { k: "gst_rate", label: "GST %", t: "num" }, { k: "duration_days", label: "Billing duration (days)", t: "num" }, { k: "billing_label", label: "Billing label (e.g. month)", t: "text" },
    { k: "items", label: 'Included services (JSON: [{"service_id":"…","units":1,"visits_per_month":1}])', t: "json" },
    { k: "commitment_months", label: "Commitment (months)", t: "num" }, { k: "billing", label: "Billing structure: monthly or upfront", t: "text" },
    { k: "customizable", label: "Customers can customise services, units & frequency", t: "bool" },
    { k: "discount_pct", label: "Extra discount % when customised", t: "num" },
    { k: "products", label: 'Products/tools (JSON: [{"id":"kit","name":"Microfibre kit","price_per_month":0}])', t: "json" },
    { k: "visits_per_cycle", label: "Legacy: visits per period", t: "num" }, { k: "included_service_ids", label: "Included services", t: "services" },
    { k: "complimentary", label: "Complimentary services (one per line: Name — description)", t: "comp" }, { k: "benefits", label: "Benefits (one per line: Title — description)", t: "lines" },
    { k: "terms", label: "Terms", t: "multi" }, { k: "renewal_rule", label: "Renewal rule shown to customers", t: "multi" },
    { k: "renewal_window_days", label: "Renewal opens (days before end)", t: "num" }, { k: "cancel_cutoff_hours", label: "Cancel cut-off (hours)", t: "num" },
    { k: "reschedule_cutoff_hours", label: "Reschedule cut-off (hours)", t: "num" }, { k: "household_bound", label: "Visits only at the membership household", t: "bool" },
    { k: "active", label: "Published (visible to customers)", t: "bool" }, { k: "archived", label: "Archived", t: "bool" }, { k: "sort", label: "Sort order", t: "num" },
  ],
};
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function confirmDelete(title: string, onYes: () => void) {
  const body = "It will be removed from the app for good. Past bookings keep their details.";
  if (Platform.OS === "web") {
    if (window.confirm(`${title}\n\n${body}`)) onYes();
    return;
  }
  Alert.alert(title, body, [{ text: "Keep", style: "cancel" }, { text: "Delete", style: "destructive", onPress: onYes }]);
}

export default function EditEntity() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { entity, id } = useLocalSearchParams<{ entity: string; id?: string }>();
  const [v, setV] = useState<any>(null);
  const [services, setServices] = useState<any[]>([]);
  const [plans, setPlans] = useState<any[]>([]);
  const [saving, setSaving] = useState(false);
  const fields = FORMS[entity || "services"];

  useEffect(() => {
    (async () => {
      const [list, s, p] = await Promise.all([api(`/admin/catalog/${entity}`), api("/admin/catalog/services"), api("/admin/catalog/plans")]);
      setServices(s);
      setPlans(p);
      const cur = id ? list.find((x: any) => x.id === id) : { active: true, gst_rate: 18, available_weekdays: [0, 1, 2, 3, 4, 5, 6], one_time_enabled: true, max_qty: 1, household_bound: true, visits_per_cycle: 1, duration_days: 30, sort: 1 };
      const init: any = {};
      fields.forEach((f) => {
        const raw = cur?.[f.k];
        init[f.k] = f.t === "json" ? JSON.stringify(raw ?? [], null, 1) : f.t === "lines" ? (raw || []).join("\n") : f.t === "comp" ? (raw || []).map((c: any) => (c.description ? `${c.name} — ${c.description}` : c.name)).join("\n") : f.t === "num" ? (raw ?? "") + "" : raw ?? (["services", "plans", "weekdays"].includes(f.t) ? [] : f.t === "bool" ? false : "");
      });
      setV(init);
    })().catch((e) => toast(e.message, "error"));
  }, [entity, id]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = async () => {
    setSaving(true);
    try {
      const body: any = {};
      fields.forEach((f) => {
        const x = v[f.k];
        if (f.t === "json") { try { body[f.k] = JSON.parse(x || "[]"); } catch { throw new Error(`${f.label.split(" (")[0]}: invalid JSON`); } }
        else if (f.t === "num") body[f.k] = x === "" ? (f.k === "member_price" ? null : f.k === "incentive_per_unit" ? 0 : undefined) : Number(x);
        else if (f.t === "lines") body[f.k] = x.split("\n").map((l: string) => l.trim()).filter(Boolean);
        else if (f.t === "comp") body[f.k] = x.split("\n").map((l: string) => l.trim()).filter(Boolean).map((l: string) => { const [n, ...d] = l.split("—"); return { name: n.trim(), description: d.join("—").trim() }; });
        else body[f.k] = x;
      });
      if (id) await api(`/admin/catalog/${entity}/${id}`, { method: "PUT", body });
      else await api(`/admin/catalog/${entity}`, { body });
      toast("Saved");
      router.canGoBack() ? router.back() : router.replace("/admin");
    } catch (e: any) { toast(e.message, "error"); } finally { setSaving(false); }
  };

  const remove = () => confirmDelete(`Delete ${v?.name || "this item"}?`, async () => {
    try {
      await api(`/admin/catalog/${entity}/${id}`, { method: "DELETE" });
      toast("Deleted");
      router.canGoBack() ? router.back() : router.replace("/admin");
    } catch (e: any) { toast(e.message, "error"); }
  });

  const toggleIn = (k: string, val: any) => setV((p: any) => ({ ...p, [k]: p[k].includes(val) ? p[k].filter((y: any) => y !== val) : [...p[k], val] }));

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={`${id ? "Edit" : "New"} ${entity === "addons" ? "add-on" : entity === "plans" ? "membership plan" : "service"}`} />
      {!v ? <Loading /> : (
        <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.lg, gap: space.md, paddingBottom: insets.bottom + space.xl }}>
          {fields.map((f) => {
            if (f.t === "bool") return (
              <View key={f.k} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
                <T v="small" weight="semibold" style={{ flex: 1 }}>{f.label}</T>
                <Switch testID={`edit-${f.k}`} value={!!v[f.k]} onValueChange={(x) => setV({ ...v, [f.k]: x })} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
              </View>
            );
            if (f.t === "services" || f.t === "plans" || f.t === "weekdays") {
              const opts = f.t === "weekdays" ? DAYS.map((d, i) => ({ id: i, name: d })) : f.t === "services" ? services : plans;
              return (
                <View key={f.k} style={{ gap: 6 }}>
                  <T v="label" color={colors.onSurfaceTertiary}>{f.label}</T>
                  <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                    {opts.length ? opts.map((o: any) => <Chip key={o.id} label={o.name} selected={v[f.k].includes(o.id)} onPress={() => toggleIn(f.k, o.id)} testID={`edit-${f.k}-${o.id}`} />) : <T v="caption" color={colors.muted}>None available</T>}
                  </View>
                </View>
              );
            }
            if (f.t === "image") return <ImageField key={f.k} testID={`edit-${f.k}`} label={f.label} value={v[f.k]} onChange={(x) => setV((p: any) => ({ ...p, [f.k]: x }))} />;
            return <Input key={f.k} testID={`edit-${f.k}`} label={f.label} value={v[f.k]} onChangeText={(x) => setV({ ...v, [f.k]: x })} multiline={["multi", "lines", "comp", "json"].includes(f.t)} autoCorrect={f.t !== "json"} keyboardType={f.t === "num" ? "decimal-pad" : "default"} autoCapitalize={f.k === "image_url" || f.t === "json" || f.k === "billing" ? "none" : "sentences"} />;
          })}
          <Button testID="edit-save-button" title="Save" loading={saving} onPress={save} />
          {id ? <Button testID="edit-delete-button" variant="danger" icon="trash-2" title="Delete permanently" onPress={remove} /> : null}
        </KeyboardAwareScrollView>
      )}
    </View>
  );
}
