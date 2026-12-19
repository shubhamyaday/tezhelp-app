import React, { useEffect, useState } from "react";
import { Linking, Platform, View } from "react-native";

import { api } from "@/src/api";
import { SERVICE, SPEED, StatusPill, istTime, kgText, rupees, usePoll } from "@/src/laundry/kit";
import { PilotForm } from "@/src/laundry/pilot-form";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Chip, ErrorView, Input, Loading, T, toast } from "@/src/ui";

const wa = (mobile: string, text: string) => `https://wa.me/${mobile.replace(/\D/g, "")}?text=${encodeURIComponent(text)}`;
const openUrl = (u: string) => (Platform.OS === "web" ? (window.open(u, "_blank"), undefined) : Linking.openURL(u));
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
      <T color={colors.muted}>{(SERVICE as any)[o.service]} · {(SPEED as any)[o.speed]} · about {kgText(o.est_grams)}{o.billed_grams ? ` · billed ${kgText(o.billed_grams)}` : ""}{o.coupon ? ` · coupon ${o.coupon} (− ${rupees(o.discount)})` : ""} · {o.slot}</T>
      {o.maps_url ? <T color={colors.brandPrimary} testID={`pilot-map-${o.no}`} onPress={() => openUrl(o.maps_url)}>Customer shared a location. Open in Maps</T> : null}
      <T color={colors.muted}>Pro: {o.pro_name || "not assigned yet"} · Received {rupees(m.paid)} of {rupees(m.target)}{o.channel === "whatsapp" ? " · taken on WhatsApp" : " · from the order link"}</T>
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

/** Pilot: orders taken over WhatsApp or from a public link, paid by a UPI QR that is marked paid here, and assigned to a Pro by hand. */
export function PilotSection({ tick, go }: { tick: number; go: (s: string, id?: string) => void }) {
  const d = usePoll<any>("/laundry/admin/pilot/orders", [tick], 20);
  const [adding, setAdding] = useState(false);
  if (d.error && !d.data) return <ErrorView message={d.error} onRetry={d.reload} />;
  if (!d.data) return <Loading />;
  return (
    <View style={{ gap: space.lg }} testID="pilot-section">
      <Setup pilot={d.data.pilot} order_url={d.data.order_url} whatsapp_url={d.data.whatsapp_url} reload={d.reload} />
      <Card style={{ gap: space.md }}>
        <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.sm }}>
          <T v="h3">New order from WhatsApp</T>
          <Button small variant={adding ? "outline" : "primary"} title={adding ? "Close" : "Add order"} onPress={() => setAdding(!adding)} testID="pilot-add" />
        </View>
        {adding ? <PilotForm admin onDone={() => { setAdding(false); d.reload(); }} /> : <T color={colors_muted}>Type in what the customer sent. You can book in an area that has no Pro yet; the order waits for one.</T>}
      </Card>
      <T v="h3">Pilot orders ({d.data.orders.length})</T>
      {d.data.orders.length ? d.data.orders.map((o: any) => <Row key={o.id} o={o} reload={d.reload} go={(id) => go("orders", id)} />) : <T>No pilot orders yet.</T>}
    </View>
  );
}
const colors_muted = "#6B7280";
