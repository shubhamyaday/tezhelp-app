import React, { useState } from "react";
import { View } from "react-native";

import { api } from "@/src/api";
import { Pill, SERVICE, SPEED, istTime, kgText, rupees, usePoll } from "@/src/laundry/kit";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Chip, Empty, ErrorView, Input, Loading, T, toast } from "@/src/ui";

const PERIODS: [string, number][] = [["Today", 1], ["7 days", 7], ["30 days", 30], ["90 days", 90], ["All time", 0]];
const COST = "#B7791F";

function Periods({ days, set }: { days: number; set: (d: number) => void }) {
  return <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>{PERIODS.map(([l, d]) => <Chip key={d} label={l} selected={days === d} onPress={() => set(d)} testID={`period-${d}`} />)}</View>;
}

const pctChange = (cur: number, prev: number) => (prev ? Math.round(((cur - prev) * 100) / prev) : null);

/** Change against the period before. `lowerIsBetter` flips the colour for things like cancellations. */
function Delta({ cur, prev, lowerIsBetter }: { cur: number; prev?: number | null; lowerIsBetter?: boolean }) {
  const { colors } = useTheme();
  if (prev == null) return null;
  const c = pctChange(cur, prev);
  if (c === null) return <T v="caption" color={colors.muted}>{cur ? "New" : "No change"}</T>;
  if (c === 0) return <T v="caption" color={colors.muted}>No change</T>;
  const good = lowerIsBetter ? c < 0 : c > 0;
  return <T v="caption" weight="bold" color={good ? colors.success : colors.error}>{c > 0 ? "▲" : "▼"} {Math.abs(c)}% vs before</T>;
}

function Kpi({ label, value, sub, delta, tone, testID }: { label: string; value: string; sub?: string; delta?: React.ReactNode; tone?: string; testID?: string }) {
  const { colors } = useTheme();
  return (
    <Card testID={testID} style={{ flexGrow: 1, flexBasis: 170, gap: 2 }}>
      <T v="caption" color={colors.muted}>{label}</T>
      <T style={{ fontSize: 26, lineHeight: 32 }} weight="extrabold" color={tone}>{value}</T>
      {delta}
      {sub ? <T v="caption" color={colors.muted}>{sub}</T> : null}
    </Card>
  );
}

const Grid = ({ children }: { children: React.ReactNode }) => <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>{children}</View>;

/** Stacked daily bars drawn with plain views, so they work on web and phone. `parts` are bottom to top. */
function Bars({ rows, parts, height = 150 }: { rows: any[]; parts: { key: string; color: string; label: string }[]; height?: number }) {
  const { colors } = useTheme();
  const max = Math.max(1, ...rows.map((r) => parts.reduce((a, p) => a + (r[p.key] || 0), 0)));
  const dense = rows.length > 45;
  return (
    <View style={{ gap: space.sm }}>
      <View style={{ flexDirection: "row", alignItems: "flex-end", height, gap: dense ? 1 : rows.length > 20 ? 2 : 4 }}>
        {rows.map((r) => (
          <View key={r.date || r.key} style={{ flex: 1, justifyContent: "flex-end", height: "100%" }}>
            {parts.slice().reverse().map((p) => {
              const v = r[p.key] || 0;
              return v ? <View key={p.key} style={{ height: Math.max(2, (v / max) * (height - 4)), backgroundColor: p.color, borderTopLeftRadius: 2, borderTopRightRadius: 2 }} /> : null;
            })}
          </View>
        ))}
      </View>
      {rows.length > 1 ? <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T v="caption" color={colors.muted}>{rows[0].date || rows[0].key}</T><T v="caption" color={colors.muted}>{rows[rows.length - 1].date || rows[rows.length - 1].key}</T></View> : null}
      <View style={{ flexDirection: "row", gap: space.lg, flexWrap: "wrap" }}>
        {parts.map((p) => <View key={p.key} style={{ flexDirection: "row", alignItems: "center", gap: 6 }}><View style={{ width: 12, height: 12, borderRadius: 3, backgroundColor: p.color }} /><T v="caption" color={colors.muted}>{p.label}</T></View>)}
      </View>
    </View>
  );
}

/** A horizontal split of 100%, for "of every ₹100 billed". */
function Split({ a, b, aLabel, bLabel, aColor, bColor }: { a: number; b: number; aLabel: string; bLabel: string; aColor: string; bColor: string }) {
  const { colors } = useTheme();
  const t = Math.max(1, a + b);
  const pa = Math.round((a * 1000) / t) / 10;
  return (
    <View style={{ gap: space.sm }}>
      <View style={{ flexDirection: "row", height: 22, borderRadius: 11, overflow: "hidden", backgroundColor: colors.border }}>
        <View style={{ flex: a, backgroundColor: aColor }} /><View style={{ flex: b, backgroundColor: bColor }} />
      </View>
      <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
        <T weight="bold" color={aColor}>{aLabel} {pa}%</T><T weight="bold" color={bColor}>{bLabel} {Math.round((100 - pa) * 10) / 10}%</T>
      </View>
    </View>
  );
}

function Line({ label, value, bold, tone, indent, note }: { label: string; value: string; bold?: boolean; tone?: string; indent?: boolean; note?: string }) {
  const { colors } = useTheme();
  return (
    <View style={{ paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: colors.border, flexDirection: "row", justifyContent: "space-between", gap: space.md, paddingLeft: indent ? space.md : 0 }}>
      <View style={{ flex: 1 }}><T weight={bold ? "extrabold" : "medium"} color={tone}>{label}</T>{note ? <T v="caption" color={colors.muted}>{note}</T> : null}</View>
      <T weight={bold ? "extrabold" : "bold"} color={tone}>{value}</T>
    </View>
  );
}

function Table({ head, rows }: { head: string[]; rows: (string | React.ReactNode)[][] }) {
  const { colors } = useTheme();
  const cell = (c: any, i: number, h = false) => <View key={i} style={{ flex: i === 0 ? 1.6 : 1, minWidth: 0 }}>{typeof c === "string" ? <T v="caption" weight={h || i === 0 ? "bold" : "medium"} color={h ? colors.muted : undefined} style={{ textAlign: i === 0 ? "left" : "right" }}>{c}</T> : c}</View>;
  return (
    <Card style={{ padding: space.md, gap: 0 }}>
      <View style={{ flexDirection: "row", gap: space.sm, paddingBottom: 6, borderBottomWidth: 1, borderBottomColor: colors.border }}>{head.map((h, i) => cell(h, i, true))}</View>
      {rows.length ? rows.map((r, n) => <View key={n} style={{ flexDirection: "row", gap: space.sm, paddingVertical: 8, borderBottomWidth: n === rows.length - 1 ? 0 : 1, borderBottomColor: colors.border }}>{r.map((c, i) => cell(c, i))}</View>) : <T color={colors.muted} style={{ paddingTop: 8 }}>Nothing yet for this period.</T>}
    </Card>
  );
}

const svcName = (k: string) => { const [s, p] = k.split("|"); return `${(SERVICE as any)[s] || s} · ${(SPEED as any)[p] || p}`; };

const pct = (n: number) => `${Math.round(n * 100) / 100}%`;
const share = (part: number, whole: number) => (whole > 0 ? Math.round((part * 10000) / whole) / 100 : 0);

/** Where every rupee a customer paid goes: the government (GST), the Pros, and TezHelp (commission + Trust & Safety Fee). */
function WhereItGoes({ t }: { t: any }) {
  const { colors } = useTheme();
  const total = t.customers_paid, gst = t.gst_billed, pro = t.pro_share, tez = t.tezhelp_kept;
  const rows: [string, number, string, string][] = [
    ["TezHelp", tez, colors.brandPrimary, "Commission + Trust & Safety Fees, after coupons"],
    ["Pros", pro, colors.success, "Exactly the share you declared, per service"],
    ["GST to the government", gst, COST, "Not TezHelp's money"],
  ];
  return (
    <Card style={{ gap: space.md }} testID="where-it-goes">
      <View><T v="h3">Where customers' money goes</T><T v="caption" color={colors.muted}>Customers paid {rupees(total)} on {t.orders} delivered {t.orders === 1 ? "order" : "orders"}</T></View>
      <View style={{ flexDirection: "row", height: 22, borderRadius: 11, overflow: "hidden", backgroundColor: colors.border }}>
        {rows.map(([l, v, c]) => (v > 0 ? <View key={l} style={{ flex: v, backgroundColor: c }} /> : null))}
      </View>
      {rows.map(([l, v, c, note]) => (
        <View key={l} style={{ flexDirection: "row", alignItems: "center", gap: space.md, flexWrap: "wrap" }}>
          <View style={{ width: 12, height: 12, borderRadius: 3, backgroundColor: c }} />
          <View style={{ flex: 1, minWidth: 140 }}><T weight="bold">{l}</T><T v="caption" color={colors.muted}>{note}</T></View>
          <View style={{ alignItems: "flex-end" }}><T weight="extrabold" color={c}>{rupees(v)}</T><T v="caption" color={colors.muted}>{pct(share(v, total))} of what was paid</T></View>
        </View>
      ))}
    </Card>
  );
}

/** What TezHelp spends to win customers: coupon discounts, credits handed out, and discounts already promised on orders in progress. `full` adds the per-coupon table. */
function DiscountSpend({ d, full }: { d: any; full?: boolean }) {
  const { colors } = useTheme();
  const hot = d.pct_of_sales >= 15;                                                  // a lot of every sale is being given back
  return (
    <Card style={{ gap: space.md }} testID="discount-spend">
      <View>
        <T v="h3">Discount spend</T>
        <T v="caption" color={colors.muted}>Money TezHelp gives up to win orders. It comes out of TezHelp's share; Pros are always paid their full declared share.</T>
      </View>
      <View style={{ backgroundColor: hot ? colors.errorSoft : colors.sunSoft, borderRadius: radius.lg, padding: space.lg }}>
        <T v="caption" weight="bold" color={hot ? colors.error : colors.sunInk}>Given away in this period</T>
        <T style={{ fontSize: 30, lineHeight: 36 }} weight="extrabold" color={hot ? colors.error : colors.sunInk} testID="discount-total">{rupees(d.total)}</T>
        <T v="caption" color={hot ? colors.error : colors.sunInk}>{pct(d.total_pct_of_sales)} of sales · coupons {rupees(d.discounts)} + credits {rupees(d.credits)}</T>
      </View>
      <View>
        <Line label="Coupon discounts on delivered orders" value={rupees(d.discounts)} note={`${d.orders_with_discount} of ${d.orders} orders · ${pct(d.pct_of_sales)} of sales`} />
        <Line label="Average discount per order" value={rupees(d.per_order)} />
        <Line label="Share of TezHelp's commission it eats up" value={pct(d.of_commission_pct)} tone={d.of_commission_pct >= 50 ? colors.error : undefined} />
        <Line label="Credits given (late, referral, goodwill)" value={rupees(d.credits)} note={`late ${rupees(d.credit_kinds.late)} · referral ${rupees(d.credit_kinds.referral)} · goodwill ${rupees(d.credit_kinds.goodwill)}`} />
        <Line label="Already promised on orders in progress" value={rupees(d.committed)} bold note={`${d.committed_orders} ${d.committed_orders === 1 ? "order" : "orders"}, lands on the books when delivered`} />
      </View>
      {full ? (
        d.by_coupon.length ? (
          <>
            <T weight="bold">By coupon</T>
            <Table head={["Coupon", "Orders", "Given", "% of sales"]} rows={d.by_coupon.map((r: any) => [r.code, String(r.orders), rupees(r.spent), pct(r.pct_of_sales)])} />
          </>
        ) : <T color={colors.muted}>No coupon has been used on a delivered order in this period.</T>
      ) : null}
    </Card>
  );
}

// ---------------------------------------------------------------- overview
export function OverviewSection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const [days, setDays] = useState(7);
  const rev = usePoll<any>(`/laundry/admin/revenue?days=${days}`, [tick, days], 30);
  const an = usePoll<any>(`/laundry/admin/analytics?days=${days}`, [tick, days], 30);
  const live = usePoll<any>("/laundry/admin/overview", [tick], 15);
  if (!rev.data || !an.data) return rev.error || an.error ? <ErrorView message={(rev.error || an.error) as string} onRetry={() => { rev.reload(); an.reload(); }} /> : <Loading />;
  const t = rev.data.totals, p = rev.data.previous, a = an.data, g = rev.data.gst;
  const k = live.data?.kpis;
  return (
    <View style={{ gap: space.lg }}>
      <Periods days={days} set={setDays} />
      {k ? (
        <Grid>
          <Kpi label="Waiting for a Pro" value={String(k.unassigned)} tone={k.unassigned ? colors.error : undefined} testID="kpi-unassigned" />
          <Kpi label="Late risk" value={String(k.late_risk)} tone={k.late_risk ? colors.error : undefined} />
          <Kpi label="Open claims" value={String(k.open_claims)} tone={k.open_claims ? COST : undefined} />
          <Kpi label="Pros to approve" value={String(k.pros_pending)} tone={k.pros_pending ? COST : undefined} />
          <Kpi label="Pros online now" value={String(k.pros_online)} />
        </Grid>
      ) : null}

      <T v="h2">Money</T>
      <Grid>
        <Kpi testID="ov-orders" label="Orders delivered" value={String(a.orders.delivered)} sub={`${a.orders.created} booked · average ${rupees(t.avg_order)}`} delta={p ? <Delta cur={t.orders} prev={p.orders} /> : null} />
        <Kpi testID="ov-paid" label="Customers paid" value={rupees(t.customers_paid)} sub="Everything, GST included" delta={<Delta cur={t.customers_paid} prev={p?.customers_paid} />} />
        <Kpi testID="ov-net" label="TezHelp revenue" value={rupees(t.tezhelp_net)} tone={t.tezhelp_net < 0 ? colors.error : colors.brandPrimary} delta={<Delta cur={t.tezhelp_net} prev={p?.tezhelp_net} />} sub={`After offers, refunds and claims · ${t.net_margin}% of sales`} />
        <Kpi label="Pros' share" value={rupees(t.pro_share)} tone={colors.success} delta={<Delta cur={t.pro_share} prev={p?.pro_share} />} sub={`${pct(share(t.pro_share, t.billed))} of sales · plus ${rupees(t.tips)} tips`} />
        <Kpi testID="ov-fees" label="Trust & Safety Fees" value={rupees(t.trust_fees)} tone={colors.brandPrimary} sub="All TezHelp revenue" />
        <Kpi testID="ov-discounts" label="Discount spend" value={rupees(rev.data.discount_spend.total)} tone={rev.data.discount_spend.total ? COST : undefined} sub={`${pct(rev.data.discount_spend.total_pct_of_sales)} of sales · ${rupees(rev.data.discount_spend.committed)} promised`} />
        <Kpi testID="ov-gst" label="GST still to pay" value={rupees(g.to_pay)} tone={g.to_pay ? COST : undefined} sub={`${rupees(t.gst_collected)} collected in this period`} />
      </Grid>
      <WhereItGoes t={t} />
      <DiscountSpend d={rev.data.discount_spend} />
      <Card style={{ gap: space.md }}>
        <T v="h3">Daily sales</T>
        <Bars rows={rev.data.by_day} parts={[{ key: "pro_share", color: colors.success, label: "Pros' share" }, { key: "tezhelp", color: colors.brandPrimary, label: "TezHelp's share" }]} />
      </Card>
      <Grid>
        <Kpi label="Owed to Pros right now" value={rupees(rev.data.owed_to_pros)} tone={COST} sub="Earned, not yet paid out" />
        <Kpi label="Held in customer wallets" value={rupees(rev.data.wallet_balances)} tone={COST} sub="Topped up, not yet spent" />
      </Grid>

      <T v="h2">Service quality</T>
      <Grid>
        <Kpi label="On time" value={a.quality.on_time_rate == null ? "n/a" : `${a.quality.on_time_rate}%`} sub={`${a.quality.late} late`} />
        <Kpi label="Average rating" value={a.quality.avg_rating == null ? "n/a" : `${a.quality.avg_rating} ★`} sub={`${a.quality.ratings} ${a.quality.ratings === 1 ? "rating" : "ratings"}`} />
        <Kpi label="Customers ordering" value={String(a.customers.ordering)} sub={`${a.customers.new_buyers} new · ${a.customers.repeat} repeat`} />
        <Kpi label="Cancelled" value={`${a.orders.cancel_rate}%`} sub={`${a.orders.cancelled} orders`} />
      </Grid>
      <T v="h2">Top areas</T>
      <Table head={["Pincode", "Orders", "Pros", "Waitlist"]} rows={a.areas.slice(0, 6).map((r: any) => [r.pincode, String(r.orders), String(r.pros), String(r.waitlist)])} />
    </View>
  );
}

// ---------------------------------------------------------------- GST
function GstCard({ data, reload }: { data: any; reload: () => void }) {
  const { colors } = useTheme();
  const g = data.gst, t = data.totals;
  const [amt, setAmt] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const pay = async () => {
    const paise = Math.round(Number(amt) * 100);
    if (!(paise >= 100)) return toast("Enter the amount you paid, in rupees", "error");
    if (paise > g.to_pay) return toast(`That is more than the GST still to pay (${rupees(g.to_pay)})`, "error");
    setBusy(true);
    try { await api("/laundry/admin/gst-payments", { method: "POST", body: { amount: paise, note } }); setAmt(""); setNote(""); toast("GST payment recorded"); reload(); }
    catch (e: any) { toast(e.message, "error"); }
    setBusy(false);
  };
  return (
    <Card style={{ gap: space.md }} testID="gst-card">
      <View><T v="h3">GST</T><T v="caption" color={colors.muted}>Collected from customers on top of the price. It is the government's money, not TezHelp revenue.</T></View>
      <View style={{ backgroundColor: colors.sunSoft, borderRadius: radius.lg, padding: space.lg }}>
        <T v="caption" weight="bold" color={colors.sunInk}>Still to pay the government</T>
        <T style={{ fontSize: 30, lineHeight: 36 }} weight="extrabold" color={colors.sunInk} testID="gst-to-pay">{rupees(g.to_pay)}</T>
        <T v="caption" color={colors.sunInk}>All GST collected so far, less what you have recorded as paid</T>
      </View>
      <View>
        <Line label="GST collected in this period" value={rupees(t.gst_collected)} />
        <Line label="GST paid in this period" value={rupees(t.gst_paid)} />
      </View>
      {g.months.length ? (
        <>
          <T weight="bold">By month</T>
          <Table head={["Month", "Collected", "Paid"]} rows={g.months.map((m: any) => [m.month, rupees(m.collected), rupees(m.paid)])} />
        </>
      ) : null}
      <T weight="bold">Record a GST payment</T>
      <T v="caption" color={colors.muted}>After you pay on the GST portal, enter the amount so this number goes down.</T>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", alignItems: "flex-end" }}>
        <View style={{ width: 140 }}><Input keyboardType="numeric" placeholder="Amount (₹)" value={amt} onChangeText={setAmt} testID="gst-amount" /></View>
        <View style={{ flex: 1, minWidth: 160 }}><Input placeholder="Note, e.g. November return" value={note} onChangeText={setNote} testID="gst-note" /></View>
        <Button small title="Record" onPress={pay} disabled={busy || !g.to_pay} testID="gst-record" />
      </View>
      {g.payments.length ? (
        <>
          <T weight="bold">Payments recorded</T>
          {g.payments.map((x: any) => <Line key={x.id} label={x.note || "GST payment"} note={istTime(x.at)} value={rupees(x.amount)} />)}
        </>
      ) : null}
    </Card>
  );
}

// ---------------------------------------------------------------- revenue
export function RevenueSection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const [days, setDays] = useState(30);
  const { data, error, reload } = usePoll<any>(`/laundry/admin/revenue?days=${days}`, [tick, days], 30);
  if (!data) return error ? <ErrorView message={error} onRetry={reload} /> : <Loading />;
  const t = data.totals;
  return (
    <View style={{ gap: space.lg }}>
      <Periods days={days} set={setDays} />
      <Grid>
        <Kpi label="Customers paid" value={rupees(t.customers_paid)} sub={`${t.orders} delivered ${t.orders === 1 ? "order" : "orders"} · GST included`} delta={<Delta cur={t.customers_paid} prev={data.previous?.customers_paid} />} testID="rev-paid" />
        <Kpi label="TezHelp revenue" value={rupees(t.tezhelp_net)} tone={t.tezhelp_net < 0 ? colors.error : colors.brandPrimary} sub={`After offers, refunds and claims · ${t.net_margin}%`} delta={<Delta cur={t.tezhelp_net} prev={data.previous?.tezhelp_net} />} testID="rev-net" />
        <Kpi label="Pros' share" value={rupees(t.pro_share)} tone={colors.success} sub={`${pct(share(t.pro_share, t.billed))} of sales`} testID="rev-pro" />
        <Kpi label="Discount spend" value={rupees(data.discount_spend.total)} tone={data.discount_spend.total ? COST : undefined} sub={`${pct(data.discount_spend.total_pct_of_sales)} of sales`} testID="rev-discounts" />
        <Kpi label="GST to pay" value={rupees(data.gst.to_pay)} tone={data.gst.to_pay ? COST : undefined} sub="Still owed to the government" testID="rev-gst" />
      </Grid>

      <WhereItGoes t={t} />

      <Card style={{ gap: 0 }} testID="rev-waterfall">
        <T v="h3" style={{ marginBottom: 6 }}>TezHelp's revenue, line by line</T>
        <Line label="Sales billed (price of the service, before GST)" value={rupees(t.billed)} bold />
        <Line indent label="Paid to Pros for the work" value={`− ${rupees(t.pro_share)}`} tone={colors.success} note={`${pct(share(t.pro_share, t.billed))} of sales`} />
        <Line label="TezHelp's commission" value={rupees(t.tezhelp_commission)} bold tone={colors.brandPrimary} note={`${t.take_rate}% of sales`} />
        <Line indent label="Plus Trust & Safety Fees" value={`+ ${rupees(t.trust_fees)}`} tone={colors.success} note="Flat fee per completed order, all TezHelp's" />
        <Line indent label="Coupon discounts" value={`− ${rupees(t.discounts)}`} tone={COST} />
        <Line label="Kept from customers' payments" value={rupees(t.tezhelp_kept)} bold tone={colors.brandPrimary} />
        <Line indent label="Credits given (late, referral, goodwill)" value={`− ${rupees(t.credits_given)}`} tone={COST} />
        <Line indent label="Refunds" value={`− ${rupees(t.refunds)}`} tone={COST} />
        <Line indent label="Claims paid" value={`− ${rupees(t.claims)}`} tone={COST} />
        <Line label="TezHelp net revenue" value={rupees(t.tezhelp_net)} bold tone={t.tezhelp_net < 0 ? colors.error : colors.brandPrimary} />
      </Card>

      <DiscountSpend d={data.discount_spend} full />

      <GstCard data={data} reload={reload} />

      <T v="h2">The split you declared</T>
      <T color={colors.muted}>What the customer pays per kg and how it is shared. The Pro's share is exactly this percentage of every order, to the paisa. Change it in Prices.</T>
      <Table head={["Service", "Customer pays", "Pro gets", "TezHelp keeps"]} rows={data.declared.map((r: any) => [svcName(r.key), `${rupees(r.customer)}/kg`, `${pct(r.pro_pct)} · ${rupees(r.pro_rate)}/kg`, `${pct(r.tezhelp_pct)} · ${rupees(r.tezhelp_rate)}/kg`])} />

      <Grid>
        <Kpi label="Money received (Razorpay)" value={rupees(t.money_received)} sub="Wallet top-ups paid online" />
        <Kpi label="Held in customer wallets" value={rupees(data.wallet_balances)} tone={COST} sub="Owed back to customers: topped up, not spent" />
        <Kpi label="Owed to Pros right now" value={rupees(data.owed_to_pros)} tone={COST} sub="Earned, not yet paid out" />
        <Kpi label="Tips" value={rupees(t.tips)} tone={colors.success} sub="100% goes to Pros, not TezHelp revenue" />
      </Grid>

      <Card style={{ gap: space.md }}>
        <T v="h3">Daily sales split</T>
        <Bars rows={data.by_day} parts={[{ key: "pro_share", color: colors.success, label: "Pros' share" }, { key: "tezhelp", color: colors.brandPrimary, label: "TezHelp's share" }]} />
      </Card>

      <T v="h2">By service</T>
      <Table head={["Service", "Orders", "Sales", "TezHelp", "Pros"]} rows={data.by_service.map((r: any) => [svcName(r.key), String(r.orders), rupees(r.billed), `${rupees(r.tezhelp)} (${r.take_rate}%)`, `${rupees(r.pro_share)} (${pct(r.pro_pct)})`])} />
      <T v="h2">By area</T>
      <Table head={["Pincode", "Orders", "Sales", "TezHelp", "Pros"]} rows={data.by_pincode.map((r: any) => [r.key, String(r.orders), rupees(r.billed), rupees(r.tezhelp), rupees(r.pro_share)])} />
      <T v="h2">Top earning Pros</T>
      <Table head={["Pro", "Jobs", "Washed", "Earned", "TezHelp"]} rows={data.top_pros.map((r: any) => [r.name, String(r.orders), `${r.kg} kg`, rupees(r.pro_share), rupees(r.tezhelp)])} />
    </View>
  );
}

// ---------------------------------------------------------------- analytics
export function AnalyticsSection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const [days, setDays] = useState(30);
  const { data, error, reload } = usePoll<any>(`/laundry/admin/analytics?days=${days}`, [tick, days], 30);
  if (!data) return error ? <ErrorView message={error} onRetry={reload} /> : <Loading />;
  const o = data.orders, q = data.quality, c = data.customers, p = data.pros;
  const maxWd = Math.max(1, ...data.weekdays.map((w: any) => w.orders));
  return (
    <View style={{ gap: space.lg }}>
      <Periods days={days} set={setDays} />
      <T v="h2">Orders</T>
      <Grid>
        <Kpi testID="an-created" label="Orders booked" value={String(o.created)} sub={`${o.open_now} open right now`} />
        <Kpi label="Delivered" value={String(o.delivered)} />
        <Kpi label="Cancelled" value={`${o.cancel_rate}%`} sub={`${o.cancelled} orders`} tone={o.cancel_rate > 15 ? colors.error : undefined} />
        <Kpi label="Time to find a Pro" value={q.avg_assign_minutes == null ? "n/a" : `${q.avg_assign_minutes} min`} sub="From booking to a Pro accepting" />
      </Grid>
      <Card style={{ gap: space.md }}>
        <T v="h3">Deliveries and cancellations per day</T>
        <Bars rows={data.series} parts={[{ key: "delivered", color: colors.success, label: "Delivered" }, { key: "cancelled", color: colors.error, label: "Cancelled" }]} />
      </Card>

      <T v="h2">Quality</T>
      <Grid>
        <Kpi label="Delivered on time" value={q.on_time_rate == null ? "n/a" : `${q.on_time_rate}%`} sub={`${q.late} late`} tone={q.on_time_rate != null && q.on_time_rate < 90 ? colors.error : colors.success} />
        <Kpi label="Average rating" value={q.avg_rating == null ? "n/a" : `${q.avg_rating} ★`} sub={`${q.ratings} ${q.ratings === 1 ? "rating" : "ratings"} · ${q.low_ratings} low`} />
        <Kpi label="Claims" value={String(q.claims)} sub={`${q.claims_per_100} per 100 deliveries`} tone={q.claims ? COST : undefined} />
      </Grid>

      <T v="h2">Customers</T>
      <Grid>
        <Kpi label="New sign-ups" value={String(c.signups)} />
        <Kpi label="Customers ordering" value={String(c.ordering)} sub={`${c.new_buyers} placed their first order`} />
        <Kpi label="Came back for more" value={`${c.repeat_rate}%`} sub={`${c.repeat} repeat customers`} />
      </Grid>

      <T v="h2">Laundry Pros</T>
      <Grid>
        <Kpi label="Active Pros" value={String(p.active)} sub={`${p.online} online now`} />
        <Kpi label="Waiting for approval" value={String(p.pending)} tone={p.pending ? COST : undefined} />
        <Kpi label="Deliveries per Pro" value={String(p.jobs_per_pro)} sub="In this period" />
      </Grid>

      <T v="h2">What people order</T>
      <Table head={["Service", "Orders", "Weight"]} rows={data.mix.map((r: any) => [svcName(r.key), String(r.orders), kgText(r.kg * 1000)])} />
      <Card style={{ gap: space.md }}>
        <T v="h3">Busiest days</T>
        <View style={{ flexDirection: "row", alignItems: "flex-end", height: 110, gap: 6 }}>
          {data.weekdays.map((w: any) => (
            <View key={w.key} style={{ flex: 1, alignItems: "center", justifyContent: "flex-end", height: "100%", gap: 4 }}>
              <T v="caption" color={colors.muted}>{w.orders}</T>
              <View style={{ width: "100%", height: Math.max(2, (w.orders / maxWd) * 70), borderRadius: radius.sm, backgroundColor: colors.brandPrimary }} />
              <T v="caption" color={colors.muted}>{w.key}</T>
            </View>
          ))}
        </View>
      </Card>
      <T v="h2">Popular pickup times</T>
      <Table head={["Slot", "Orders"]} rows={data.slots.map((r: any) => [r.key, String(r.orders)])} />

      <T v="h2">Coupons</T>
      <Grid>
        <Kpi label="Orders using a coupon" value={`${data.coupons.share}%`} sub={`${data.coupons.orders_with_coupon} of ${o.created}`} />
        <Kpi label="Discount given" value={rupees(data.coupons.discount)} tone={COST} />
      </Grid>
      <Table head={["Code", "Uses", "Discount"]} rows={data.coupons.codes.map((r: any) => [r.code, String(r.uses), rupees(r.discount)])} />

      <T v="h2">Demand and Pros by area</T>
      <T color={colors.muted}>Areas with orders or a waitlist and few Pros are where to recruit next.</T>
      <Table head={["Pincode", "Orders", "Pros", "Waitlist"]} rows={data.areas.map((r: any) => [r.pincode, String(r.orders), r.pros ? String(r.pros) : <T v="caption" weight="bold" color={colors.error} style={{ textAlign: "right" }}>None</T>, String(r.waitlist)])} />
    </View>
  );
}
