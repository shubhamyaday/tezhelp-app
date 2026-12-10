import React, { useState } from "react";
import { Linking, ScrollView, View } from "react-native";

import { api, money } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Input, Loading, Sheet, T, toast } from "@/src/ui";
import { downloadAuthed } from "./download";
import { useLoad } from "./useLoad";

type P = { tick: number; go: (s: string) => void };

const STATUS = ["prospect", "trial", "active", "paused", "ended"];
const PLANS = ["Free", "Basic", "Standard", "Pro", "Custom"];
const ROLES = ["cleaner", "technician", "supervisor"];
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const tone = (s: string) => ({ active: "success", trial: "info", prospect: "muted", paused: "warning", ended: "muted" } as Record<string, string>)[s] || "muted";
const pretty = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function Pick({ label, options, value, onChange }: { label: string; options: string[]; value: string; onChange: (v: string) => void }) {
  return (
    <View style={{ gap: 6 }}>
      <T v="label">{label}</T>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{options.map((o) => <Chip key={o} label={pretty(o)} selected={value === o} onPress={() => onChange(o)} />)}</View>
    </View>
  );
}

// ---------------------------------------------------------------- client form
function ClientForm({ initial, onClose, onSaved }: { initial?: any; onClose: () => void; onSaved: (c: any) => void }) {
  const [f, setF] = useState({
    name: initial?.name || "", contact_name: initial?.contact_name || "", mobile: initial?.mobile || "", email: initial?.email || "", gst_no: initial?.gst_no || "",
    billing_address: initial?.billing_address || "", status: initial?.status || "prospect", plan: initial?.plan || "Standard", monthly_fee: String(initial?.monthly_fee || ""),
    start_date: initial?.start_date || "", notes: initial?.notes || "",
  });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const set = (k: string) => (v: string) => setF((p) => ({ ...p, [k]: v }));
  const save = async () => {
    setErr(""); setBusy(true);
    try {
      const body = { ...f, monthly_fee: Number(f.monthly_fee || 0) };
      const r = initial ? await api(`/admin/b2b/clients/${initial.id}`, { method: "PUT", body }) : await api("/admin/b2b/clients", { body });
      toast(initial ? "Client updated" : "Client added");
      onSaved(r);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      <Input label="Company name *" value={f.name} onChangeText={set("name")} testID="client-name" />
      <Input label="Contact person" value={f.contact_name} onChangeText={set("contact_name")} />
      <Input label="Contact mobile" value={f.mobile} onChangeText={set("mobile")} keyboardType="phone-pad" />
      <Input label="Email" value={f.email} onChangeText={set("email")} autoCapitalize="none" keyboardType="email-address" />
      <Input label="GST number" value={f.gst_no} onChangeText={set("gst_no")} autoCapitalize="characters" maxLength={15} />
      <Input label="Billing address" value={f.billing_address} onChangeText={set("billing_address")} multiline />
      <Pick label="Status" options={STATUS} value={f.status} onChange={set("status")} />
      <Pick label="Plan" options={PLANS} value={f.plan} onChange={set("plan")} />
      <Input label="Monthly fee (before GST)" value={f.monthly_fee} onChangeText={set("monthly_fee")} keyboardType="numeric" />
      <Input label="Start date (YYYY-MM-DD)" value={f.start_date} onChangeText={set("start_date")} placeholder="2026-12-31" />
      <Input label="Internal notes" value={f.notes} onChangeText={set("notes")} multiline />
      {err ? <T color="#C0392B" testID="client-error">{err}</T> : null}
      <Button title={initial ? "Save changes" : "Add client"} loading={busy} onPress={save} testID="client-save" />
      <Button title="Cancel" variant="ghost" onPress={onClose} />
    </ScrollView>
  );
}

// ---------------------------------------------------------------- site form
export function SiteForm({ cid, initial, onClose, onSaved, office }: { cid: string; initial?: any; onClose: () => void; onSaved: () => void; office?: boolean }) {
  const [f, setF] = useState({
    name: initial?.name || "", address: initial?.address || "", city: initial?.city || "Gurgaon", map_link: initial?.map_link || "", access_instructions: initial?.access_instructions || "",
    area_sqft: String(initial?.area_sqft || ""), ac_count: String(initial?.ac_count || ""), washrooms: String(initial?.washrooms || ""),
    on_name: initial?.on_site?.name || "", on_mobile: initial?.on_site?.mobile || "", start: initial?.shift?.start || "09:00", end: initial?.shift?.end || "13:00",
  });
  const [days, setDays] = useState<number[]>(initial?.shift?.days || [0, 1, 2, 3, 4, 5]);
  const [status, setStatus] = useState(initial?.status || "active");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const set = (k: string) => (v: string) => setF((p) => ({ ...p, [k]: v }));
  const save = async () => {
    setErr(""); setBusy(true);
    try {
      const body = {
        name: f.name, address: f.address, city: f.city, map_link: f.map_link, access_instructions: f.access_instructions, status,
        area_sqft: Number(f.area_sqft || 0), ac_count: Number(f.ac_count || 0), washrooms: Number(f.washrooms || 0),
        on_site: { name: f.on_name, mobile: f.on_mobile }, shift: { days, start: f.start, end: f.end },
      };
      const base = office ? "/office" : "/admin/b2b";
      if (initial) await api(`${base}/sites/${initial.id}`, { method: "PUT", body }); else await api(office ? "/office/sites" : `/admin/b2b/clients/${cid}/sites`, { body });
      toast(initial ? "Site updated" : "Site added");
      onSaved();
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      <Input label="Site name * (e.g. 3rd floor)" value={f.name} onChangeText={set("name")} testID="site-name" />
      <Input label="Address *" value={f.address} onChangeText={set("address")} multiline testID="site-address" />
      <Input label="City" value={f.city} onChangeText={set("city")} />
      <Input label="Google Maps link (so staff reach the right door)" value={f.map_link} onChangeText={set("map_link")} autoCapitalize="none" placeholder="https://maps.app.goo.gl/..." testID="site-map" />
      <Button small variant="light" icon="map" title="Open Google Maps" onPress={() => Linking.openURL("https://www.google.com/maps")} />
      <Input label="Access instructions (gate, reception, parking)" value={f.access_instructions} onChangeText={set("access_instructions")} multiline />
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <View style={{ flex: 1 }}><Input label="Area sq ft" value={f.area_sqft} onChangeText={set("area_sqft")} keyboardType="numeric" /></View>
        <View style={{ flex: 1 }}><Input label="ACs" value={f.ac_count} onChangeText={set("ac_count")} keyboardType="numeric" /></View>
        <View style={{ flex: 1 }}><Input label="Washrooms" value={f.washrooms} onChangeText={set("washrooms")} keyboardType="numeric" /></View>
      </View>
      <Input label="On-site contact name" value={f.on_name} onChangeText={set("on_name")} />
      <Input label="On-site contact mobile" value={f.on_mobile} onChangeText={set("on_mobile")} keyboardType="phone-pad" />
      <View style={{ gap: 6 }}>
        <T v="label">Working days</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{DAYS.map((d, i) => <Chip key={d} label={d} selected={days.includes(i)} onPress={() => setDays((x) => (x.includes(i) ? x.filter((y) => y !== i) : [...x, i].sort()))} />)}</View>
      </View>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <View style={{ flex: 1 }}><Input label="Shift start (24h)" value={f.start} onChangeText={set("start")} placeholder="09:00" /></View>
        <View style={{ flex: 1 }}><Input label="Shift end (24h)" value={f.end} onChangeText={set("end")} placeholder="13:00" /></View>
      </View>
      <Pick label="Site status" options={["active", "inactive"]} value={status} onChange={setStatus} />
      {err ? <T color="#C0392B" testID="site-error">{err}</T> : null}
      <Button title={initial ? "Save site" : "Add site"} loading={busy} onPress={save} testID="site-save" />
      <Button title="Cancel" variant="ghost" onPress={onClose} />
    </ScrollView>
  );
}


// ---------------------------------------------------------------- the office's own login
function ClientLoginCard({ c }: { c: any }) {
  const { colors } = useTheme();
  const q = useLoad<any>(`/admin/b2b/clients/${c.id}/login`, [c.id]);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [mobile, setMobile] = useState("");
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);
  const start = () => { setName(q.data?.name || c.contact_name || ""); setMobile(q.data?.mobile || c.mobile || ""); setPin(""); setOpen(true); };
  const save = async () => {
    setBusy(true);
    try { await api(`/admin/b2b/clients/${c.id}/login`, { method: "PUT", body: { name, mobile, pin } }); toast(q.data?.exists ? "Login updated" : "Login created"); setOpen(false); q.load(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <Card style={{ gap: space.xs }}>
      <T v="h3">Client login</T>
      {q.data?.exists
        ? <T color={colors.muted}>{q.data.name} signs in with {q.data.mobile} and their PIN to see this office's dashboard.</T>
        : <T color={colors.muted}>No login yet. Set a mobile number and PIN so this office can sign in, manage its staff and see its dashboard.</T>}
      <View style={{ flexDirection: "row" }}><Button small variant="light" icon="key" title={q.data?.exists ? "Change PIN or number" : "Create login"} onPress={start} testID="client-login-open" /></View>
      <Sheet visible={open} onClose={() => setOpen(false)} title={q.data?.exists ? "Change client login" : "Create client login"}>
        <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
          <Input label="Person's name *" value={name} onChangeText={setName} testID="client-login-name" />
          <Input label="Mobile number *" value={mobile} onChangeText={setMobile} keyboardType="phone-pad" testID="client-login-mobile" />
          <Input label="PIN, 4 digits *" value={pin} onChangeText={(v) => setPin(v.replace(/\D/g, "").slice(0, 4))} keyboardType="number-pad" secureTextEntry testID="client-login-pin" />
          <T v="caption" color={colors.muted}>Tell them the PIN yourself. Saving signs them out of any old session.</T>
          <Button title="Save login" loading={busy} disabled={name.trim().length < 2 || mobile.trim().length < 10 || pin.length !== 4} onPress={save} testID="client-login-save" />
        </ScrollView>
      </Sheet>
    </Card>
  );
}

// ---------------------------------------------------------------- staff picker
function StaffSheet({ site, onClose, onChanged }: { site: any; onClose: () => void; onChanged: () => void }) {
  const { colors } = useTheme();
  const pool = useLoad<any[]>("/admin/b2b/staff", []);
  const [role, setRole] = useState("cleaner");
  const taken = new Set((site.staff || []).map((s: any) => s.partner_id));
  const add = async (pid: string) => {
    try { await api(`/admin/b2b/sites/${site.id}/staff`, { body: { partner_id: pid, role } }); toast("Staff added and told"); onChanged(); onClose(); }
    catch (e: any) { toast(e.message, "error"); }
  };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }}>
      <Pick label="Role at this site" options={ROLES} value={role} onChange={setRole} />
      {pool.error ? <ErrorView message={pool.error} onRetry={pool.load} /> : !pool.data ? <Loading /> : !pool.data.length ? <Empty icon="users" title="No staff yet" text="Add staff under Staff first, then assign them here." /> : pool.data.map((p) => (
        <Card key={p.id} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <View style={{ flex: 1 }}><T weight="bold">{p.name}</T><T v="caption" color={colors.muted}>{p.mobile}{p.categories?.length ? ` · ${p.categories.join(", ")}` : ""}</T></View>
          {taken.has(p.id) ? <Badge label="On site" /> : <Button small title="Add" onPress={() => add(p.id)} testID={`staff-add-${p.id}`} />}
        </Card>
      ))}
    </ScrollView>
  );
}


// ---------------------------------------------------------------- checklist template editor
export function ChecklistSheet({ site, onClose, onSaved, office }: { site: any; onClose: () => void; onSaved: () => void; office?: boolean }) {
  const { colors } = useTheme();
  const [items, setItems] = useState<any[]>((site.checklist || []).map((i: any) => ({ ...i })));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const patch = (i: number, k: string, v: any) => setItems((x) => x.map((it, j) => (j === i ? { ...it, [k]: v } : it)));
  const useDefault = async () => {
    try { const r = await api<{ items: any[] }>(office ? `/office/sites/${site.id}/checklist` : "/admin/b2b/checklist-template"); setItems(r.items.map((i) => ({ ...i, id: "" }))); } catch (e: any) { toast(e.message, "error"); }
  };
  const save = async () => {
    setErr(""); setBusy(true);
    try { await api(`${office ? "/office" : "/admin/b2b"}/sites/${site.id}/checklist`, { method: "PUT", body: { items: items.filter((i) => i.title.trim()) } }); toast("Checklist saved. It applies from the next new day."); onSaved(); }
    catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      <T color={colors.muted}>What staff must do at {site.name} on each working day. Tasks with photo proof cannot be ticked without a photo. Changes apply to days that have not started yet.</T>
      {!items.length ? <Button variant="light" title="Start from the standard office template" onPress={useDefault} testID="checklist-default" /> : null}
      {items.map((it, i) => (
        <Card key={i} style={{ gap: space.sm }}>
          <Input label={`Task ${i + 1}`} value={it.title} onChangeText={(v) => patch(i, "title", v)} testID={`checklist-title-${i}`} />
          <Input label="Area (e.g. Washrooms)" value={it.area || ""} onChangeText={(v) => patch(i, "area", v)} />
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.xs }}>
            <Chip label="Every working day" selected={!(it.days || []).length} onPress={() => patch(i, "days", [])} />
            {DAYS.map((d, n) => <Chip key={d} label={d} selected={(it.days || []).includes(n)} onPress={() => patch(i, "days", (it.days || []).includes(n) ? it.days.filter((x: number) => x !== n) : [...(it.days || []), n].sort())} />)}
          </View>
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Chip label={it.photo_required ? "Photo proof required" : "No photo needed"} selected={!!it.photo_required} onPress={() => patch(i, "photo_required", !it.photo_required)} />
            <Button small variant="danger" title="Remove" onPress={() => setItems((x) => x.filter((_, j) => j !== i))} />
          </View>
        </Card>
      ))}
      <Button small variant="light" icon="plus" title="Add a task" onPress={() => setItems((x) => [...x, { id: "", title: "", area: "", days: [], photo_required: false }])} testID="checklist-add" />
      {err ? <T color="#C0392B">{err}</T> : null}
      <Button title="Save checklist" loading={busy} onPress={save} testID="checklist-save" />
    </ScrollView>
  );
}


// ---------------------------------------------------------------- check-in QR
function QrSheet({ site, onClose }: { site: any; onClose: () => void }) {
  const { colors } = useTheme();
  const q = useLoad<any>(`/admin/b2b/sites/${site.id}/qr`, [site.id]);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  const rows: string[] = q.data.rows;
  const n = rows.length;
  const cell = Math.floor(240 / (n + 2));
  const rotate = async () => {
    setBusy(true);
    try { const r = await api(`/admin/b2b/sites/${site.id}/qr/rotate`, { body: {} }); q.setData(r); setConfirm(false); toast("New QR code made. Print it and replace the old one."); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md, alignItems: "stretch" }}>
      <T color={colors.muted}>Stick this at the entrance of {site.name}. Staff scan it with their phone camera, sign in, and tap Check in. Only people rostered here today can use it.</T>
      <View style={{ alignSelf: "center", padding: cell, backgroundColor: "#fff", borderRadius: 12, borderWidth: 1, borderColor: colors.border }} accessibilityLabel="Check-in QR code" testID="qr-preview">
        {rows.map((r, y) => (
          <View key={y} style={{ flexDirection: "row" }}>
            {r.split("").map((c, x) => <View key={x} style={{ width: cell, height: cell, backgroundColor: c === "1" ? "#0B3D2C" : "#fff" }} />)}
          </View>
        ))}
      </View>
      <T v="caption" color={colors.muted} style={{ textAlign: "center" }}>{q.data.url}</T>
      <Button icon="download" title="Download printable A4 page" onPress={() => downloadAuthed(`/admin/b2b/sites/${site.id}/qr.pdf`, `checkin-qr-${site.name.replace(/\s+/g, "-")}.pdf`)} testID="qr-download" />
      {!confirm ? <Button variant="outline" title="Replace this QR code" onPress={() => setConfirm(true)} /> : (
        <Card style={{ gap: space.sm }}>
          <T>The old printed code will stop working straight away. Do this only if the code was lost or shared.</T>
          <Button variant="danger" title="Yes, replace it" loading={busy} onPress={rotate} testID="qr-rotate" />
        </Card>
      )}
    </ScrollView>
  );
}

// ---------------------------------------------------------------- client detail
function SiteCard({ s, reload, cid }: { s: any; reload: () => void; cid: string }) {
  const { colors } = useTheme();
  const [edit, setEdit] = useState(false);
  const [staff, setStaff] = useState(false);
  const [list, setList] = useState(false);
  const [qr, setQr] = useState(false);
  const remove = async (pid: string) => {
    try { await api(`/admin/b2b/sites/${s.id}/staff/${pid}`, { method: "DELETE" }); reload(); } catch (e: any) { toast(e.message, "error"); }
  };
  const sh = s.shift || {};
  return (
    <Card style={{ gap: space.sm }} testID={`site-${s.id}`}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}>
        <T v="h3" style={{ flex: 1 }}>{s.name}</T>
        {s.status !== "active" ? <Badge label="inactive" /> : null}
      </View>
      <T color={colors.muted}>{s.address}{s.city ? `, ${s.city}` : ""}</T>
      <T v="caption" color={colors.muted}>{(sh.days || []).map((d: number) => DAYS[d]).join(", ")} · {sh.start}-{sh.end} · {s.ac_count} ACs · {s.washrooms} washrooms{s.area_sqft ? ` · ${s.area_sqft} sq ft` : ""}</T>
      {s.on_site?.name ? <T v="caption" color={colors.muted}>On site: {s.on_site.name} {s.on_site.mobile}</T> : null}
      {s.map_url ? <T v="caption" color={s.lat != null ? colors.success : colors.warning}>{s.lat != null ? "Exact map pin saved" : "No exact pin yet. Paste a Google Maps link."}</T> : null}
      <T v="label" style={{ marginTop: space.xs }}>Staff on this site</T>
      {s.staff.length ? s.staff.map((x: any) => (
        <View key={x.partner_id} style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
          <T style={{ flex: 1 }}>{x.name} <T v="caption" color={colors.muted}>{x.role} · {x.mobile}</T></T>
          <Button small variant="danger" title="Remove" onPress={() => remove(x.partner_id)} />
        </View>
      )) : <T v="small" color={colors.warning}>Nobody assigned yet.</T>}
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Button small title="Add staff" icon="user-plus" onPress={() => setStaff(true)} testID={`site-addstaff-${s.id}`} />
        <Button small variant="light" icon="clipboard-check" title={`Checklist (${(s.checklist || []).length})`} onPress={() => setList(true)} testID={`site-checklist-${s.id}`} />
        <Button small variant="light" icon="qr-code" title="Check-in QR" onPress={() => setQr(true)} testID={`site-qr-${s.id}`} />
        <Button small variant="light" title="Edit site" onPress={() => setEdit(true)} />
      </View>
      <Sheet visible={edit} onClose={() => setEdit(false)} title="Edit site"><SiteForm cid={cid} initial={s} onClose={() => setEdit(false)} onSaved={() => { setEdit(false); reload(); }} /></Sheet>
      <Sheet visible={qr} onClose={() => setQr(false)} title={`Check-in QR for ${s.name}`}>{qr ? <QrSheet site={s} onClose={() => setQr(false)} /> : null}</Sheet>
      <Sheet visible={list} onClose={() => setList(false)} title={`Checklist for ${s.name}`}><ChecklistSheet site={s} onClose={() => setList(false)} onSaved={() => { setList(false); reload(); }} /></Sheet>
      <Sheet visible={staff} onClose={() => setStaff(false)} title={`Add staff to ${s.name}`}><StaffSheet site={s} onClose={() => setStaff(false)} onChanged={reload} /></Sheet>
    </Card>
  );
}

function ClientDetail({ id, onBack, onChanged }: { id: string; onBack: () => void; onChanged: () => void }) {
  const { colors } = useTheme();
  const q = useLoad<any>(`/admin/b2b/clients/${id}`, [id]);
  const [edit, setEdit] = useState(false);
  const [addSite, setAddSite] = useState(false);
  const reload = () => { q.load(); onChanged(); };
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  const c = q.data;
  return (
    <View style={{ gap: space.md }}>
      <Button small variant="ghost" icon="arrow-left" title="All clients" onPress={onBack} testID="client-back" />
      <Card style={{ gap: space.xs }}>
        <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}><T v="h2" style={{ flex: 1 }}>{c.name}</T><Badge label={c.status} /></View>
        <T color={colors.muted}>{c.plan} plan{c.monthly_fee ? ` · ${money(c.monthly_fee)} a month + GST` : ""}{c.start_date ? ` · from ${c.start_date}` : ""}</T>
        {c.contact_name || c.mobile ? <T>{c.contact_name} {c.mobile}</T> : null}
        {c.email ? <T v="small" color={colors.muted}>{c.email}</T> : null}
        {c.gst_no ? <T v="small" color={colors.muted}>GST {c.gst_no}</T> : null}
        {c.billing_address ? <T v="small" color={colors.muted}>{c.billing_address}</T> : null}
        {c.notes ? <T v="small" color={colors.muted}>{c.notes}</T> : null}
        <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", marginTop: space.sm }}>
          <Button small variant="light" title="Edit client" onPress={() => setEdit(true)} testID="client-edit" />
          {c.mobile ? <Button small variant="light" icon="phone" title="Call" onPress={() => Linking.openURL(`tel:+91${c.mobile}`)} /> : null}
          {c.mobile ? <Button small variant="light" icon="message-circle" title="WhatsApp" onPress={() => Linking.openURL(`https://wa.me/91${c.mobile}`)} /> : null}
        </View>
        {c.status === "prospect" ? <T v="caption" color={colors.warning}>Staff only see this client's sites once the status is Trial or Active.</T> : null}
      </Card>
      <ClientLoginCard c={c} />
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
        <T v="h3">Sites ({c.sites.length})</T>
        <Button small icon="plus" title="Add site" onPress={() => setAddSite(true)} testID="site-add" />
      </View>
      {c.sites.length ? c.sites.map((s: any) => <SiteCard key={s.id} s={s} reload={reload} cid={id} />) : <Empty icon="building" title="No sites yet" text="Add the office floor or branch where work happens." />}
      <T v="label">History</T>
      {(c.history || []).slice().reverse().slice(0, 8).map((h: any, i: number) => <T key={i} v="caption" color={colors.muted}>{new Date(h.at).toLocaleString("en-IN")} · {h.by || "System"} · {h.event}</T>)}
      <Sheet visible={edit} onClose={() => setEdit(false)} title="Edit client"><ClientForm initial={c} onClose={() => setEdit(false)} onSaved={() => { setEdit(false); reload(); }} /></Sheet>
      <Sheet visible={addSite} onClose={() => setAddSite(false)} title="Add site"><SiteForm cid={id} onClose={() => setAddSite(false)} onSaved={() => { setAddSite(false); reload(); }} /></Sheet>
    </View>
  );
}

// ---------------------------------------------------------------- section
export function ClientsSection({ tick, openId }: P & { openId?: string }) {
  const { colors } = useTheme();
  const [sel, setSel] = useState<string | null>(openId || null);
  const [filter, setFilter] = useState("all");
  const [add, setAdd] = useState(false);
  const q = useLoad<any[]>("/admin/b2b/clients", [tick]);
  if (sel) return <ClientDetail id={sel} onBack={() => setSel(null)} onChanged={q.load} />;
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  const rows = q.data.filter((c) => filter === "all" || c.status === filter);
  const live = q.data.filter((c) => c.status === "active" || c.status === "trial");
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
        <Card tone="sage" style={{ flex: 1, minWidth: 120 }}><T v="caption" color={colors.muted}>Live clients</T><T v="h1">{live.length}</T></Card>
        <Card style={{ flex: 1, minWidth: 120 }}><T v="caption" color={colors.muted}>Monthly billing (before GST)</T><T v="h1">{money(live.reduce((a, c) => a + (c.monthly_fee || 0), 0))}</T></Card>
        <Card style={{ flex: 1, minWidth: 120 }}><T v="caption" color={colors.muted}>Active sites</T><T v="h1">{q.data.reduce((a, c) => a + c.site_count, 0)}</T></Card>
      </View>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", alignItems: "center" }}>
        {["all", ...STATUS].map((s) => <Chip key={s} label={pretty(s)} selected={filter === s} onPress={() => setFilter(s)} />)}
        <View style={{ flex: 1 }} />
        <Button small icon="plus" title="Add client" onPress={() => setAdd(true)} testID="client-add" />
      </View>
      {!rows.length ? <Empty icon="building" title="No clients here yet" text="Convert a website enquiry from Office enquiries, or add a client." /> : rows.map((c) => (
        <Card key={c.id} onPress={() => setSel(c.id)} style={{ gap: 2 }} testID={`client-${c.id}`}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}><T v="h3" style={{ flex: 1 }}>{c.name}</T><Badge label={c.status} /></View>
          <T v="small" color={colors.muted}>{c.plan}{c.monthly_fee ? ` · ${money(c.monthly_fee)} + GST` : ""} · {c.site_count} {c.site_count === 1 ? "site" : "sites"} · {c.staff_count} staff</T>
          {c.contact_name ? <T v="caption" color={colors.muted}>{c.contact_name} {c.mobile}</T> : null}
        </Card>
      ))}
      <Sheet visible={add} onClose={() => setAdd(false)} title="Add client"><ClientForm onClose={() => setAdd(false)} onSaved={(c) => { setAdd(false); q.load(); setSel(c.id); }} /></Sheet>
    </View>
  );
}
