import React, { useState } from "react";
import { Image, Linking, Platform, Pressable, View } from "react-native";
import { useRouter } from "expo-router";
import { BACKEND_URL, loadToken } from "@/src/api";

import { api } from "@/src/api";
import { MoneyFlow } from "@/src/laundry/admin/reports";
import { Pill, Row2, SERVICE, SPEED, StatusPill, istTime, kgText, rupees, usePoll } from "@/src/laundry/kit";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Chip, Empty, ErrorView, Input, Loading, Sheet, T, toast } from "@/src/ui";

const post = (p: string, body: any = {}, method = "POST") => api(`/laundry/admin${p}`, { method, body });

function Stat({ label, value, tone }: { label: string; value: string | number; tone?: string }) {
  const { colors } = useTheme();
  return <Card style={{ flexGrow: 1, flexBasis: 140, gap: 2 }}><T v="caption" color={colors.muted}>{label}</T><T style={{ fontSize: 28, lineHeight: 34 }} weight="extrabold" color={tone}>{value}</T></Card>;
}

const ALERT_LABEL: Record<string, string> = { unaccepted: "Not accepted", late_risk: "Late risk", pro_offline: "Pro offline", sos: "SOS", low_rating: "Low rating", claim: "Claim", heavy_weight: "Weight +30%", payment_failed: "Payment failed", chat_slow: "Slow chat reply" };

// ---------------------------------------------------------------- A1 live ops
export function LiveOps({ tick, open }: { tick: number; open: (id: string) => void }) {
  const { colors } = useTheme();
  const { data, error, reload } = usePoll<any>("/laundry/admin/overview", [tick], 5);
  if (!data && !error) return <Loading />;
  if (!data) return <ErrorView message={error} onRetry={reload} />;
  const k = data.kpis;
  const board = ["booked", "assigned", "picked_up", "washing", "ready", "out_for_delivery"];
  return (
    <View style={{ gap: space.lg }}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
        <Stat label="Orders today" value={k.orders_today} /><Stat label="In progress" value={k.active} /><Stat label="Unassigned" value={k.unassigned} tone={k.unassigned ? colors.error : undefined} />
        <Stat label="Delivered today" value={k.delivered_today} tone={colors.success} /><Stat label="Late risk" value={k.late_risk} tone={k.late_risk ? colors.warning : undefined} />
        <Stat label="Pros online" value={k.pros_online} /><Stat label="Pros to approve" value={k.pros_pending} /><Stat label="Open claims" value={k.open_claims} /><Stat label="Revenue today" value={rupees(k.revenue_today)} />
      </View>
      <T v="h2">Alerts ({data.alerts.length})</T>
      {!data.alerts.length ? <Card tone="sage"><T>All clear.</T></Card> : null}
      {data.alerts.map((a: any) => (
        <Card key={a.id} testID={`alert-${a.kind}`} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <Pill text={ALERT_LABEL[a.kind] || a.kind} color={["sos", "unaccepted", "payment_failed"].includes(a.kind) ? "#B42318" : "#B7791F"} />
          <T style={{ flex: 1 }}>{a.text}</T>
          <T v="caption" color={colors.muted}>{istTime(a.at)}</T>
          {a.order_id ? <Button small variant="secondary" title="Open" onPress={() => open(a.order_id)} /> : null}
          <Button small variant="ghost" title="Close" onPress={async () => { await post(`/alerts/${a.id}/close`); reload(); }} />
        </Card>
      ))}
      <T v="h2">Order board</T>
      <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap", alignItems: "flex-start" }}>
        {board.map((st) => (
          <View key={st} style={{ flexGrow: 1, flexBasis: 170, gap: space.sm }}>
            <StatusPill status={st} />
            {data.orders.filter((o: any) => o.status === st).map((o: any) => (
              <Card key={o.id} onPress={() => open(o.id)} style={{ padding: space.md, gap: 2, borderColor: o.late_risk ? colors.warning : colors.border }}>
                <T weight="bold">{o.no}</T><T v="caption" color={colors.muted}>{SERVICE[o.service]} · {kgText(o.est_grams)}</T><T v="caption" color={colors.muted}>{o.pincode} · {o.slot?.start}</T>
                {o.late_risk ? <T v="caption" weight="bold" color={colors.warning}>Late risk</T> : null}
              </Card>
            ))}
          </View>
        ))}
      </View>
    </View>
  );
}

// ---------------------------------------------------------------- A2/A3 orders and dispatch
export function OrdersSection({ tick, focus, clear }: { tick: number; focus: string; clear: () => void }) {
  const { colors } = useTheme();
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(focus);
  React.useEffect(() => { if (focus) setSel(focus); }, [focus]);
  const { data, error, reload } = usePoll<any[]>(`/laundry/admin/orders?status=${status}&q=${encodeURIComponent(q)}`, [tick, status, q], 10);
  const sum = usePoll<any>("/laundry/admin/orders-summary", [tick], 10);
  const c = sum.data?.counts || {};
  const Tile = ({ label, value, sub, tone, id }: { label: string; value: string; sub?: string; tone?: string; id: string }) => (
    <Card testID={id} style={{ flexGrow: 1, flexBasis: 140, gap: 2 }}><T v="caption" color={colors.muted}>{label}</T><T style={{ fontSize: 24, lineHeight: 30 }} weight="extrabold" color={tone}>{value}</T>{sub ? <T v="caption" color={colors.muted}>{sub}</T> : null}</Card>
  );
  const STAGES: [string, string][] = [["", "All"], ["booked", "Booked"], ["assigned", "Assigned"], ["picked_up", "Picked up"], ["washing", "Washing"], ["ready", "Ready"], ["out_for_delivery", "Out for delivery"], ["delivered", "Delivered"], ["claim_open", "Claim open"], ["cancelled", "Cancelled"]];
  const total = Object.values(c).reduce((a: number, b: any) => a + Number(b), 0);
  return (
    <View style={{ gap: space.md }}>
      {sum.data ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }} testID="booking-summary">
          <Tile id="bk-today" label="Booked today" value={String(sum.data.booked_today)} sub={`${rupees(sum.data.sale_today)} in sales`} />
          <Tile id="bk-waiting" label="Waiting for a Pro" value={String(sum.data.waiting)} tone={sum.data.waiting ? colors.error : undefined} sub={sum.data.scheduled ? `${sum.data.scheduled} more booked for later` : "Pickup within 24 hours"} />
          <Tile id="bk-progress" label="In progress" value={String(sum.data.in_progress)} sub="Assigned to picked up to out for delivery" />
          <Tile id="bk-delivered" label="Delivered" value={String(c.delivered || 0)} sub={`${c.cancelled || 0} cancelled`} />
        </View>
      ) : null}
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
        {STAGES.map(([s, l]) => { const n = s ? c[s] || 0 : total; return (s && !n && status !== s) ? null : <Chip key={s} label={`${l} ${n}`} selected={status === s} onPress={() => setStatus(s)} testID={`stage-${s || "all"}`} />; })}
      </View>
      <Input value={q} onChangeText={setQ} placeholder="Search order no. or mobile" testID="order-search" />
      {!data && !error ? <Loading /> : null}
      {error && !data ? <ErrorView message={error} onRetry={reload} /> : null}
      {data && !data.length ? <Empty icon="package" title="No orders" /> : null}
      {data?.map((o) => (
        <Card key={o.id} testID={`aorder-${o.no}`} onPress={() => setSel(o.id)} style={{ gap: 4 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T weight="bold">{o.no}</T><StatusPill status={o.status} /></View>
          <T color={colors.muted}>{o.customer_name} · {o.customer_mobile} · {o.flat}, {o.address} · {o.pincode}</T>
          <T v="caption" color={colors.muted}>{SERVICE[o.service]} · {SPEED[o.speed]} · {kgText(o.final_grams || o.est_grams)} · {o.slot?.label}</T>
          {o.money && !o.money.cancelled ? <T v="caption" weight="bold">Sale {rupees(o.money.sale)} · TezHelp {rupees(o.money.tezhelp)} · Pro {rupees(o.money.pro)} · GST {rupees(o.money.gst)}{o.money.discount ? ` · discount ${rupees(o.money.discount)}` : ""}</T> : null}
        </Card>
      ))}
      <OrderSheet id={sel} onClose={() => { setSel(""); clear(); reload(); }} />
    </View>
  );
}

function OrderSheet({ id, onClose }: { id: string; onClose: () => void }) {
  const { colors } = useTheme();
  const router = useRouter();
  const { data: o, reload } = usePoll<any>(id ? `/laundry/admin/orders/${id}` : "/laundry/prices", [id], 8);
  const cands = usePoll<any[]>(id ? `/laundry/admin/orders/${id}/candidates` : "/laundry/prices", [id, o?.status], 15);
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const run = async (fn: () => Promise<any>, ok: string) => { try { await fn(); toast(ok); reload(); } catch (e: any) { toast(e.message, "error"); } };
  if (!id) return null;
  return (
    <Sheet visible onClose={onClose} title={o?.no || "Order"}>
      {!o || !o.events ? <Loading /> : (
        <View style={{ gap: space.md }}>
          <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}><StatusPill status={o.status} /><T color={colors.muted}>{o.customer_name} · {o.customer_mobile}</T></View>
          <Row2 k={`${SERVICE[o.service]} · ${SPEED[o.speed]}`} v={kgText(o.final_grams || o.est_grams)} />
          {o.money && !o.money.cancelled ? <MoneyFlow m={o.money} title={o.money.final ? "Final bill" : "Estimate until the laundry is weighed"} testID="order-flow" /> : null}
          <Row2 k="Paid so far" v={rupees(o.paid || 0)} />
          {o.balance_due > 0 ? <Row2 k="Customer still owes" v={rupees(o.balance_due)} bold color={colors.warning} /> : null}
          {o.balance_due > 0 ? <Button small variant="secondary" testID="waive-due" title={`Waive ${rupees(o.balance_due)} (TezHelp absorbs it)`} onPress={() => run(() => post(`/orders/${id}/waive-due`, {}), "Extra waived")} /> : null}
          <Row2 k="Pro" v={o.pro?.name || "Not assigned"} />
          <Row2 k="Address" v={`${o.flat}, ${o.address} · ${o.pincode}`} />
          {o.maps_url ? <Button small variant="outline" icon="map-pin" title="Open map location" onPress={() => Linking.openURL(o.maps_url)} /> : null}
          {o.pro ? <Button small variant="outline" icon="message-circle" testID="admin-view-chat" title="Read the chat" onPress={() => { onClose(); router.push(`/chat/${id}` as any); }} /> : null}
          <T v="label" color={colors.muted}>HISTORY</T>
          {o.events.map((e: any, i: number) => <T key={i} v="caption">{istTime(e.at)} · {e.to || e.kind} · {e.by}{e.note ? ` · ${e.note}` : ""}</T>)}
          {["booked", "assigned"].includes(o.status) ? (
            <View style={{ gap: space.sm }}>
              <T v="label" color={colors.muted}>{o.status === "booked" ? "ASSIGN A PRO" : "REASSIGN"}</T>
              <T v="caption" color={colors.muted}>Approved Pros in pincode {o.pincode}</T>
              {cands.data?.length ? cands.data.map((c) => (
                <Card key={c.id} style={{ flexDirection: "row", alignItems: "center", gap: space.md, padding: space.md, opacity: c.available ? 1 : 0.75 }}>
                  <View style={{ flex: 1 }}>
                    <T weight="bold">{c.name}</T>
                    <T v="caption" color={colors.muted}>{c.level} · {c.points} pts{c.distance_km != null ? ` · ${c.distance_km} km away` : ""} · {kgText(c.open_grams)} open</T>
                    {c.available ? <T v="caption" weight="bold" color={colors.success}>Available now</T> : <T v="caption" weight="bold" color={colors.warning}>{c.why_not}</T>}
                  </View>
                  <Button small variant={c.available ? "primary" : "secondary"} testID={`assign-${c.name}`} title="Assign" onPress={() => run(() => post(`/orders/${id}/assign`, { pro_id: c.id }), "Assigned")} />
                </Card>
              )) : <T color={colors.warning}>No approved Pro works pincode {o.pincode}.</T>}
            </View>
          ) : null}
          <Input value={amount} onChangeText={setAmount} keyboardType="number-pad" placeholder="Amount (₹) for credit / refund" />
          <Input value={note} onChangeText={setNote} placeholder="Note" />
          <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
            <Button small variant="secondary" title="Give credit" disabled={!Number(amount)} onPress={() => run(() => post(`/orders/${id}/credit`, { amount: Math.round(Number(amount) * 100), note }), "Credit added")} />
            {["delivered", "closed", "claim_open"].includes(o.status) ? <Button small variant="secondary" title="Refund" disabled={!Number(amount)} onPress={() => run(() => post(`/orders/${id}/refund`, { amount: Math.round(Number(amount) * 100), note }), "Refunded")} /> : null}
            {!["delivered", "closed", "cancelled", "claim_open"].includes(o.status) ? <Button small variant="danger" title="Cancel order" onPress={() => run(() => post(`/orders/${id}/cancel`, { note }), "Cancelled")} /> : null}
          </View>
        </View>
      )}
    </Sheet>
  );
}

// ---------------------------------------------------------------- A4 Pros
const DOC_LABEL: Record<string, string> = { aadhaar_front: "Aadhaar front", aadhaar_back: "Aadhaar back", pan_front: "PAN front" };

/** ID photos are private: fetched with the admin's sign-in and shown from memory, never from a public link. */
function KycDocs({ pro }: { pro: any }) {
  const { colors } = useTheme();
  const [open, setOpen] = useState(false);
  const [urls, setUrls] = useState<Record<string, string>>({});
  const show = async () => {
    setOpen(true);
    if (Platform.OS !== "web") return toast("Open the web dashboard to view ID photos.", "error");
    const token = await loadToken();
    const out: Record<string, string> = {};
    for (const k of pro.kyc_docs) {
      try { const r = await fetch(`${BACKEND_URL}/api/laundry/admin/kyc/${pro.id}/${k}`, { headers: { Authorization: `Bearer ${token}` } }); if (r.ok) out[k] = URL.createObjectURL(await r.blob()); } catch { /* skip */ }
    }
    setUrls(out);
  };
  return (
    <View style={{ gap: space.sm }}>
      <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center", flexWrap: "wrap" }}>
        <Pill text={pro.kyc_status === "verified" ? "ID verified" : `${pro.kyc_docs.length}/3 ID photos`} color={pro.kyc_status === "verified" ? "#2F7D5B" : pro.kyc_docs.length === 3 ? "#B7791F" : "#B42318"} />
        {pro.kyc_docs.length ? <Button small variant="secondary" testID={`view-id-${pro.name}`} title={open ? "Hide ID" : "View ID photos"} onPress={() => (open ? setOpen(false) : show())} /> : null}
      </View>
      {open ? <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>{pro.kyc_docs.map((k: string) => (
        <View key={k} style={{ gap: 4 }}>
          <T v="caption" color={colors.muted}>{DOC_LABEL[k]}</T>
          {urls[k] ? <Image source={{ uri: urls[k] }} resizeMode="contain" style={{ width: 220, height: 150, borderRadius: radius.md, backgroundColor: colors.border }} /> : <View style={{ width: 220, height: 150, borderRadius: radius.md, backgroundColor: colors.border }} />}
        </View>
      ))}</View> : null}
    </View>
  );
}

export function ProsSection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const [st, setSt] = useState("");
  const { data, error, reload } = usePoll<any[]>(`/laundry/admin/pros?status=${st}`, [tick, st], 15);
  const act = async (id: string, body: any) => { try { await post(`/pros/${id}`, body); reload(); } catch (e: any) { toast(e.message, "error"); } };
  const special = async (id: string, granted: boolean, max_km: number) => { try { await post(`/pros/${id}/special`, { granted, max_km }); toast(granted ? "Special access saved" : "Special access removed"); reload(); } catch (e: any) { toast(e.message, "error"); } };
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", gap: space.sm }}>{["", "applied", "active", "suspended"].map((s) => <Chip key={s} label={s || "All"} selected={st === s} onPress={() => setSt(s)} />)}</View>
      {!data && !error ? <Loading /> : null}
      {data && !data.length ? <Empty icon="users" title="No Pros here" /> : null}
      {data?.map((p) => (
        <Card key={p.id} testID={`pro-${p.name}`} style={{ gap: space.sm }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}><T weight="bold">{p.name}</T><Pill text={p.status} color={p.status === "active" ? "#2F7D5B" : p.status === "applied" ? "#B7791F" : "#B42318"} /></View>
          <T color={colors.muted}>{p.mobile} · {p.pincode}</T>
          <T v="caption" color={colors.muted}>{p.flat}, {p.address}</T>
          <KycDocs pro={p} />
          <T v="caption" color={colors.muted}>{p.level} · {p.points} pts · iron {p.unlock?.iron ? "yes" : "no"} · express {p.unlock?.express ? "yes" : "no"} · owed {rupees(p.balance)}</T>
          {p.special?.granted ? (
            <View testID={`special-${p.name}`} style={{ backgroundColor: colors.sunSoft, borderRadius: radius.md, padding: space.md, gap: space.sm }}>
              <T weight="bold" color={colors.sunInk}>Special access</T>
              <T v="caption" color={colors.sunInk}>{p.special.all_gurgaon ? "Takes any job in Gurugram" : p.special.radius_km ? `Takes jobs up to ${p.special.radius_km} km from her home` : "Has not chosen a distance yet"} · she can go up to {p.special.max_km} km</T>
              <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
                {[10, 15, 25, 50].map((k) => <Chip key={k} label={`Up to ${k} km`} selected={p.special.max_km === k} onPress={() => special(p.id, true, k)} />)}
              </View>
            </View>
          ) : null}
          <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
            {p.status === "applied" ? <Button small testID={`approve-${p.name}`} title="Approve" disabled={p.kyc_docs.length < 3} onPress={() => act(p.id, { action: "approve" })} /> : null}
            {p.lat != null ? <Button small variant="outline" icon="map-pin" title="Home on map" onPress={() => Linking.openURL(`https://www.google.com/maps?q=${p.lat},${p.lng}`)} /> : null}
            {p.status === "active" ? <Button small variant="danger" title="Suspend" onPress={() => act(p.id, { action: "suspend" })} /> : null}
            {p.status === "suspended" ? <Button small title="Reinstate" onPress={() => act(p.id, { action: "reinstate" })} /> : null}
            {p.status === "active" ? <Button small variant="secondary" title={p.unlock?.iron ? "Iron unlocked" : "Unlock iron"} onPress={() => act(p.id, { action: "promote", unlock_iron: !p.unlock?.iron })} /> : null}
            {p.status === "active" ? <Button small variant="secondary" title={p.unlock?.express ? "Express unlocked" : "Unlock express"} onPress={() => act(p.id, { action: "promote", unlock_express: !p.unlock?.express })} /> : null}
            {p.status === "active" ? <Button small testID={`special-toggle-${p.name}`} variant={p.special?.granted ? "danger" : "secondary"} title={p.special?.granted ? "Remove special access" : "Give special access"} onPress={() => special(p.id, !p.special?.granted, p.special?.max_km || 15)} /> : null}
            {p.status === "active" ? <Button small variant="secondary" title="Make Lead" onPress={() => act(p.id, { action: "promote", level: "Lead" })} /> : null}
          </View>
        </Card>
      ))}
    </View>
  );
}

// ---------------------------------------------------------------- A5 customers
function CustomerDetail({ id, back, open }: { id: string; back: () => void; open: (orderId: string) => void }) {
  const { colors } = useTheme();
  const { data, error, reload } = usePoll<any>(`/laundry/admin/customers/${id}`, [id], 30);
  const Stat = ({ label, value, sub }: { label: string; value: string; sub?: string }) => (
    <Card style={{ flexGrow: 1, flexBasis: 140, gap: 2 }}><T v="caption" color={colors.muted}>{label}</T><T style={{ fontSize: 22, lineHeight: 28 }} weight="extrabold">{value}</T>{sub ? <T v="caption" color={colors.muted}>{sub}</T> : null}</Card>
  );
  const when = (iso: string) => (iso ? istTime(iso) : "n/a");
  return (
    <View style={{ gap: space.md }} testID="customer-detail">
      <Button small variant="light" icon="chevron-left" title="All customers" onPress={back} testID="customer-back" />
      {!data ? (error ? <ErrorView message={error} onRetry={reload} /> : <Loading />) : (
        <>
          <Card style={{ gap: 4 }}>
            <T v="h2">{data.name}</T>
            <T color={colors.muted}>{data.mobile}{data.email ? ` · ${data.email}` : ""}</T>
            <T v="caption" color={colors.muted}>Joined {when(data.joined)} · last sign-in {when(data.last_login)}{data.google ? " · Google linked" : ""}</T>
            <T v="caption" color={colors.muted}>Referral code {data.referral_code || "n/a"}{data.referred_by ? ` · referred by ${data.referred_by}` : ""}</T>
            <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", marginTop: space.sm }}>
              <Button small variant="outline" icon="phone" title="Call" onPress={() => Linking.openURL(`tel:${data.mobile}`)} />
              {data.address.lat != null ? <Button small variant="outline" icon="map-pin" title="Home on map" onPress={() => Linking.openURL(`https://www.google.com/maps?q=${data.address.lat},${data.address.lng}`)} /> : null}
            </View>
          </Card>
          <Card style={{ gap: 2 }}>
            <T weight="bold">Address</T>
            <T color={data.address.pincode ? undefined : colors.muted}>{data.address.pincode ? `${data.address.flat}, ${data.address.address}${data.address.landmark ? ` (near ${data.address.landmark})` : ""} · ${data.address.pincode}` : "No address added yet"}</T>
          </Card>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
            <Stat label="Spent so far" value={rupees(data.stats.spent)} sub={`${data.stats.completed} completed · average ${rupees(data.stats.avg_order)}`} />
            <Stat label="Orders" value={String(data.stats.orders)} sub={`${data.stats.active} active · ${data.stats.cancelled} cancelled`} />
            <Stat label="Laundry washed" value={`${Math.round(data.stats.kg / 100) / 10} kg`} sub={data.stats.last_order ? `last order ${when(data.stats.last_order)}` : "no orders yet"} />
            <Stat label="Wallet" value={rupees(data.wallet)} sub="Topped up, not yet spent" />
          </View>
          <T v="h3">Orders</T>
          {data.orders.length ? data.orders.map((o: any) => (
            <Pressable key={o.id} testID={`cust-order-${o.no}`} accessibilityRole="button" onPress={() => open(o.id)}>
              <Card style={{ gap: 2 }}>
                <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}><T weight="bold">{o.no}</T><Pill text={o.status.replace(/_/g, " ")} color={o.status === "delivered" || o.status === "closed" ? "#2F7D5B" : o.status === "cancelled" ? "#B42318" : "#B7791F"} /></View>
                <T color={colors.muted}>{SERVICE[o.service] || o.service} · {SPEED[o.speed] || o.speed} · {kgText(o.final_grams || o.est_grams)} · {rupees(o.paid)}</T>
                <T v="caption" color={colors.muted}>Pickup {o.slot || when(o.pickup_at)} · booked {when(o.created_at)}{o.rating ? ` · rated ${o.rating} ★` : ""}</T>
              </Card>
            </Pressable>
          )) : <Empty icon="shirt" title="No orders yet" />}
          <T v="h3">Wallet history</T>
          {data.wallet_history.length ? <Card style={{ gap: 0 }}>{data.wallet_history.map((w: any, i: number) => (
            <View key={i} style={{ flexDirection: "row", justifyContent: "space-between", paddingVertical: 6 }}>
              <View style={{ flex: 1 }}><T>{w.label}</T><T v="caption" color={colors.muted}>{when(w.at)}</T></View>
              <T weight="bold" color={w.amount >= 0 ? colors.success : colors.error}>{w.amount >= 0 ? "+" : "−"} {rupees(Math.abs(w.amount))}</T>
            </View>
          ))}</Card> : <T color={colors.muted}>No wallet activity.</T>}
          {data.claims.length ? (
            <>
              <T v="h3">Claims and problems</T>
              {data.claims.map((c: any) => <Card key={c.id} style={{ gap: 2 }}><T weight="bold">{c.order_no || "Order"} · {String(c.status).replace(/_/g, " ")}</T><T v="caption" color={colors.muted}>{when(c.at)}</T></Card>)}
            </>
          ) : null}
          {data.coupons.length ? <T v="caption" color={colors.muted}>Coupons used: {data.coupons.map((c: any) => `${c.code} (${c.status})`).join(", ")}</T> : null}
        </>
      )}
    </View>
  );
}

export function CustomersSection({ tick, open }: { tick: number; open: (orderId: string) => void }) {
  const { colors } = useTheme();
  const [q, setQ] = useState("");
  const [sel, setSel] = useState("");
  const { data } = usePoll<any[]>(`/laundry/admin/customers?q=${encodeURIComponent(q)}`, [tick, q], 30);
  if (sel) return <CustomerDetail id={sel} back={() => setSel("")} open={open} />;
  return (
    <View style={{ gap: space.md }}>
      <Input value={q} onChangeText={setQ} placeholder="Search name or mobile" />
      {!data ? <Loading /> : data.map((c) => (
        <Pressable key={c.id} testID={`customer-${c.mobile}`} accessibilityRole="button" onPress={() => setSel(c.id)}>
          <Card style={{ gap: 2 }}><T weight="bold">{c.name}</T><T color={colors.muted}>{c.mobile} · {c.pincode || "no address"}</T><T v="caption" color={colors.muted}>{c.orders} orders · wallet {rupees(c.credits)}</T></Card>
        </Pressable>
      ))}
      {data && !data.length ? <Empty icon="users" title="No customers" /> : null}
    </View>
  );
}

// ---------------------------------------------------------------- A6 areas (pincodes)
/** How many people check their pincode on the website: today, 7 days, 30 days, and a 14 day chart. "People" are counted by device, so it is close to, not exactly, the number of real people. */
function PincodeChecks({ c }: { c: any }) {
  const { colors } = useTheme();
  const top = Math.max(1, ...c.days.map((d: any) => d.checks));
  const Tile = ({ label, w, id }: { label: string; w: any; id: string }) => (
    <Card testID={id} style={{ flexGrow: 1, flexBasis: 150, gap: 2 }}>
      <T v="caption" color={colors.muted}>{label}</T>
      <T style={{ fontSize: 26, lineHeight: 32 }} weight="extrabold">{w.people}</T>
      <T v="caption" color={colors.muted}>{w.people === 1 ? "person" : "people"} · {w.checks} {w.checks === 1 ? "check" : "checks"}{w.checks ? ` · ${Math.round((w.served / w.checks) * 100)}% could be served` : ""}</T>
    </Card>
  );
  return (
    <View style={{ gap: space.md }} testID="pincode-checks">
      <T v="h2">People checking their pincode</T>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
        <Tile id="checks-today" label="Today" w={c.today} />
        <Tile id="checks-week" label="Last 7 days" w={c.week} />
        <Tile id="checks-month" label="Last 30 days" w={c.month} />
      </View>
      <Card style={{ gap: space.sm }}>
        <T v="caption" color={colors.muted}>People per day, last 14 days (the same person checking the same pincode again within 10 minutes counts once)</T>
        <View style={{ flexDirection: "row", alignItems: "flex-end", gap: 4, height: 96 }}>
          {c.days.map((d: any) => (
            <View key={d.date} style={{ flex: 1, alignItems: "center", justifyContent: "flex-end", height: "100%" }}>
              <T v="caption" color={colors.muted}>{d.people || ""}</T>
              <View style={{ width: "100%", height: Math.max(2, Math.round((d.checks / top) * 64)), backgroundColor: d.people ? colors.brandPrimary : colors.border, borderRadius: 4 }} />
            </View>
          ))}
        </View>
        <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T v="caption" color={colors.muted}>{c.days[0].date.slice(5)}</T><T v="caption" color={colors.muted}>{c.days[c.days.length - 1].date.slice(5)}</T></View>
      </Card>
      <T v="h2">Pincodes</T>
    </View>
  );
}

export function AreasSection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const { data } = usePoll<any>("/laundry/admin/areas", [tick], 30);
  if (!data) return <Loading />;
  return (
    <View style={{ gap: space.md }}>
      {data.checks ? <PincodeChecks c={data.checks} /> : null}
      <T color={colors.muted}>A pincode is live when at least one approved Pro works there, or a Pro with special access can reach it (Pros tab). Pincodes with a waitlist and no Pro are where to recruit next.</T>
      {!data.areas.length ? <Empty icon="map-pin" title="No pincodes yet" /> : null}
      {data.areas.map((a: any) => (
        <Card key={a.pincode} testID={`area-${a.pincode}`} style={{ gap: 4 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}><T weight="bold" style={{ fontSize: 18 }}>{a.pincode}</T><Pill text={a.pros ? "Live" : "No Pro yet"} color={a.pros ? "#2F7D5B" : "#B7791F"} /></View>
          <T color={colors.muted}>{a.pros} approved Pros ({a.pros_online} online) · {a.pending_pros} waiting for approval</T>
          <T v="caption" color={colors.muted}>{a.orders} orders · {a.waitlist} on the waitlist · {a.checks || 0} pincode {a.checks === 1 ? "check" : "checks"} by {a.people || 0} {a.people === 1 ? "person" : "people"} (30 days)</T>
        </Card>
      ))}
      <T v="h2">Waitlist ({data.waitlist.length})</T>
      {data.waitlist.map((w: any) => <Card key={w.id} style={{ padding: space.md }}><T weight="bold">{w.pincode}{w.name ? ` · ${w.name}` : ""}</T><T v="caption" color={colors.muted}>{w.mobile} · {istTime(w.at)}</T></Card>)}
    </View>
  );
}

// ---------------------------------------------------------------- A7 claims
export function ClaimsSection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const { data, reload } = usePoll<any[]>("/laundry/admin/claims?status=open", [tick], 15);
  const [amt, setAmt] = useState<Record<string, string>>({});
  const decide = async (id: string, decision: string) => { try { const r = await post(`/claims/${id}/resolve`, { decision, amount: Math.round(Number(amt[id] || 0) * 100) }); toast(decision === "upheld" ? `Upheld. Paid ${rupees(r.paid)}` : "Rejected"); reload(); } catch (e: any) { toast(e.message, "error"); } };
  if (!data) return <Loading />;
  if (!data.length) return <Empty icon="shield-check" title="No open claims" />;
  return (
    <View style={{ gap: space.md }}>
      {data.map((c) => (
        <Card key={c.id} style={{ gap: space.sm }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T weight="bold">{c.order_no} · {c.kind}</T><T v="caption" color={colors.muted}>{istTime(c.at)}</T></View>
          <T color={colors.muted}>{c.customer} · {c.mobile}</T>
          {c.text ? <T>{c.text}</T> : null}
          <Input value={amt[c.id] || ""} onChangeText={(v) => setAmt({ ...amt, [c.id]: v })} keyboardType="number-pad" placeholder="Credit to customer (₹, max 2,000)" />
          <View style={{ flexDirection: "row", gap: space.sm }}><Button small title="Uphold" onPress={() => decide(c.id, "upheld")} /><Button small variant="danger" title="Reject" onPress={() => decide(c.id, "rejected")} /></View>
        </Card>
      ))}
    </View>
  );
}

// ---------------------------------------------------------------- A8 money
/** Who to pay and how much. You pay the Pro by UPI yourself, then press "Mark paid" so the ledger and the Pro's balance catch up. */
function PayoutsCard({ tick, onChange }: { tick: number; onChange: () => void }) {
  const { colors } = useTheme();
  const { data, reload } = usePoll<any>("/laundry/admin/payouts", [tick], 20);
  const [ref, setRef] = useState<Record<string, string>>({});
  const [amt, setAmt] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState("");
  if (!data) return <Loading />;
  const done = () => { reload(); onChange(); };
  const act = async (key: string, fn: () => Promise<any>, ok: string) => {
    setBusy(key);
    try { await fn(); toast(ok); done(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const who = (r: any) => `${r.name} · ${r.mobile}`;
  return (
    <Card testID="payouts-card" style={{ gap: space.md }}>
      <T v="h2">Pro payouts</T>
      <T color={colors.muted}>Pay each Pro by UPI from your own bank or UPI app, then press Mark paid. The amount comes off their balance only when you do.</T>
      <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
        <View style={{ flex: 1, minWidth: 180, backgroundColor: colors.sunSoft, borderRadius: radius.lg, padding: space.lg }}><T v="caption" weight="bold" color={colors.sunInk}>Asked to be paid</T><T v="h1" color={colors.sunInk} testID="payouts-to-pay">{rupees(data.to_pay_total)}</T></View>
        <View style={{ flex: 1, minWidth: 180, backgroundColor: colors.aquaSoft, borderRadius: radius.lg, padding: space.lg }}><T v="caption" weight="bold" color={colors.aquaInk}>Owed to all Pros</T><T v="h1" color={colors.aquaInk}>{rupees(data.owed_total)}</T></View>
      </View>

      <T v="h3">Requests to pay</T>
      {data.requests.length ? data.requests.map((r: any) => (
        <View key={r.id} testID="payout-request" style={{ gap: space.sm, backgroundColor: colors.sunSoft, borderRadius: radius.lg, padding: space.lg }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.md, flexWrap: "wrap" }}>
            <View style={{ flex: 1, minWidth: 220 }}><T weight="bold">{who(r)}</T><T selectable color={colors.muted}>UPI ID: {r.upi}</T><T v="caption" color={colors.muted}>Asked {istTime(r.requested_at)}</T></View>
            <T weight="extrabold" style={{ fontSize: 22 }}>{rupees(r.amount)}</T>
          </View>
          <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", alignItems: "flex-end" }}>
            <View style={{ flex: 1, minWidth: 180 }}><Input placeholder="UPI reference (optional)" value={ref[r.id] || ""} onChangeText={(v) => setRef({ ...ref, [r.id]: v })} /></View>
            <Button testID="payout-paid" small title="Mark paid" loading={busy === r.id} onPress={() => act(r.id, () => post(`/payouts/${r.id}/paid`, { reference: ref[r.id] || "" }), "Marked paid")} />
            <Button small variant="outline" title="Reject" onPress={() => act(r.id, () => post(`/payouts/${r.id}/reject`, { reason: ref[r.id] || "" }), "Rejected")} />
          </View>
        </View>
      )) : <T color={colors.muted}>Nobody is waiting to be paid.</T>}

      <T v="h3">Balances owed</T>
      {data.owed.length ? data.owed.map((o: any) => (
        <View key={o.pro_id} style={{ gap: space.sm, backgroundColor: colors.surface, borderRadius: radius.lg, padding: space.lg }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.md, flexWrap: "wrap" }}>
            <View style={{ flex: 1, minWidth: 220 }}><T weight="bold">{who(o)}</T><T selectable color={colors.muted}>{o.upi ? `UPI ID: ${o.upi}` : "No UPI ID saved"}</T></View>
            <T weight="bold">{rupees(o.balance)}</T>
          </View>
          <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", alignItems: "flex-end" }}>
            <View style={{ width: 130 }}><Input keyboardType="numeric" placeholder={`Rs ${o.balance / 100}`} value={amt[o.pro_id] || ""} onChangeText={(v) => setAmt({ ...amt, [o.pro_id]: v })} /></View>
            <View style={{ flex: 1, minWidth: 160 }}><Input placeholder="UPI reference (optional)" value={ref["b" + o.pro_id] || ""} onChangeText={(v) => setRef({ ...ref, ["b" + o.pro_id]: v })} /></View>
            <Button small variant="secondary" title="Mark paid" loading={busy === "b" + o.pro_id} onPress={() => act("b" + o.pro_id, () => post("/payouts/pay-balance", { pro_id: o.pro_id, amount: amt[o.pro_id] ? rs(amt[o.pro_id]) : o.balance, reference: ref["b" + o.pro_id] || "" }), "Marked paid")} />
          </View>
        </View>
      )) : <T color={colors.muted}>No Pro has a balance.</T>}

      {data.paid.length ? <T v="h3">Paid recently</T> : null}
      {data.paid.map((r: any) => <T key={r.id} v="caption" color={colors.muted}>{istTime(r.paid_at)} · {who(r)} · {rupees(r.amount)}{r.reference ? ` · ${r.reference}` : ""}</T>)}
    </Card>
  );
}

export function MoneySection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const { data, reload } = usePoll<any>("/laundry/admin/money", [tick], 20);
  if (!data) return <Loading />;
  return (
    <View style={{ gap: space.md }}>
      <PayoutsCard tick={tick} onChange={reload} />
      <Card tone={data.trial.balanced ? "sage" : undefined} style={{ gap: 4 }}>
        <T weight="bold" color={data.trial.balanced ? colors.success : colors.error}>{data.trial.balanced ? "Ledger balanced" : "LEDGER OUT OF BALANCE"}</T>
        <T color={colors.muted}>Debits {rupees(data.trial.debit)} · Credits {rupees(data.trial.credit)}</T>
      </Card>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
        {Object.entries(data.accounts).map(([a, v]: any) => <Stat key={a} label={a.replace(/_/g, " ")} value={rupees(v)} />)}
      </View>
      <T v="caption" color={colors.muted}>Each account shows credits minus debits. Gateway is cash in (negative) and cash paid out to Pros (positive); pro payable is what TezHelp owes Pros.</T>
      <T v="h2">Recent entries</T>
      {data.recent.map((e: any) => <T key={e.id} v="caption">{istTime(e.at)} · {e.kind} · {e.account} · {e.debit ? `Dr ${rupees(e.debit)}` : `Cr ${rupees(e.credit)}`}</T>)}
    </View>
  );
}

// ---------------------------------------------------------------- A9 prices and coupons
const SV: [string, string][] = [["wash_fold", "Wash + Fold"], ["wash_iron", "Wash + Iron"]];
const STATE: Record<string, [string, string]> = { active: ["Live", "#2F7D5B"], paused: ["Paused", "#6B5A6E"], scheduled: ["Starts later", "#B7791F"], expired: ["Expired", "#B42318"], used_up: ["All uses taken", "#B42318"], budget_used: ["Budget used up", "#B42318"] };
const rs = (v: string) => Math.round(Number(v || 0) * 100);

export function PricesSection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const { data, reload } = usePoll<any>("/laundry/admin/config", [tick], 600);
  const [edit, setEdit] = useState<any>(null);
  const [all, setAll] = useState("");
  if (!data) return <Loading />;
  const p = edit || data.prices;
  const upd = (sv: string, sp: string, k: string, v: any) => setEdit({ ...p, [sv]: { ...p[sv], [sp]: { ...p[sv][sp], [k]: v } } });
  const proOf = (e: any) => Math.floor((e.customer * (100 - Number(e.commission_pct || 0))) / 100 + 0.5);   // exact, to the paisa: 75% of Rs 69 is Rs 51.75
  const save = async () => {
    const out: any = {};
    for (const [sv] of SV) for (const sp of ["next_day", "express"]) (out[sv] ||= {})[sp] = { customer: p[sv][sp].customer, commission_pct: Number(p[sv][sp].commission_pct) };
    try { await post("/config", { prices: out }, "PUT"); setEdit(null); toast("Prices saved"); reload(); } catch (e: any) { toast(e.message, "error"); }
  };
  const applyAll = () => { const n = Number(all); if (!(n >= 0 && n <= 90)) return toast("Enter a % between 0 and 90", "error"); const q: any = {}; for (const [sv] of SV) { q[sv] = {}; for (const sp of ["next_day", "express"]) q[sv][sp] = { ...p[sv][sp], commission_pct: n }; } setEdit(q); };
  return (
    <View style={{ gap: space.md }}>
      <T v="h2">Prices and TezHelp's share</T>
      <T color={colors.muted}>Set what the customer pays per kg and the % TezHelp keeps. The Pro earns exactly the rest: if TezHelp keeps 25%, the Pro gets 75.00% of every order. Changes apply to new orders only.</T>
      <Card style={{ flexDirection: "row", gap: space.md, alignItems: "flex-end" }}>
        <View style={{ flex: 1 }}><Input label="Use one TezHelp % for everything" keyboardType="numeric" value={all} onChangeText={setAll} placeholder="e.g. 40" testID="price-all-pct" /></View>
        <Button small variant="secondary" title="Apply to all" onPress={applyAll} />
      </Card>
      {SV.map(([sv, label]) => ["next_day", "express"].map((sp) => {
        const e = p[sv][sp];
        const pro = proOf(e);
        return (
          <Card key={sv + sp} style={{ gap: space.sm }}>
            <T weight="bold">{label} · {sp === "next_day" ? "Next-day" : "Express"}</T>
            <View style={{ flexDirection: "row", gap: space.md }}>
              <View style={{ flex: 1 }}><Input label="Customer pays ₹/kg" keyboardType="numeric" value={String(e.customer / 100)} onChangeText={(v) => upd(sv, sp, "customer", rs(v))} testID={`price-${sv}-${sp}-customer`} /></View>
              <View style={{ flex: 1 }}><Input label="TezHelp keeps %" keyboardType="numeric" value={String(e.commission_pct)} onChangeText={(v) => upd(sv, sp, "commission_pct", v)} testID={`price-${sv}-${sp}-pct`} /></View>
            </View>
            <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
              <T color={colors.success} weight="bold">Pro earns {rupees(pro)} / kg ({Math.round((100 - Number(e.commission_pct || 0)) * 100) / 100}%)</T>
              <T color={colors.brandPrimary} weight="bold">TezHelp keeps {rupees(e.customer - pro)} / kg</T>
            </View>
          </Card>
        );
      }))}
      {edit ? <View style={{ flexDirection: "row", gap: space.md }}><View style={{ flex: 1 }}><Button testID="save-prices" title="Save prices" onPress={save} /></View><Button variant="outline" title="Discard" onPress={() => setEdit(null)} /></View> : null}
      <TaxFeesCard data={data} reload={reload} />
      <SlotsCard tick={tick} />
      <CouponsSection tick={tick} />
    </View>
  );
}

/** GST and the Trust & Safety Fee: what is added to every order on top of the price. */
function TaxFeesCard({ data, reload }: { data: any; reload: () => void }) {
  const { colors } = useTheme();
  const [gst, setGst] = useState<string | null>(null);
  const [gstin, setGstin] = useState<string | null>(null);
  const [fee, setFee] = useState<string | null>(null);
  const [svc, setSvc] = useState<string | null>(null);
  const sv = svc ?? String(data.gst.service_pct ?? 18);
  const g = gst ?? String(data.gst.pct);
  const gi = gstin ?? data.gst.gstin;
  const f = fee ?? String(data.trust_fee.amount / 100);
  const dirty = svc !== null || gst !== null || gstin !== null || fee !== null;
  const save = async () => {
    try {
      await post("/config", { gst: { pct: Number(g), service_pct: Number(sv), gstin: gi, sac: data.gst.sac, service_sac: data.gst.service_sac }, trust_fee: { amount: Math.round(Number(f || 0) * 100) } }, "PUT");
      setSvc(null); setGst(null); setGstin(null); setFee(null); toast("Taxes and fees saved"); reload();
    } catch (e: any) { toast(e.message, "error"); }
  };
  return (
    <Card style={{ gap: space.md }} testID="tax-fees">
      <T v="h3">GST and Trust & Safety Fee</T>
      <T color={colors.muted}>Added on top of the price, the way marketplaces invoice it. The Pro's share of the price is taxed at the service rate. TezHelp's share (the commission, less any coupon) and the Trust & Safety Fee are taxed at the platform rate. Customers see one line, "Est. govt. taxes", with no rates. Changes apply to new orders only.</T>
      <View style={{ flexDirection: "row", gap: space.md }}>
        <View style={{ flex: 1 }}><Input label="GST on Pro's share (%)" keyboardType="numeric" value={sv} onChangeText={setSvc} testID="gst-service-pct" /></View>
        <View style={{ flex: 1 }}><Input label="GST on TezHelp share + fee (%)" keyboardType="numeric" value={g} onChangeText={setGst} testID="gst-pct" /></View>
      </View>
      <Input label="Trust & Safety Fee (₹ per order, before GST)" keyboardType="numeric" value={f} onChangeText={setFee} testID="trust-fee" />
      <T v="caption" color={colors.muted}>The fee is charged once on each order that is accepted and completed. It helps cover identity verification, safety screening, fraud prevention and order protection. Customers see it as "Trust & Safety Fee" and get it back if they cancel. Leave it at 0 to switch it off. Recharging the wallet never carries GST or a fee.</T>
      <Input label="TezHelp GSTIN (shown on invoices)" value={gi} onChangeText={(v) => setGstin(v.toUpperCase())} autoCapitalize="characters" placeholder="09ABCDE1234F1Z5" testID="gstin" />
      {dirty ? <Button testID="save-tax-fees" title="Save taxes and fees" onPress={save} /> : null}
    </Card>
  );
}

/** Switch pickup slots on or off. A slot that is off still shows to customers, greyed out as "Not available", and cannot be booked. */
function SlotsCard({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const cfg = usePoll<any>("/laundry/admin/config", [tick], 600);
  const [busy, setBusy] = useState("");
  if (!cfg.data) return null;
  const off: Record<string, string[]> = cfg.data.slots_off || { next_day: [], express: [] };
  const toggle = async (speed: string, start: string) => {
    const cur = off[speed] || [];
    const next = { ...off, [speed]: cur.includes(start) ? cur.filter((x) => x !== start) : [...cur, start] };
    setBusy(speed + start);
    try { await post("/config", { slots_off: next }, "PUT"); toast(cur.includes(start) ? "Slot switched on" : "Slot switched off"); cfg.reload(); } catch (e: any) { toast(e.message, "error"); }
    setBusy("");
  };
  return (
    <View style={{ gap: space.md }} testID="slots-card">
      <T v="h2">Pickup slots</T>
      <T color={colors.muted}>Switch a slot off when you cannot cover it, for example when too few Pros are free. It stays visible to customers, greyed out as "Not available", and nobody can book it. It applies to every day until you switch it back on.</T>
      {Object.entries(cfg.data.slots as Record<string, string[][]>).map(([speed, list]) => (
        <Card key={speed} style={{ gap: space.sm }}>
          <T weight="bold">{(SPEED as any)[speed] || speed}</T>
          <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
            {list.map(([s, e]) => {
              const on = !(off[speed] || []).includes(s);
              return <Chip key={s} testID={`slot-${speed}-${s}`} label={`${s} – ${e}  ${on ? "ON" : "OFF"}`} selected={on} onPress={() => (busy ? undefined : toggle(speed, s))} />;
            })}
          </View>
        </Card>
      ))}
    </View>
  );
}

const blank = { code: "", type: "flat", amount: "", percent: "", max_discount: "", usage_limit: "", per_user_limit: "1", budget: "", min_order: "", starts_at: "", expires_at: "", first_order_only: false, public: false, note: "", services: [] as string[] };
const inRupees = (p: any) => (p ? String(Math.round(Number(p)) / 100) : "");

function CouponsSection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const { data, reload } = usePoll<any[]>("/laundry/admin/coupons", [tick], 30);
  const cfg = usePoll<any>("/laundry/admin/config", [tick], 600);
  const [form, setForm] = useState<any>(null);
  const [uses, setUses] = useState<{ code: string; rows: any[] } | null>(null);
  if (!data || !cfg.data) return <Loading />;
  const f = (k: string) => (v: any) => setForm({ ...form, [k]: v });
  const toApi = (c: any) => ({
    code: c.code.trim().toUpperCase(), type: c.type, active: c.active ?? true, first_order_only: c.first_order_only, public: c.public, note: c.note,
    per_user_limit: Number(c.per_user_limit || 1),
    ...(c.type === "flat" ? { amount: rs(c.amount) } : { percent: Number(c.percent), ...(c.max_discount ? { max_discount: rs(c.max_discount) } : {}) }),
    ...(c.usage_limit ? { usage_limit: Number(c.usage_limit) } : {}), ...(c.budget ? { budget: rs(c.budget) } : {}), ...(c.min_order ? { min_order: rs(c.min_order) } : {}),
    ...(c.starts_at ? { starts_at: c.starts_at } : {}), ...(c.expires_at ? { expires_at: c.expires_at } : {}),
    ...(c.services?.length ? { services: c.services } : {}),
  });
  const stored = (cfg.data.coupons || []) as any[];
  const saveAll = async (list: any[], msg: string) => { try { await post("/config", { coupons: list }, "PUT"); toast(msg); setForm(null); reload(); cfg.reload(); } catch (e: any) { toast(e.message, "error"); } };
  const create = () => saveAll([...stored, toApi(form)], "Coupon added");
  const save = () => saveAll(stored.map((x) => (x.code === form.code ? toApi(form) : x)), "Coupon updated");     // the whole coupon is replaced by what the form says, so a cleared limit really is cleared
  const edit = (c: any) => setForm({ ...blank, editing: true, code: c.code, type: c.type || "flat", active: c.active ?? true, amount: inRupees(c.amount), percent: c.percent ? String(c.percent) : "", max_discount: inRupees(c.max_discount),
    usage_limit: c.usage_limit ? String(c.usage_limit) : "", per_user_limit: String(c.per_user_limit || 1), budget: inRupees(c.budget), min_order: inRupees(c.min_order), starts_at: c.starts_at || "", expires_at: c.expires_at || "",
    first_order_only: !!c.first_order_only, public: !!c.public, note: c.note || "", services: c.services || [] });
  const toggle = (c: any) => saveAll(stored.map((x) => (x.code === c.code ? { ...x, active: !(x.active ?? true) } : x)), c.active === false ? "Coupon resumed" : "Coupon paused");
  const show = async (code: string) => { try { setUses({ code, rows: await api(`/laundry/admin/coupons/${code}/uses`) }); } catch (e: any) { toast(e.message, "error"); } };
  const ok = form && /^[A-Za-z0-9]{3,20}$/.test(form.code.trim()) && (form.type === "flat" ? Number(form.amount) > 0 : Number(form.percent) > 0 && Number(form.percent) <= 100);
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
        <T v="h2">Coupons</T>
        <Button small testID="new-coupon" title="New coupon" onPress={() => setForm({ ...blank })} />
      </View>
      <T color={colors.muted}>Each coupon stops by itself when its limit is reached. A cancelled order gives its coupon use and money back.</T>
      {!data.length ? <Empty icon="ticket" title="No coupons" /> : null}
      {data.map((c) => {
        const [label, tone] = STATE[c.state] || [c.state, colors.muted];
        return (
          <Card key={c.code} testID={`coupon-${c.code}`} style={{ gap: space.sm }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
              <T weight="extrabold" style={{ fontSize: 18 }}>{c.code}</T><Pill text={label} color={tone} />
            </View>
            <T weight="bold">{c.type === "percent" ? `${c.percent}% off${c.max_discount ? `, up to ${rupees(c.max_discount)}` : ""}` : `${rupees(c.amount)} off`}{c.first_order_only ? " · first order only" : ""}{c.min_order ? ` · min order ${rupees(c.min_order)}` : ""}{c.services?.length ? ` · only ${c.services.map((s: string) => SERVICE[s] || s).join(", ")}` : ""}</T>
            <T v="caption" color={colors.muted}>
              {c.usage_limit ? `${c.uses} of ${c.usage_limit} uses` : `${c.uses} ${c.uses === 1 ? "use" : "uses"}`} · {c.customers} {c.customers === 1 ? "customer" : "customers"} · {rupees(c.spent)} given{c.budget ? ` of ${rupees(c.budget)}` : ""} · {c.per_user_limit || 1} per customer
            </T>
            {c.starts_at || c.expires_at ? <T v="caption" color={colors.muted}>{c.starts_at ? `From ${c.starts_at}` : ""}{c.starts_at && c.expires_at ? " " : ""}{c.expires_at ? `Until ${c.expires_at}` : ""}</T> : null}
            <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
              <Button small variant="secondary" testID={`edit-${c.code}`} icon="pencil" title="Edit" onPress={() => edit(c)} />
              <Button small variant="secondary" testID={`uses-${c.code}`} title="Who used it" onPress={() => show(c.code)} />
              <Button small variant="outline" testID={`toggle-${c.code}`} title={c.active === false ? "Resume" : "Pause"} onPress={() => toggle(c)} />
            </View>
          </Card>
        );
      })}
      <Sheet visible={!!form} onClose={() => setForm(null)} title={form?.editing ? `Edit ${form.code}` : "New coupon"} testID="coupon-sheet">
        {form ? (
          <View style={{ gap: space.md }}>
            <Input label="Code (letters and numbers)" value={form.code} onChangeText={f("code")} autoCapitalize="characters" editable={!form.editing} testID="cp-code" />
            {form.editing ? <T v="caption" color={colors.muted}>The code itself cannot change. Changes apply to new orders; orders already placed keep the discount they got.</T> : null}
            <View style={{ flexDirection: "row", gap: space.sm }}>
              <Chip label="Flat ₹ off" selected={form.type === "flat"} onPress={() => f("type")("flat")} testID="cp-type-flat" />
              <Chip label="% off" selected={form.type === "percent"} onPress={() => f("type")("percent")} testID="cp-type-percent" />
            </View>
            {form.type === "flat" ? <Input label="Amount off (₹)" value={form.amount} onChangeText={f("amount")} keyboardType="numeric" testID="cp-amount" /> : (
              <View style={{ flexDirection: "row", gap: space.md }}>
                <View style={{ flex: 1 }}><Input label="Percent off" value={form.percent} onChangeText={f("percent")} keyboardType="numeric" testID="cp-percent" /></View>
                <View style={{ flex: 1 }}><Input label="Up to ₹ (optional)" value={form.max_discount} onChangeText={f("max_discount")} keyboardType="numeric" testID="cp-max" /></View>
              </View>
            )}
            <T v="label" color={colors.muted}>CONDITIONS (leave blank for none)</T>
            <View style={{ flexDirection: "row", gap: space.md }}>
              <View style={{ flex: 1 }}><Input label="Minimum order ₹" value={form.min_order} onChangeText={f("min_order")} keyboardType="numeric" testID="cp-min" /></View>
              <View style={{ flex: 1 }} />
            </View>
            <T v="caption" color={colors.muted}>The minimum is checked on the price of the laundry, before the coupon and before taxes and fees. Below it, the customer is told the code needs an order of at least this much.</T>
            <T v="caption" weight="bold" color={colors.muted}>Works only for (none selected = every service)</T>
            <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
              {Object.entries(SERVICE).map(([k, l]) => <Chip key={k} label={String(l)} selected={form.services.includes(k)} onPress={() => f("services")(form.services.includes(k) ? form.services.filter((x: string) => x !== k) : [...form.services, k])} testID={`cp-svc-${k}`} />)}
            </View>
            <T v="label" color={colors.muted}>LIMITS (leave blank for no limit)</T>
            <View style={{ flexDirection: "row", gap: space.md }}>
              <View style={{ flex: 1 }}><Input label="Total uses" value={form.usage_limit} onChangeText={f("usage_limit")} keyboardType="numeric" testID="cp-limit" /></View>
              <View style={{ flex: 1 }}><Input label="Uses per customer" value={form.per_user_limit} onChangeText={f("per_user_limit")} keyboardType="numeric" testID="cp-user-limit" /></View>
            </View>
            <View style={{ flexDirection: "row", gap: space.md }}>
              <View style={{ flex: 1 }}><Input label="Total budget ₹" value={form.budget} onChangeText={f("budget")} keyboardType="numeric" testID="cp-budget" /></View>
              <View style={{ flex: 1 }} />
            </View>
            <View style={{ flexDirection: "row", gap: space.md }}>
              <View style={{ flex: 1 }}><Input label="Starts (YYYY-MM-DD)" value={form.starts_at} onChangeText={f("starts_at")} placeholder="2026-12-15" testID="cp-start" /></View>
              <View style={{ flex: 1 }}><Input label="Ends (YYYY-MM-DD)" value={form.expires_at} onChangeText={f("expires_at")} placeholder="2026-12-31" testID="cp-end" /></View>
            </View>
            <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
              <Chip label="First order only" selected={form.first_order_only} onPress={() => f("first_order_only")(!form.first_order_only)} testID="cp-first" />
              <Chip label="Show code to customers" selected={form.public} onPress={() => f("public")(!form.public)} testID="cp-public" />
            </View>
            <Input label="Note for the team (optional)" value={form.note} onChangeText={f("note")} testID="cp-note" />
            <Button testID="cp-save" title={form.editing ? "Save changes" : "Add coupon"} disabled={!ok} onPress={form.editing ? save : create} />
          </View>
        ) : null}
      </Sheet>
      <Sheet visible={!!uses} onClose={() => setUses(null)} title={uses ? `${uses.code}: who used it` : ""} testID="uses-sheet">
        {uses ? (uses.rows.length ? uses.rows.map((u) => (
          <View key={u.id} style={{ paddingVertical: space.sm, borderBottomWidth: 1, borderBottomColor: colors.border }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T weight="bold">{u.order_no} · {u.customer_name}</T><T weight="bold" color={u.status === "used" ? colors.brandPrimary : colors.muted}>{rupees(u.discount)}</T></View>
            <T v="caption" color={colors.muted}>{u.customer_mobile} · {istTime(u.at)} · {u.status === "used" ? "Used" : "Order cancelled, given back"}</T>
          </View>
        )) : <T color={colors.muted}>Nobody has used this code yet.</T>) : null}
      </Sheet>
    </View>
  );
}
