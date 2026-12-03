import React, { useRef, useState } from "react";
import { Platform, ScrollView, View } from "react-native";

import { api, fmtDate, fmtDateTime } from "@/src/api";
import { Split, Table } from "@/src/admin/split";
import { space, useTheme } from "@/src/theme";
import { useWide } from "@/src/useWide";
import { Badge, Button, Card, Chip, Empty, ErrorView, Input, Loading, Row, T, toast } from "@/src/ui";
import { useLoad } from "./sections";

type P = { tick: number; go: (s: string) => void };
const rs = (n: any) => (n == null ? "—" : `${n < 0 ? "-" : ""}₹${Math.abs(Number(n)).toLocaleString("en-IN")}`);
const STATE: Record<string, string> = { upcoming: "Booked", in_progress: "In progress", awaiting_customer: "Awaiting customer", hold_refund: "On hold: refund", hold_redo: "Re-do window", due: "Due", paid: "Paid" };
const newKey = () => `pay-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

export function VendorLedger({ id, onChanged }: { id: string; onChanged: () => void }) {
  const { colors } = useTheme();
  const d = useLoad<any>(`/admin/vendor-payouts/vendor/${id}`, [id]);
  const key = useRef(newKey());
  const [ref, setRef] = useState("");
  const [method, setMethod] = useState("upi");
  const [busy, setBusy] = useState(false);
  const [adjAmt, setAdjAmt] = useState("");
  const [adjWhy, setAdjWhy] = useState("");
  if (d.error) return <ErrorView message={d.error} onRetry={d.load} />;
  if (!d.data) return <Loading />;
  const x = d.data;
  const pay = async () => {
    setBusy(true);
    try {
      const r = await api("/admin/vendor-payouts", { method: "POST", body: { vendor_id: id, reference: ref, method, idempotency_key: key.current } });
      toast(r.repeat ? "Already recorded" : `Recorded ${rs(r.amount_inr)} paid`); key.current = newKey(); setRef(""); d.load(); onChanged();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const adjust = async () => {
    try { await api("/admin/vendor-adjustments", { method: "POST", body: { vendor_id: id, amount_inr: Number(adjAmt), reason: adjWhy } }); toast("Adjustment added"); setAdjAmt(""); setAdjWhy(""); d.load(); onChanged(); }
    catch (e: any) { toast(e.message, "error"); }
  };
  const drop = async (aid: string) => { try { await api(`/admin/vendor-adjustments/${aid}`, { method: "DELETE" }); d.load(); onChanged(); } catch (e: any) { toast(e.message, "error"); } };
  const download = () => {
    if (Platform.OS !== "web") return;
    const url = URL.createObjectURL(new Blob([x.csv], { type: "text/csv" }));
    const a = document.createElement("a"); a.href = url; a.download = `payout-${x.vendor.business_name.replace(/\W+/g, "-")}.csv`; a.click(); URL.revokeObjectURL(url);
  };
  return (
    <ScrollView contentContainerStyle={{ padding: space.md, gap: space.md }} testID="payout-detail">
      <Card style={{ gap: 2 }}>
        <T v="h3">{x.vendor.business_name}</T>
        <T v="caption" color={colors.muted}>{x.vendor.mobile}{x.vendor.pan_no ? ` · PAN ${x.vendor.pan_no}` : ""}{x.vendor.gst_no ? ` · GST ${x.vendor.gst_no}` : ""}</T>
        <Row label="Due now" value={rs(x.due_inr)} />
        <Row label="Adjustments" value={rs(x.adjustments_inr)} />
        <Row label="To pay" value={rs(x.net_due_inr)} />
      </Card>
      {x.net_due_inr > 0 ? (
        <Card style={{ gap: space.sm }} testID="payout-form">
          <T v="h3">Record a payment</T>
          <T v="caption" color={colors.muted}>Pay the vendor by bank or UPI first, then record it here. This does not send any money.</T>
          <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>{["upi", "bank", "cash", "other"].map((m) => <Chip key={m} label={m.toUpperCase()} selected={method === m} onPress={() => setMethod(m)} />)}</View>
          <Input label="Reference (UTR / transaction id)" value={ref} onChangeText={setRef} maxLength={60} testID="payout-reference" />
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Button title={`Mark ${rs(x.net_due_inr)} paid`} disabled={ref.trim().length < 3} loading={busy} onPress={pay} style={{ flex: 1 }} testID="payout-mark-paid" />
            {Platform.OS === "web" ? <Button variant="outline" title="Download CSV" onPress={download} /> : null}
          </View>
        </Card>
      ) : <Card><T v="small" color={colors.muted}>Nothing to pay right now.</T></Card>}
      <Card style={{ gap: space.sm }}>
        <T v="h3">Jobs</T>
        {x.jobs.length ? x.jobs.map((j: any) => (
          <View key={j.lead_id} style={{ gap: 2 }}>
            <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}><T v="small" weight="semibold" style={{ flex: 1 }} numberOfLines={1}>{j.title}</T><T v="small" weight="semibold">{rs(j.amount_inr)}</T></View>
            <T v="caption" color={colors.muted}>{STATE[j.state] || j.state} · customer paid {rs(j.customer_paid_inr)}, quote {rs(j.quote_inr)}{j.ready_at ? ` · payable ${fmtDateTime(j.ready_at)}` : ""}</T>
          </View>
        )) : <T v="caption" color={colors.muted}>No paid jobs yet.</T>}
      </Card>
      <Card style={{ gap: space.sm }}>
        <T v="h3">Adjustments</T>
        {x.adjustments.map((a: any) => (
          <View key={a.id} style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <T v="small" style={{ flex: 1 }}>{rs(a.amount_inr)} · {a.reason}</T><Button small variant="ghost" title="Remove" onPress={() => drop(a.id)} />
          </View>
        ))}
        <Input label="Amount (negative to deduct)" value={adjAmt} onChangeText={(v: string) => setAdjAmt(v.replace(/[^\d.-]/g, ""))} keyboardType="numbers-and-punctuation" testID="adjust-amount" />
        <Input label="Reason" value={adjWhy} onChangeText={setAdjWhy} maxLength={200} testID="adjust-reason" />
        <Button small variant="secondary" title="Add adjustment" disabled={!Number(adjAmt) || adjWhy.trim().length < 5} onPress={adjust} style={{ alignSelf: "flex-start" }} />
      </Card>
      {x.history.length ? (
        <Card style={{ gap: 4 }}>
          <T v="h3">Payments made</T>
          {x.history.map((p: any) => <T key={p.id} v="small">{fmtDate(p.paid_at.slice(0, 10))} · {rs(p.amount_inr)} · {p.method.toUpperCase()} · {p.reference} · by {p.paid_by}</T>)}
        </Card>
      ) : null}
    </ScrollView>
  );
}

export function PayoutsSection({ tick }: P) {
  const { colors } = useTheme();
  const wide = useWide();
  const { data, error, load } = useLoad<any>("/admin/vendor-payouts", [tick]);
  const [sel, setSel] = useState<any>(null);
  if (error) return <ErrorView message={error} onRetry={load} />;
  if (!data) return <Loading />;
  const rows = data.vendors.map((v: any) => ({ ...v, id: v.vendor_id }));
  const table = rows.length ? (
    <Table rows={rows} selectedId={sel?.vendor_id} onSelect={setSel} edge={(r: any) => r.net_due_inr > 0}
      cols={[
        { key: "n", label: "Vendor", flex: 1.6, render: (r: any) => <View style={{ gap: 2 }}><T weight="semibold">{r.business_name}</T><T v="caption" color={colors.muted}>{r.mobile}</T></View> },
        { key: "d", label: "To pay", flex: 1, render: (r: any) => <T weight="semibold">{rs(r.net_due_inr)}</T> },
        { key: "j", label: "Jobs due", flex: 0.7, render: (r: any) => <T v="small">{r.due_jobs}</T> },
        { key: "h", label: "On hold", flex: 0.9, render: (r: any) => <T v="small">{rs(r.hold_inr)}</T> },
        { key: "u", label: "Coming", flex: 0.9, render: (r: any) => <T v="small">{rs(r.upcoming_inr)}</T> },
        { key: "p", label: "Paid so far", flex: 1, render: (r: any) => <T v="small">{rs(r.paid_inr)}</T> },
      ]} />
  ) : null;
  return (
    <View style={{ gap: space.md }}>
      <Card tone="sage" style={{ gap: 2 }}><T v="caption" color={colors.muted}>Owed to vendors right now</T><T v="h2" testID="payouts-total">{rs(data.total_due_inr)}</T></Card>
      <T v="caption" color={colors.muted}>Customers pay TezHelp the full price. Each vendor is owed their own quote once the job is confirmed and the 24 hour re-do window has passed. You pay them by bank or UPI, then record it here.</T>
      {!rows.length ? <Empty icon="wallet" title="No vendor earnings yet" text="Paid vendor jobs show up here." /> : wide ? (
        <Split list={table} detail={sel ? <VendorLedger key={sel.vendor_id} id={sel.vendor_id} onChanged={load} /> : null} onClose={() => setSel(null)} title={sel?.business_name || ""} />
      ) : sel ? (
        <View style={{ gap: space.sm }}><Button small variant="ghost" icon="chevron-left" title="All vendors" onPress={() => setSel(null)} style={{ alignSelf: "flex-start" }} /><VendorLedger id={sel.vendor_id} onChanged={load} /></View>
      ) : rows.map((r: any) => (
        <Card key={r.vendor_id} onPress={() => setSel(r)} style={{ gap: 2 }}>
          <View style={{ flexDirection: "row", gap: space.sm }}><T v="h3" style={{ flex: 1 }}>{r.business_name}</T><T weight="semibold">{rs(r.net_due_inr)}</T></View>
          <T v="caption" color={colors.muted}>{r.due_jobs} job(s) due · on hold {rs(r.hold_inr)} · paid {rs(r.paid_inr)}</T>
        </Card>
      ))}
    </View>
  );
}

// ------------------------------------------------------------------ SLA reports
const pc = (n: any) => (n == null ? "—" : `${n}%`);
const hr = (n: any) => (n == null ? "—" : `${n}h`);

function Mini({ label, value }: { label: string; value: string }) {
  const { colors } = useTheme();
  return <Card style={{ flex: 1, minWidth: 140, gap: 2 }}><T v="caption" color={colors.muted}>{label}</T><T v="h3">{value}</T></Card>;
}

function Watch({ items }: { items: string[] }) {
  return items?.length ? <View style={{ flexDirection: "row", gap: 4, flexWrap: "wrap" }}>{items.map((w) => <Badge key={w} label={w} status="paused" />)}</View> : <T v="caption">—</T>;
}

export function ReportsSection({ tick }: P) {
  const { colors } = useTheme();
  const wide = useWide();
  const [days, setDays] = useState(30);
  const { data, error, load } = useLoad<any>(`/admin/reports/sla?days=${days}`, [tick, days]);
  if (error) return <ErrorView message={error} onRetry={load} />;
  if (!data) return <Loading />;
  const c = data.cases, a = data.agent;
  const vcols = [
    { key: "n", label: "Vendor", flex: 1.4, render: (r: any) => <T weight="semibold">{r.business_name}</T> },
    { key: "r", label: "Requests", flex: 0.7, render: (r: any) => <T v="small">{r.requests}</T> },
    { key: "q", label: "Quoted", flex: 0.7, render: (r: any) => <T v="small">{pc(r.quote_rate)}</T> },
    { key: "m", label: "Quote time", flex: 0.8, render: (r: any) => <T v="small">{hr(r.median_quote_hours)}</T> },
    { key: "w", label: "Won", flex: 0.6, render: (r: any) => <T v="small">{pc(r.win_rate)}</T> },
    { key: "c", label: "Completed", flex: 0.8, render: (r: any) => <T v="small">{pc(r.completion_rate)}</T> },
    { key: "o", label: "On time", flex: 0.7, render: (r: any) => <T v="small">{pc(r.on_time_rate)}</T> },
    { key: "d", label: "Re-dos", flex: 0.6, render: (r: any) => <T v="small">{pc(r.redo_rate)}</T> },
    { key: "s", label: "Rating", flex: 0.6, render: (r: any) => <T v="small">{r.avg_rating ?? "—"}</T> },
    { key: "x", label: "Watch", flex: 1.6, render: (r: any) => <Watch items={r.watch} /> },
  ];
  const pcols = [
    { key: "n", label: "Partner", flex: 1.4, render: (r: any) => <T weight="semibold">{r.name}</T> },
    { key: "j", label: "Jobs", flex: 0.6, render: (r: any) => <T v="small">{r.jobs}</T> },
    { key: "a", label: "Accepts in", flex: 0.8, render: (r: any) => <T v="small">{r.median_acceptance_minutes == null ? "—" : `${r.median_acceptance_minutes} min`}</T> },
    { key: "o", label: "On time", flex: 0.7, render: (r: any) => <T v="small">{pc(r.on_time_rate)}</T> },
    { key: "d", label: "Declined", flex: 0.7, render: (r: any) => <T v="small">{r.declined}</T> },
    { key: "x", label: "Watch", flex: 1.6, render: (r: any) => <Watch items={r.watch} /> },
  ];
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", gap: space.sm }}>{[7, 30, 90].map((d) => <Chip key={d} label={`Last ${d} days`} selected={days === d} onPress={() => setDays(d)} testID={`report-days-${d}`} />)}</View>
      <T v="caption" color={colors.muted}>A dash means there is nothing to measure yet. "Watch" is a prompt to have a conversation, not an automatic penalty.</T>
      <T v="h3">How fast cases move</T>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Mini label="Cases sent to vendors" value={String(c.cases)} />
        <Mini label="Median time to first quote" value={hr(c.median_hours_to_first_quote)} />
        <Mini label="Quoted within 6 hours" value={pc(c.quoted_within_6h_pct)} />
        <Mini label="Median time to booking" value={hr(c.median_hours_to_booking)} />
        <Mini label="Delay flags" value={String(c.delay_flags)} />
      </View>
      <T v="h3">Vendors</T>
      {data.vendors.length ? (wide ? <Table rows={data.vendors.map((v: any) => ({ ...v, id: v.vendor_id }))} cols={vcols} onSelect={() => {}} edge={(r: any) => r.watch.length > 0} /> : data.vendors.map((v: any) => (
        <Card key={v.vendor_id} style={{ gap: 2 }}><T weight="semibold">{v.business_name}</T>
          <T v="caption" color={colors.muted}>{v.requests} requests · quoted {pc(v.quote_rate)} in {hr(v.median_quote_hours)} · completed {pc(v.completion_rate)} · on time {pc(v.on_time_rate)} · rating {v.avg_rating ?? "—"}</T><Watch items={v.watch} /></Card>
      ))) : <Empty icon="chart-bar" title="No vendor activity" text="Nothing was sent to vendors in this period." />}
      <T v="h3">Our partners</T>
      {data.partners.length ? (wide ? <Table rows={data.partners.map((p: any) => ({ ...p, id: p.partner_id }))} cols={pcols} onSelect={() => {}} edge={(r: any) => r.watch.length > 0} /> : data.partners.map((p: any) => (
        <Card key={p.partner_id} style={{ gap: 2 }}><T weight="semibold">{p.name}</T>
          <T v="caption" color={colors.muted}>{p.jobs} jobs · accepts in {p.median_acceptance_minutes ?? "—"} min · on time {pc(p.on_time_rate)} · declined {p.declined}</T><Watch items={p.watch} /></Card>
      ))) : <Empty icon="users" title="No partner jobs" text="No assigned bookings in this period." />}
      <T v="h3">Tez agent</T>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Mini label="Suggestions made" value={String(a.drafts)} />
        <Mini label="Approved by people" value={String(a.approved_by_people)} />
        <Mini label="Done automatically" value={String(a.automatic)} />
        <Mini label="Dismissed" value={String(a.rejected)} />
        <Mini label="Approval rate" value={pc(a.approval_rate)} />
        <Mini label="Median time to decide" value={a.median_minutes_to_decide == null ? "—" : `${a.median_minutes_to_decide} min`} />
      </View>
    </View>
  );
}
