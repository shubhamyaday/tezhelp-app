import React, { useState } from "react";
import { Image, Linking, Platform, Pressable, View } from "react-native";
import { BACKEND_URL, loadToken } from "@/src/api";

import { api } from "@/src/api";
import { Pill, Row2, SERVICE, SPEED, StatusPill, istTime, kgText, rupees, usePoll } from "@/src/laundry/kit";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Chip, Empty, ErrorView, Input, Loading, Sheet, T, toast } from "@/src/ui";

const post = (p: string, body: any = {}, method = "POST") => api(`/laundry/admin${p}`, { method, body });

function Stat({ label, value, tone }: { label: string; value: string | number; tone?: string }) {
  const { colors } = useTheme();
  return <Card style={{ flexGrow: 1, flexBasis: 140, gap: 2 }}><T v="caption" color={colors.muted}>{label}</T><T style={{ fontSize: 28, lineHeight: 34 }} weight="extrabold" color={tone}>{value}</T></Card>;
}

const ALERT_LABEL: Record<string, string> = { unaccepted: "Not accepted", late_risk: "Late risk", pro_offline: "Pro offline", sos: "SOS", low_rating: "Low rating", claim: "Claim", heavy_weight: "Weight +30%", payment_failed: "Payment failed" };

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
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
        {["", "booked", "assigned", "picked_up", "washing", "ready", "out_for_delivery", "delivered", "closed", "cancelled", "claim_open"].map((s) => <Chip key={s} label={s ? s.replace(/_/g, " ") : "All"} selected={status === s} onPress={() => setStatus(s)} />)}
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
        </Card>
      ))}
      <OrderSheet id={sel} onClose={() => { setSel(""); clear(); reload(); }} />
    </View>
  );
}

function OrderSheet({ id, onClose }: { id: string; onClose: () => void }) {
  const { colors } = useTheme();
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
          <Row2 k="Customer pays" v={rupees((o.final || o.quote).payable)} />
          <Row2 k="Pro earns" v={rupees(o.pro_earning || 0)} />
          <Row2 k="Pro" v={o.pro?.name || "Not assigned"} />
          <Row2 k="Address" v={`${o.flat}, ${o.address} · ${o.pincode}`} />
          {o.maps_url ? <Button small variant="outline" icon="map-pin" title="Open map location" onPress={() => Linking.openURL(o.maps_url)} /> : null}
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
          <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
            {p.status === "applied" ? <Button small testID={`approve-${p.name}`} title="Approve" disabled={p.kyc_docs.length < 3} onPress={() => act(p.id, { action: "approve" })} /> : null}
            {p.lat != null ? <Button small variant="outline" icon="map-pin" title="Home on map" onPress={() => Linking.openURL(`https://www.google.com/maps?q=${p.lat},${p.lng}`)} /> : null}
            {p.status === "active" ? <Button small variant="danger" title="Suspend" onPress={() => act(p.id, { action: "suspend" })} /> : null}
            {p.status === "suspended" ? <Button small title="Reinstate" onPress={() => act(p.id, { action: "reinstate" })} /> : null}
            {p.status === "active" ? <Button small variant="secondary" title={p.unlock?.iron ? "Iron unlocked" : "Unlock iron"} onPress={() => act(p.id, { action: "promote", unlock_iron: !p.unlock?.iron })} /> : null}
            {p.status === "active" ? <Button small variant="secondary" title={p.unlock?.express ? "Express unlocked" : "Unlock express"} onPress={() => act(p.id, { action: "promote", unlock_express: !p.unlock?.express })} /> : null}
            {p.status === "active" ? <Button small variant="secondary" title="Make Lead" onPress={() => act(p.id, { action: "promote", level: "Lead" })} /> : null}
          </View>
        </Card>
      ))}
    </View>
  );
}

// ---------------------------------------------------------------- A5 customers
export function CustomersSection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const [q, setQ] = useState("");
  const { data } = usePoll<any[]>(`/laundry/admin/customers?q=${encodeURIComponent(q)}`, [tick, q], 30);
  return (
    <View style={{ gap: space.md }}>
      <Input value={q} onChangeText={setQ} placeholder="Search name or mobile" />
      {!data ? <Loading /> : data.map((c) => <Card key={c.id} style={{ gap: 2 }}><T weight="bold">{c.name}</T><T color={colors.muted}>{c.mobile} · {c.pincode || "no address"}</T><T v="caption" color={colors.muted}>{c.orders} orders · credits {rupees(c.credits)}</T></Card>)}
      {data && !data.length ? <Empty icon="users" title="No customers" /> : null}
    </View>
  );
}

// ---------------------------------------------------------------- A6 areas (pincodes)
export function AreasSection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const { data } = usePoll<any>("/laundry/admin/areas", [tick], 30);
  if (!data) return <Loading />;
  return (
    <View style={{ gap: space.md }}>
      <T color={colors.muted}>A pincode is live when at least one approved Pro works there. Pincodes with a waitlist and no Pro are where to recruit next.</T>
      {!data.areas.length ? <Empty icon="map-pin" title="No pincodes yet" /> : null}
      {data.areas.map((a: any) => (
        <Card key={a.pincode} testID={`area-${a.pincode}`} style={{ gap: 4 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}><T weight="bold" style={{ fontSize: 18 }}>{a.pincode}</T><Pill text={a.pros ? "Live" : "No Pro yet"} color={a.pros ? "#2F7D5B" : "#B7791F"} /></View>
          <T color={colors.muted}>{a.pros} approved Pros ({a.pros_online} online) · {a.pending_pros} waiting for approval</T>
          <T v="caption" color={colors.muted}>{a.orders} orders · {a.waitlist} on the waitlist</T>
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
export function MoneySection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const { data, reload } = usePoll<any>("/laundry/admin/money", [tick], 20);
  if (!data) return <Loading />;
  const run = async () => { try { const r = await post("/payout-batch"); toast(`Paid ${r.paid} Pros, ${rupees(r.total)}`); reload(); } catch (e: any) { toast(e.message, "error"); } };
  return (
    <View style={{ gap: space.md }}>
      <Card tone={data.trial.balanced ? "sage" : undefined} style={{ gap: 4 }}>
        <T weight="bold" color={data.trial.balanced ? colors.success : colors.error}>{data.trial.balanced ? "Ledger balanced" : "LEDGER OUT OF BALANCE"}</T>
        <T color={colors.muted}>Debits {rupees(data.trial.debit)} · Credits {rupees(data.trial.credit)}</T>
      </Card>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
        {Object.entries(data.accounts).map(([a, v]: any) => <Stat key={a} label={a.replace(/_/g, " ")} value={rupees(v)} />)}
      </View>
      <T v="caption" color={colors.muted}>Each account shows credits minus debits. Gateway is negative because it is cash received; pro payable is what TezHelp owes Pros.</T>
      <Button testID="run-payout" title="Run daily payout now" onPress={run} />
      <T v="h2">Recent entries</T>
      {data.recent.map((e: any) => <T key={e.id} v="caption">{istTime(e.at)} · {e.kind} · {e.account} · {e.debit ? `Dr ${rupees(e.debit)}` : `Cr ${rupees(e.credit)}`}</T>)}
    </View>
  );
}

// ---------------------------------------------------------------- A9 prices
const SV: [string, string][] = [["wash_fold", "Wash + Fold"], ["wash_iron", "Wash + Iron"]];
export function PricesSection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const { data, reload } = usePoll<any>("/laundry/admin/config", [tick], 600);
  const [edit, setEdit] = useState<any>(null);
  const [code, setCode] = useState({ code: "", amount: "" });
  if (!data) return <Loading />;
  const p = edit || data.prices;
  const set = (sv: string, sp: string, who: string, v: string) => setEdit({ ...p, [sv]: { ...p[sv], [sp]: { ...p[sv][sp], [who]: Math.round(Number(v || 0) * 100) } } });
  const save = async () => { try { await post("/config", { prices: p }, "PUT"); setEdit(null); toast("Prices saved"); reload(); } catch (e: any) { toast(e.message, "error"); } };
  const addCoupon = async () => { try { await post("/config", { coupons: [...data.coupons, { code: code.code.toUpperCase(), amount: Math.round(Number(code.amount) * 100), first_order_only: false, active: true }] }, "PUT"); setCode({ code: "", amount: "" }); reload(); } catch (e: any) { toast(e.message, "error"); } };
  return (
    <View style={{ gap: space.md }}>
      <T color={colors.muted}>Prices are per kg of dry weight, in rupees. Changes apply to new orders only.</T>
      {SV.map(([sv, label]) => ["next_day", "express"].map((sp) => (
        <Card key={sv + sp} style={{ gap: space.sm }}>
          <T weight="bold">{label} · {sp === "next_day" ? "Next-day" : "Express"}</T>
          <View style={{ flexDirection: "row", gap: space.md }}>
            <View style={{ flex: 1 }}><Input label="Customer pays ₹/kg" keyboardType="numeric" value={String(p[sv][sp].customer / 100)} onChangeText={(v) => set(sv, sp, "customer", v)} testID={`price-${sv}-${sp}-customer`} /></View>
            <View style={{ flex: 1 }}><Input label="Pro earns ₹/kg" keyboardType="numeric" value={String(p[sv][sp].pro / 100)} onChangeText={(v) => set(sv, sp, "pro", v)} /></View>
          </View>
        </Card>
      )))}
      {edit ? <Button testID="save-prices" title="Save prices" onPress={save} /> : null}
      <T v="h2">Coupons</T>
      {data.coupons.map((c: any) => <Card key={c.code} style={{ padding: space.md }}><T weight="bold">{c.code} · {rupees(c.amount)} off{c.first_order_only ? " · first order only" : ""}</T></Card>)}
      <Card style={{ gap: space.sm }}>
        <Input label="New code" value={code.code} onChangeText={(v) => setCode({ ...code, code: v })} autoCapitalize="characters" />
        <Input label="Amount off (₹)" value={code.amount} onChangeText={(v) => setCode({ ...code, amount: v })} keyboardType="numeric" />
        <Button small title="Add coupon" disabled={!code.code || !Number(code.amount)} onPress={addCoupon} />
      </Card>
    </View>
  );
}
