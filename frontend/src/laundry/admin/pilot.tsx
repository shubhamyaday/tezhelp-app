import React, { useEffect, useState } from "react";
import { Linking, Platform, View } from "react-native";

import { api } from "@/src/api";
import { SERVICE, SPEED, StatusPill, istTime, qtyText, rupees, usePoll } from "@/src/laundry/kit";
import { PilotForm } from "@/src/laundry/pilot-form";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Chip, ErrorView, Input, Loading, T, toast } from "@/src/ui";

const wa = (mobile: string, text: string) => `https://wa.me/${mobile.replace(/\D/g, "")}?text=${encodeURIComponent(text)}`;
const openUrl = (u: string) => (Platform.OS === "web" ? (window.open(u, "_blank"), undefined) : Linking.openURL(u));
function downloadCsv(filename: string, text: string) {
  if (Platform.OS !== "web") return toast("Open the admin on a computer to download", "error");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  a.download = filename; a.click();
}
const istDay = (back = 0) => new Date(Date.now() - back * 86400000).toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
async function copy(text: string) {
  try { if (Platform.OS === "web" && navigator.clipboard) { await navigator.clipboard.writeText(text); toast("Copied"); } else toast("Copy is not available here", "error"); } catch { toast("Could not copy", "error"); }
}

function Setup({ pilot, order_url, whatsapp_url, reload }: { pilot: any; order_url: string; whatsapp_url: string; reload: () => void }) {
  const { colors } = useTheme();
  const [f, setF] = useState({ whatsapp: pilot.whatsapp || "", upi_id: pilot.upi_id || "", payee: pilot.payee || "", greeting: pilot.greeting || "" });
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try { await api("/laundry/admin/config", { method: "PUT", body: { pilot: f } }); toast("Saved"); reload(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <Card style={{ gap: space.md }} testID="pilot-setup">
      <T v="h3">Setup</T>
      <T color={colors.muted}>The WhatsApp number is where customers message you. The UPI ID is where the payment QR sends money. Without a UPI ID the tracking page shows no QR.</T>
      <Input label="WhatsApp number with country code (919876543210)" value={f.whatsapp} onChangeText={(v) => setF({ ...f, whatsapp: v })} keyboardType="phone-pad" testID="pilot-whatsapp" />
      <Input label="UPI ID for the payment QR" value={f.upi_id} onChangeText={(v) => setF({ ...f, upi_id: v })} autoCapitalize="none" testID="pilot-upi" />
      <Input label="Name shown on the UPI payment" value={f.payee} onChangeText={(v) => setF({ ...f, payee: v })} testID="pilot-payee" />
      <Input label="Ready-made WhatsApp message (use {order_link} for the order form link)" value={f.greeting} onChangeText={(v) => setF({ ...f, greeting: v })} multiline style={{ minHeight: 140 }} testID="pilot-greeting" />
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Button title="Save" onPress={save} loading={busy} testID="pilot-save" />
        <Button variant="outline" title="Copy order form link" onPress={() => copy(order_url)} testID="pilot-copy-order" />
        {whatsapp_url ? <Button variant="outline" title="Copy WhatsApp link" onPress={() => copy(whatsapp_url)} testID="pilot-copy-wa" /> : null}
      </View>
      <T v="caption" color={colors.muted}>Customers who tap Order on WhatsApp on the website open a chat with your number and this message already typed.</T>
    </Card>
  );
}

function Row({ o, reload, go }: { o: any; reload: () => void; go: (id: string) => void }) {
  const { colors } = useTheme();
  const [amt, setAmt] = useState("");
  const [ref, setRef] = useState("");
  const [busy, setBusy] = useState(false);
  const m = o.money;
  const first = o.name.split(" ")[0];
  const pay = async (kind: string, amount: number) => {
    setBusy(true);
    try { await api(`/laundry/admin/pilot/orders/${o.id}/payment`, { method: "POST", body: { kind, amount, ref } }); setAmt(""); setRef(""); toast(kind === "undo" ? "Undone" : "Recorded"); reload(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const chip = m.refund_due ? `Refund ${rupees(m.refund_due)} due` : m.due ? `Due ${rupees(m.due)}` : m.paid ? "Paid" : "No payment due";
  const tone = m.refund_due ? "#B7791F" : m.due ? "#C0392B" : "#2F855A";
  const askMsg = `Hi ${first}, thanks for choosing TezHelp. Your order ${o.no} is booked. Track it here: ${o.track_url}\n\nPlease pay ${rupees(m.due)} by scanning this QR (or open the tracking link and tap Pay): ${o.qr_url}`;
  const orderMsg = `Hi ${first}, you can book your TezHelp pickup here, no login needed: ${o.order_url}`;
  return (
    <Card style={{ gap: space.sm }} testID={`pilot-row-${o.no}`}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm, flexWrap: "wrap" }}>
        <T weight="extrabold">{o.no} · {o.name}</T>
        <View style={{ flexDirection: "row", gap: 6, alignItems: "center" }}><StatusPill status={o.status} /><T weight="bold" color={tone} testID={`pilot-pay-${o.no}`}>{chip}</T></View>
      </View>
      <T color={colors.muted}>{o.mobile} · {o.flat}, {o.address} {o.pincode}</T>
      <T color={colors.muted}>{(SERVICE as any)[o.service]} · {(SPEED as any)[o.speed]} · about {qtyText(o.service, o.est_grams)}{o.billed_grams ? ` · billed ${qtyText(o.service, o.billed_grams)}` : ""}{o.coupon ? ` · coupon ${o.coupon} (− ${rupees(o.discount)})` : ""}{o.referred_by ? ` · referred by ${o.referred_by}` : ""} · {o.slot}</T>
      {o.maps_url ? <T color={colors.brandPrimary} testID={`pilot-map-${o.no}`} onPress={() => openUrl(o.maps_url)}>Customer shared a location. Open in Maps</T> : null}
      <T color={colors.muted}>Pro: {o.pro_name || "not assigned yet"} · Received {rupees(m.paid)} of {rupees(m.target)}{o.channel === "whatsapp" ? " · taken on WhatsApp" : o.channel === "app" ? " · booked in the app" : " · from the order link"}</T>
      {o.payments.filter((p: any) => !p.undone).map((p: any) => <T key={p.id} v="caption" color={colors.muted}>{istTime(p.at)} · {p.kind === "refund" ? "Refunded" : "Received"} {rupees(p.amount)}{p.ref ? ` · ${p.ref}` : ""}</T>)}
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", alignItems: "flex-end" }}>
        <View style={{ width: 130 }}><Input label="Amount (₹)" value={amt} onChangeText={setAmt} keyboardType="numeric" testID={`pilot-amt-${o.no}`} /></View>
        <View style={{ width: 150 }}><Input label="UPI ref (optional)" value={ref} onChangeText={setRef} testID={`pilot-ref-${o.no}`} /></View>
        <Button title={m.due ? `Mark ${rupees(m.due)} paid` : "Record payment"} small loading={busy} testID={`pilot-paid-${o.no}`}
          onPress={() => pay("payment", Math.round(Number(amt || 0) * 100) || m.due)} />
        {m.refund_due ? <Button variant="outline" small title="Record refund" testID={`pilot-refund-${o.no}`} onPress={() => pay("refund", Math.round(Number(amt || 0) * 100) || m.refund_due)} /> : null}
        {o.payments.some((p: any) => !p.undone) ? <Button variant="ghost" small title="Undo last" testID={`pilot-undo-${o.no}`} onPress={() => pay("undo", 0)} /> : null}
      </View>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Button variant="outline" small title={o.pro_name ? "Open order" : "Assign a Pro"} onPress={() => go(o.id)} testID={`pilot-open-${o.no}`} />
        <Button variant="outline" small title="Send tracking + QR on WhatsApp" onPress={() => openUrl(wa(o.mobile, askMsg))} testID={`pilot-send-${o.no}`} />
        <Button variant="outline" small title="Copy tracking link" onPress={() => copy(o.track_url)} testID={`pilot-copy-${o.no}`} />
        <Button variant="ghost" small title="Send order form link" onPress={() => openUrl(wa(o.mobile, orderMsg))} />
      </View>
    </Card>
  );
}

function PartnersTab() {
  const { colors } = useTheme();
  const d = usePoll<any[]>("/laundry/admin/pilot/partners", [], 60);
  const [add, setAdd] = useState({ code: "", name: "", role: "", phone: "", upi_id: "" });
  const [busy, setBusy] = useState(false);
  if (!d.data) return <Loading />;
  const call = async (path: string, body: any) => { setBusy(true); try { await api(path, { method: "POST", body }); toast("Saved"); d.reload(); return true; } catch (e: any) { toast(e.message, "error"); return false; } finally { setBusy(false); } };
  return (
    <View style={{ gap: space.md }} testID="partners-tab">
      <T color={colors.muted}>Partner codes work in the code box on the order form, with the same 10% off as WELCOME. A code and WELCOME share one allowance of 3 discounted orders per customer. A partner cannot use their own code. The code itself cannot be changed once printed.</T>
      <Card style={{ gap: space.sm }}>
        <T weight="bold">Add a partner</T>
        <Input label="Code (for example TH31)" value={add.code} onChangeText={(v) => setAdd({ ...add, code: v.toUpperCase() })} autoCapitalize="characters" testID="partner-new-code" />
        <Input label="Name" value={add.name} onChangeText={(v) => setAdd({ ...add, name: v })} testID="partner-new-name" />
        <Input label="Role" value={add.role} onChangeText={(v) => setAdd({ ...add, role: v })} />
        <Input label="Phone (10 digits)" value={add.phone} onChangeText={(v) => setAdd({ ...add, phone: v })} keyboardType="phone-pad" />
        <Input label="UPI ID" value={add.upi_id} onChangeText={(v) => setAdd({ ...add, upi_id: v })} autoCapitalize="none" />
        <Button title="Add partner" loading={busy} testID="partner-add" onPress={async () => { if (await call("/laundry/admin/pilot/partners", { ...add, active: true })) setAdd({ code: "", name: "", role: "", phone: "", upi_id: "" }); }} />
      </Card>
      {d.data.map((p) => <PartnerRow key={p.code} p={p} save={(body) => call(`/laundry/admin/pilot/partners/${p.code}`, body)} />)}
    </View>
  );
}

function PartnerRow({ p, save }: { p: any; save: (b: any) => Promise<boolean> }) {
  const { colors } = useTheme();
  const [f, setF] = useState({ name: p.name, role: p.role, phone: p.phone, upi_id: p.upi_id, active: p.active });
  const dirty = f.name !== p.name || f.role !== p.role || f.phone !== p.phone || f.upi_id !== p.upi_id || f.active !== p.active;
  return (
    <Card style={{ gap: space.sm, opacity: f.active ? 1 : 0.6 }} testID={`partner-${p.code}`}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
        <T weight="extrabold" style={{ fontSize: 18 }}>{p.code}</T>
        <T color={colors.muted}>{p.customers} customers · {p.orders} orders with the code</T>
      </View>
      <Input label="Name" value={f.name} onChangeText={(v) => setF({ ...f, name: v })} testID={`partner-name-${p.code}`} />
      <Input label="Role" value={f.role} onChangeText={(v) => setF({ ...f, role: v })} />
      <Input label="Phone" value={f.phone} onChangeText={(v) => setF({ ...f, phone: v })} keyboardType="phone-pad" />
      <Input label="UPI ID" value={f.upi_id} onChangeText={(v) => setF({ ...f, upi_id: v })} autoCapitalize="none" />
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Chip label={f.active ? "Active" : "Paused"} selected={f.active} onPress={() => setF({ ...f, active: !f.active })} testID={`partner-active-${p.code}`} />
        {dirty ? <Button title="Save" onPress={async () => { await save(f); }} testID={`partner-save-${p.code}`} /> : null}
      </View>
    </Card>
  );
}

function PayoutsTab() {
  const { colors } = useTheme();
  const [start, setStart] = useState(istDay(7));
  const [end, setEnd] = useState(istDay(0));
  const [tick, setTick] = useState(0);
  const d = usePoll<any>(`/laundry/admin/pilot/partners-report?start=${start}&end=${end}`, [start, end, tick], 60);
  const hist = usePoll<any[]>("/laundry/admin/pilot/partners-payouts", [tick], 60);
  const [busy, setBusy] = useState("");
  const pay = async (code: string) => {
    setBusy(code);
    try { await api(`/laundry/admin/pilot/partners/${code}/payout`, { method: "POST", body: { start, end } }); toast("Marked as paid"); setTick(tick + 1); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const csv = async () => { try { const r = await api(`/laundry/admin/pilot/partners-report-csv?start=${start}&end=${end}`); downloadCsv(r.filename, r.csv); } catch (e: any) { toast(e.message, "error"); } };
  return (
    <View style={{ gap: space.md }} testID="payouts-tab">
      <Card style={{ gap: space.sm }}>
        <T color={colors.muted}>Partners earn {rupees(d.data?.rate.first ?? 5000)} for each completed first order and {rupees(d.data?.rate.repeat ?? 1000)} for each completed repeat order by a customer they referred, within {d.data?.rate.repeat_days ?? 90} days of that customer's first order. Only delivered orders with the payment received count, dated by delivery.</T>
        <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", alignItems: "flex-end" }}>
          <View style={{ width: 150 }}><Input label="From (YYYY-MM-DD)" value={start} onChangeText={setStart} testID="payout-start" /></View>
          <View style={{ width: 150 }}><Input label="To (YYYY-MM-DD)" value={end} onChangeText={setEnd} testID="payout-end" /></View>
          <Button variant="outline" title="Download CSV" onPress={csv} testID="payout-csv" />
        </View>
      </Card>
      {d.error && !d.data ? <T color="#C0392B">{d.error}</T> : null}
      {d.data && !d.data.partners.length ? <T>No partner activity in these dates.</T> : null}
      {(d.data?.partners || []).map((r: any) => (
        <Card key={r.code} style={{ gap: 4 }} testID={`payout-${r.code}`}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", flexWrap: "wrap", gap: space.sm }}>
            <T weight="extrabold">{r.code} · {r.name || "no name yet"}</T>
            <T weight="extrabold">{rupees(r.payout)}</T>
          </View>
          <T color={colors.muted}>UPI {r.upi_id || "missing"}{r.phone ? ` · ${r.phone}` : ""}</T>
          <T color={colors.muted}>{r.new_customers} new customers · {r.completed_first} completed first orders · {r.repeat} repeat orders · paid so far {rupees(r.already_paid)}</T>
          {r.orders.map((o: any) => <T key={o.id} v="caption" color={colors.muted}>{o.no} · {o.customer} · {o.kind} · {rupees(o.amount)} · {o.completed}{o.paid ? " · paid" : ""}</T>)}
          <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
            <Button title={r.payable_now ? `Mark ${rupees(r.payable_now)} as paid` : "Nothing left to pay"} disabled={!r.payable_now} loading={busy === r.code} onPress={() => pay(r.code)} testID={`payout-pay-${r.code}`} />
            {!r.upi_id && r.payable_now ? <T color="#B7791F">Add this partner's UPI ID first</T> : null}
          </View>
        </Card>
      ))}
      <T v="h3">Payments made</T>
      {(hist.data || []).length ? hist.data!.map((p) => <T key={p.id} color={colors.muted}>{istTime(p.paid_at)} · {p.code} · {rupees(p.amount)} · {p.first} first, {p.repeat} repeat · {p.start} to {p.end}{p.ref ? ` · ${p.ref}` : ""}</T>) : <T color={colors.muted}>None yet.</T>}
    </View>
  );
}

/** Pilot: orders taken over WhatsApp or from a public link, paid by a UPI QR that is marked paid here, and assigned to a Pro by hand. */
export function PilotSection({ tick, go }: { tick: number; go: (s: string, id?: string) => void }) {
  const [tab, setTab] = useState("orders");
  const [code, setCode] = useState("");
  const d = usePoll<any>(`/laundry/admin/pilot/orders${code.trim() ? `?code=${encodeURIComponent(code.trim())}` : ""}`, [tick, code], 20);
  const [adding, setAdding] = useState(false);
  const csv = async () => { try { const r = await api(`/laundry/admin/pilot/orders-csv${code.trim() ? `?code=${encodeURIComponent(code.trim())}` : ""}`); downloadCsv(r.filename, r.csv); } catch (e: any) { toast(e.message, "error"); } };
  const tabs = (
    <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
      {[["orders", "Orders"], ["partners", "Partners"], ["payouts", "Partner payouts"]].map(([k, l]) => <Chip key={k} label={l} selected={tab === k} onPress={() => setTab(k)} testID={`pilot-tab-${k}`} />)}
    </View>
  );
  if (tab === "partners") return <View style={{ gap: space.lg }} testID="pilot-section">{tabs}<PartnersTab /></View>;
  if (tab === "payouts") return <View style={{ gap: space.lg }} testID="pilot-section">{tabs}<PayoutsTab /></View>;
  if (d.error && !d.data) return <ErrorView message={d.error} onRetry={d.reload} />;
  if (!d.data) return <Loading />;
  return (
    <View style={{ gap: space.lg }} testID="pilot-section">
      {tabs}
      <Setup pilot={d.data.pilot} order_url={d.data.order_url} whatsapp_url={d.data.whatsapp_url} reload={d.reload} />
      <Card style={{ gap: space.md }}>
        <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.sm }}>
          <T v="h3">New order from WhatsApp</T>
          <Button variant={adding ? "outline" : "primary"} title={adding ? "Close" : "Add order"} onPress={() => setAdding(!adding)} testID="pilot-add" />
        </View>
        {adding ? <PilotForm admin onDone={() => { setAdding(false); d.reload(); }} /> : <T color={colors_muted}>Type in what the customer sent. If a partner referred them, put the partner's code in the code box. You can book in an area that has no Pro yet; the order waits for one.</T>}
      </Card>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", alignItems: "flex-end" }}>
        <View style={{ width: 200 }}><Input label="Filter by partner code" value={code} onChangeText={(v) => setCode(v.toUpperCase())} autoCapitalize="characters" testID="pilot-filter-code" /></View>
        <Button variant="outline" title="Download orders CSV" onPress={csv} testID="pilot-orders-csv" />
      </View>
      <T v="h3">Pilot orders ({d.data.orders.length})</T>
      {d.data.orders.length ? d.data.orders.map((o: any) => <Row key={o.id} o={o} reload={d.reload} go={(id) => go("orders", id)} />) : <T>No pilot orders yet.</T>}
    </View>
  );
}
const colors_muted = "#6B7280";
