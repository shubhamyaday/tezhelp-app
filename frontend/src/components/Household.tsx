import React, { useState } from "react";
import { Linking, Pressable, View } from "react-native";

import { api } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Icon, Input, T, toast } from "@/src/ui";

export type Household = {
  id: string; name: string; flat: string; society: string; address: string; locality: string; city: string;
  pincode: string; access_instructions: string; bathrooms: number; preferences?: string; pending_change?: any;
  map_link?: string; lat?: number | null; lng?: number | null;
};

export const householdLine = (h: Household) => [h.flat, h.society, h.address, h.locality, h.city].filter(Boolean).join(", ");
export const hasMapPin = (h: Partial<Household>) => !!(h.map_link || (h.lat != null && h.lng != null));

export function HouseholdForm({ initial, onSaved, adminUserId }: { initial?: Partial<Household>; onSaved: (h: Household) => void; adminUserId?: string }) {
  const { colors } = useTheme();
  const [f, setF] = useState({
    name: initial?.name ?? "Home", flat: initial?.flat ?? "", society: initial?.society ?? "", address: initial?.address ?? "",
    locality: initial?.locality ?? "", city: initial?.city ?? "Gurugram", pincode: initial?.pincode ?? "",
    access_instructions: initial?.access_instructions ?? "", bathrooms: String(initial?.bathrooms ?? 1), preferences: initial?.preferences ?? "", map_link: initial?.map_link ?? "",
  });
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const set = (k: keyof typeof f) => (v: string) => setF((p) => ({ ...p, [k]: v }));

  const save = async () => {
    setErr("");
    if (!f.flat.trim() || f.society.trim().length < 2 || f.locality.trim().length < 2) return setErr("Please add flat/house number, society and locality.");
    setSaving(true);
    try {
      const body = { ...f, bathrooms: Math.max(1, parseInt(f.bathrooms || "1", 10) || 1) };
      const base = adminUserId ? "/admin/households" : "/households";
      const payload = adminUserId ? { ...body, user_id: adminUserId } : body;
      const h = initial?.id ? await api(`${base}/${initial.id}`, { method: "PUT", body: payload }) : await api(base, { body: payload });
      if (h.approval_required) toast("Address change sent to TezHelp for approval", "info");
      else toast("Household saved");
      onSaved(h);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <View style={{ gap: space.md }}>
      <Input testID="household-name-input" label="Household name" value={f.name} onChangeText={set("name")} placeholder="Home, Parents' home…" />
      <Input testID="household-flat-input" label="Flat / house number" value={f.flat} onChangeText={set("flat")} placeholder="B-1204" />
      <Input testID="household-society-input" label="Society / apartment" value={f.society} onChangeText={set("society")} placeholder="DLF The Crest" />
      <Input testID="household-locality-input" label="Locality / sector" value={f.locality} onChangeText={set("locality")} placeholder="Sector 54" />
      <Input testID="household-address-input" label="Street address (optional)" value={f.address} onChangeText={set("address")} />
      <View style={{ flexDirection: "row", gap: space.md }}>
        <View style={{ flex: 1 }}><Input testID="household-city-input" label="City" value={f.city} onChangeText={set("city")} /></View>
        <View style={{ flex: 1 }}><Input testID="household-pincode-input" label="Pincode" value={f.pincode} onChangeText={set("pincode")} keyboardType="number-pad" maxLength={6} /></View>
      </View>
      <View style={{ gap: 6 }}>
        <Input testID="household-maplink-input" label="Map pin (recommended)" value={f.map_link} onChangeText={set("map_link")} placeholder="Paste a Google Maps link" autoCapitalize="none" autoCorrect={false} />
        <T v="caption" color={colors.muted}>Our partner uses this to reach your door without calling. In Google Maps, drop a pin on your building, tap Share, copy the link and paste it here.</T>
        <Pressable onPress={() => Linking.openURL("https://www.google.com/maps")} testID="household-open-maps" accessibilityRole="link" hitSlop={8} style={{ alignSelf: "flex-start" }}>
          <T v="small" weight="bold" color={colors.brandPrimary}>Open Google Maps</T>
        </Pressable>
      </View>
      <View style={{ gap: 6 }}>
        <T v="label" color={colors.onSurfaceTertiary}>Bathrooms at home</T>
        <View style={{ flexDirection: "row", gap: space.sm }}>
          {["1", "2", "3", "4", "5"].map((n) => (
            <Pressable key={n} testID={`household-bathrooms-${n}`} onPress={() => set("bathrooms")(n)} style={{ flex: 1, height: 44, borderRadius: radius.md, borderWidth: 1.5, alignItems: "center", justifyContent: "center", borderColor: f.bathrooms === n ? colors.brandPrimary : colors.border, backgroundColor: f.bathrooms === n ? colors.brandPrimary : colors.surfaceSecondary }}>
              <T v="small" weight="bold" color={f.bathrooms === n ? colors.onBrandPrimary : colors.onSurface}>{n === "5" ? "5+" : n}</T>
            </Pressable>
          ))}
        </View>
      </View>
      <Input testID="household-access-input" label="Access instructions" value={f.access_instructions} onChangeText={set("access_instructions")} placeholder="Gate pass, call guard, pets at home…" multiline />
      {err ? <T testID="household-form-error" v="small" color={colors.error}>{err}</T> : null}
      <Button testID="household-save-button" title="Save household" loading={saving} onPress={save} />
    </View>
  );
}

export function HouseholdOption({ h, selected, onPress }: { h: Household; selected: boolean; onPress: () => void }) {
  const { colors } = useTheme();
  return (
    <Pressable testID={`household-option-${h.id}`} onPress={onPress} style={{ flexDirection: "row", gap: space.md, alignItems: "center", padding: space.lg, borderRadius: radius.lg, borderWidth: 1.5, borderColor: selected ? colors.brandPrimary : colors.border, backgroundColor: colors.surfaceSecondary }}>
      <View style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
        <Icon name="house" size={18} color={colors.brandPrimary} />
      </View>
      <View style={{ flex: 1 }}>
        <T v="h3">{h.name}</T>
        <T v="small" color={colors.muted}>{householdLine(h)}</T>
      </View>
      <Icon name={selected ? "circle-check" : "chevron-right"} size={20} color={selected ? colors.brandPrimary : colors.muted} />
    </Pressable>
  );
}
