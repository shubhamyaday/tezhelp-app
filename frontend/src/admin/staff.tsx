import React, { useState } from "react";
import { Linking, ScrollView, View } from "react-native";

import { api } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Input, Loading, Sheet, T, toast } from "@/src/ui";
import { useLoad } from "./useLoad";

type P = { tick: number; go: (s: string) => void };
const KINDS = [["cleaner", "Cleaner"], ["technician", "Technician"], ["supervisor", "Supervisor"]];

function Form({ p, onClose, onDone }: { p?: any; onClose: () => void; onDone: () => void }) {
  const { colors } = useTheme();
  const [name, setName] = useState(p?.name || "");
  const [mobile, setMobile] = useState(p?.mobile || "");
  const [pin, setPin] = useState("");
  const [kind, setKind] = useState(p?.kind || "cleaner");
  const [active, setActive] = useState(p ? p.status === "active" : true);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await api(p ? `/admin/b2b/staff-list/${p.id}` : "/admin/b2b/staff-list", { method: p ? "PUT" : "POST", body: { name, mobile, pin: pin || null, kind, active } });
      toast(p ? "Saved" : "Staff member added"); onDone(); onClose();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      <Input label="Full name *" value={name} onChangeText={setName} testID="staff-name" />
      <Input label="Mobile number *" value={mobile} onChangeText={setMobile} keyboardType="phone-pad" testID="staff-mobile" />
      <Input label={p ? "New PIN (leave blank to keep the current one)" : "Login PIN, 4 digits *"} value={pin} onChangeText={(v) => setPin(v.replace(/\D/g, "").slice(0, 4))} keyboardType="number-pad" secureTextEntry testID="staff-pin" />
      <View style={{ gap: 6 }}><T v="label">Role</T><View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>{KINDS.map(([k, l]) => <Chip key={k} label={l} selected={kind === k} onPress={() => setKind(k)} />)}</View></View>
      {p ? <Chip label={active ? "Active, can sign in" : "Inactive, signed out"} selected={active} onPress={() => setActive(!active)} /> : null}
      <T v="caption" color={colors.muted}>They sign in to the TezHelp partner app with this mobile number and PIN. Put them on a site from Clients & sites.</T>
      <Button title={p ? "Save" : "Add staff member"} loading={busy} onPress={save} testID="staff-save" />
    </ScrollView>
  );
}

function Rates() {
  const { colors } = useTheme();
  const q = useLoad<any>("/admin/b2b/replacement-rates", []);
  const [c, setC] = useState<string | null>(null);
  const [t, setT] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (!q.data) return null;
  const save = async () => {
    setBusy(true);
    try { await api("/admin/b2b/replacement-rates", { method: "PUT", body: { cleaner: Number(c ?? q.data.cleaner), technician: Number(t ?? q.data.technician) } }); toast("Rates saved"); setC(null); setT(null); q.load(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <Card style={{ gap: space.sm }} testID="rep-rates">
      <T v="h3">Same-day replacement price</T>
      <T v="caption" color={colors.muted}>Offered to an office when its staff have not checked in 15 minutes after the shift starts. Per day, before GST. Leave 0 to offer nothing.</T>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <View style={{ flex: 1 }}><Input label="Cleaner, per day" value={c ?? String(q.data.cleaner || "")} onChangeText={setC} keyboardType="numeric" testID="rate-cleaner" /></View>
        <View style={{ flex: 1 }}><Input label="Technician, per day" value={t ?? String(q.data.technician || "")} onChangeText={setT} keyboardType="numeric" testID="rate-tech" /></View>
      </View>
      <View style={{ flexDirection: "row" }}><Button small title="Save rates" loading={busy} disabled={c === null && t === null} onPress={save} testID="rate-save" /></View>
    </Card>
  );
}

export function StaffSection({ tick }: P) {
  const { colors } = useTheme();
  const q = useLoad<any[]>("/admin/b2b/staff-list", [tick]);
  const [form, setForm] = useState<any>(null);
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  return (
    <View style={{ gap: space.md }}>
      <Rates />
      <Button small icon="plus" title="Add staff member" onPress={() => setForm({})} testID="staff-add" />
      {!q.data.length ? <Empty icon="users" title="No staff yet" text="Add the people who clean and repair at your client offices. They sign in on their phone." /> : q.data.map((p) => (
        <Card key={p.id} onPress={() => setForm(p)} style={{ gap: 4 }} testID={`staff-${p.id}`}>
          <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
            <T v="h3" style={{ flex: 1 }}>{p.name}</T>
            <Badge label={p.client_id ? `Client staff · ${p.client_name}` : "TezHelp staff"} /><Badge label={KINDS.find(([k]) => k === p.kind)?.[1] || "Staff"} />
            {p.status !== "active" ? <Badge label={p.status === "banned" ? "Banned" : "Inactive"} /> : null}
          </View>
          <T color={colors.muted}>{p.mobile}</T>
          <T v="caption" color={colors.muted}>{p.sites.length ? p.sites.map((s: any) => `${s.site} (${s.role})`).join(" · ") : "Not on any site yet"}</T>
          <View style={{ flexDirection: "row" }}><Button small variant="light" icon="phone" title="Call" onPress={() => Linking.openURL(`tel:+91${p.mobile}`)} /></View>
        </Card>
      ))}
      <Sheet visible={!!form} onClose={() => setForm(null)} title={form?.id ? "Edit staff member" : "Add staff member"}>{form ? <Form p={form.id ? form : undefined} onClose={() => setForm(null)} onDone={q.load} /> : null}</Sheet>
    </View>
  );
}
