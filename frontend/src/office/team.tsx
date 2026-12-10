import React, { useState } from "react";
import { Linking, ScrollView, View } from "react-native";

import { api } from "@/src/api";
import { ChecklistSheet, Pick, SiteForm } from "@/src/admin/clients";
import { useLoad } from "@/src/admin/useLoad";
import { space, useTheme } from "@/src/theme";
import { QrSheet, SuppliesSheet } from "./qr";
import { Badge, Button, Card, Chip, Empty, ErrorView, Input, Loading, Sheet, T, toast } from "@/src/ui";

const KINDS = ["cleaner", "technician"];

function StaffForm({ p, onClose, onDone }: { p?: any; onClose: () => void; onDone: () => void }) {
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
      await api(p ? `/office/staff/${p.id}` : "/office/staff", { method: p ? "PUT" : "POST", body: { name, mobile, pin: pin || null, kind, active } });
      toast(p ? "Saved" : "Added. They can sign in now."); onDone(); onClose();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      <Input label="Full name *" value={name} onChangeText={setName} testID="ostaff-name" />
      <Input label="Mobile number *" value={mobile} onChangeText={setMobile} keyboardType="phone-pad" testID="ostaff-mobile" />
      <Input label={p ? "New PIN (leave blank to keep the current one)" : "Login PIN, 4 digits *"} value={pin} onChangeText={(v) => setPin(v.replace(/\D/g, "").slice(0, 4))} keyboardType="number-pad" secureTextEntry testID="ostaff-pin" />
      <Pick label="Role" options={KINDS} value={kind} onChange={setKind} />
      {p ? <Chip label={active ? "Active, can sign in" : "Switched off, signed out"} selected={active} onPress={() => setActive(!active)} /> : null}
      <T v="caption" color={colors.muted}>They sign in to the TezHelp app with this mobile number and PIN, and check in at the site. Put them on a site from the Sites list.</T>
      <Button title={p ? "Save" : "Add staff member"} loading={busy} disabled={name.trim().length < 2 || mobile.trim().length < 10 || (!p && pin.length !== 4)} onPress={save} testID="ostaff-save" />
    </ScrollView>
  );
}

function AssignSheet({ site, staff, onClose, onChanged }: { site: any; staff: any[]; onClose: () => void; onChanged: () => void }) {
  const { colors } = useTheme();
  const taken = new Set((site.staff || []).map((s: any) => s.partner_id));
  const add = async (p: any) => {
    try { await api(`/office/sites/${site.id}/staff`, { body: { partner_id: p.id, role: p.kind } }); toast("Added to the site"); onChanged(); onClose(); }
    catch (e: any) { toast(e.message, "error"); }
  };
  const list = staff.filter((p) => p.status === "active");
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }}>
      {!list.length ? <Empty icon="users" title="No active staff" text="Add a staff member first, then put them on this site." /> : list.map((p) => (
        <Card key={p.id} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <View style={{ flex: 1 }}><T weight="bold">{p.name}</T><T v="caption" color={colors.muted}>{p.kind} · {p.mobile}</T></View>
          {taken.has(p.id) ? <Badge label="On site" /> : <Button small title="Add" onPress={() => add(p)} />}
        </Card>
      ))}
    </ScrollView>
  );
}

function SiteCard({ s, staff, reload }: { s: any; staff: any[]; reload: () => void }) {
  const { colors } = useTheme();
  const [edit, setEdit] = useState(false);
  const [list, setList] = useState(false);
  const [add, setAdd] = useState(false);
  const [qr, setQr] = useState(false);
  const [tpl, setTpl] = useState<any>(null);
  const openList = async () => {
    try { const r = await api(`/office/sites/${s.id}/checklist`); setTpl({ ...s, checklist: r.items.map((i: any) => ({ ...i })) }); setList(true); } catch (e: any) { toast(e.message, "error"); }
  };
  const remove = async (pid: string) => { try { await api(`/office/sites/${s.id}/staff/${pid}`, { method: "DELETE" }); reload(); } catch (e: any) { toast(e.message, "error"); } };
  return (
    <Card style={{ gap: space.xs }} testID={`osite-${s.id}`}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}><T v="h3" style={{ flex: 1 }}>{s.name}</T>{s.status !== "active" ? <Badge label="Inactive" /> : null}</View>
      <T color={colors.muted}>{s.address}, {s.city}</T>
      <T v="small" color={colors.muted}>{s.shift?.start} to {s.shift?.end}</T>
      {(s.staff || []).map((m: any) => (
        <View key={m.partner_id} style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
          <T style={{ flex: 1 }}>{m.name} <T v="caption" color={colors.muted}>{m.role}</T></T>
          <Button small variant="ghost" title="Remove" onPress={() => remove(m.partner_id)} />
        </View>
      ))}
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", marginTop: space.xs }}>
        <Button small icon="user-plus" title="Add staff" onPress={() => setAdd(true)} testID={`osite-add-${s.id}`} />
        <Button small variant="light" icon="grid" title="QR codes" onPress={() => setQr(true)} testID={`osite-qr-${s.id}`} />
        <Button small variant="light" title="Checklist" onPress={openList} />
        <Button small variant="light" title="Edit site" onPress={() => setEdit(true)} />
      </View>
      <Sheet visible={qr} onClose={() => setQr(false)} title={`QR codes for ${s.name}`}>{qr ? <QrSheet site={s} /> : null}</Sheet>
      <Sheet visible={edit} onClose={() => setEdit(false)} title="Edit site"><SiteForm office cid="" initial={s} onClose={() => setEdit(false)} onSaved={() => { setEdit(false); reload(); }} /></Sheet>
      <Sheet visible={add} onClose={() => setAdd(false)} title={`Add staff to ${s.name}`}><AssignSheet site={s} staff={staff} onClose={() => setAdd(false)} onChanged={reload} /></Sheet>
      <Sheet visible={list} onClose={() => setList(false)} title={`Checklist for ${s.name}`}>{tpl ? <ChecklistSheet office site={tpl} onClose={() => setList(false)} onSaved={() => { setList(false); reload(); }} /> : null}</Sheet>
    </Card>
  );
}

export function TeamTab({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const q = useLoad<any>("/office/me", [tick]);
  const [view, setView] = useState<"sites" | "staff">("sites");
  const [addSite, setAddSite] = useState(false);
  const [form, setForm] = useState<any>(null);
  const [sup, setSup] = useState(false);
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  const { sites, staff } = q.data;
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <Chip label={`Sites (${sites.length})`} selected={view === "sites"} onPress={() => setView("sites")} testID="off-sites" />
        <Chip label={`Staff (${staff.length})`} selected={view === "staff"} onPress={() => setView("staff")} testID="off-staff" />
      </View>
      {view === "sites" ? (
        <>
          <View style={{ flexDirection: "row" }}><Button small icon="plus" title="Add site" onPress={() => setAddSite(true)} testID="osite-new" /><View style={{ width: space.sm }} /><Button small variant="light" title="Supply items" onPress={() => setSup(true)} /></View>
          {!sites.length ? <Empty icon="building" title="Add your first site" text="A site is the floor or branch where your staff work. Add its address and shift timings." /> : sites.map((s: any) => <SiteCard key={s.id} s={s} staff={staff} reload={q.load} />)}
        </>
      ) : (
        <>
          <View style={{ flexDirection: "row" }}><Button small icon="plus" title="Add cleaner or technician" onPress={() => setForm({})} testID="ostaff-new" /></View>
          {!staff.length ? <Empty icon="users" title="No staff yet" text="Add your own cleaners and technicians. They sign in on their phone and check in at your site." /> : staff.map((p: any) => (
            <Card key={p.id} onPress={() => setForm(p)} style={{ gap: 4 }}>
              <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
                <T v="h3" style={{ flex: 1 }}>{p.name}</T><Badge label={p.kind === "technician" ? "Our technician" : "Our cleaner"} />{p.status !== "active" ? <Badge label="Off" /> : null}
              </View>
              <T color={colors.muted}>{p.mobile}</T>
              <T v="caption" color={colors.muted}>{p.sites.length ? p.sites.map((s: any) => s.site).join(" · ") : "Not on any site yet"}</T>
              <View style={{ flexDirection: "row" }}><Button small variant="light" icon="phone" title="Call" onPress={() => Linking.openURL(`tel:+91${p.mobile}`)} /></View>
            </Card>
          ))}
        </>
      )}
      <Sheet visible={sup} onClose={() => setSup(false)} title="Supply items">{sup ? <SuppliesSheet onClose={() => setSup(false)} /> : null}</Sheet>
      <Sheet visible={addSite} onClose={() => setAddSite(false)} title="Add site"><SiteForm office cid="" onClose={() => setAddSite(false)} onSaved={() => { setAddSite(false); q.load(); }} /></Sheet>
      <Sheet visible={!!form} onClose={() => setForm(null)} title={form?.id ? "Edit staff member" : "Add staff member"}>{form ? <StaffForm p={form.id ? form : undefined} onClose={() => setForm(null)} onDone={q.load} /> : null}</Sheet>
    </View>
  );
}
