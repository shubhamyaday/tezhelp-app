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

export type Money = { order_value: number; discount: number; sale: number; pro: number; tezhelp: number; gst: number; customer_pays: number };

/** The one way money is shown everywhere: order value, less discount, is the sale amount; the sale amount is split between the Pro and TezHelp; GST sits on top; the customer pays sale + GST. */
export function MoneyFlow({ m, title, note, testID }: { m: Money; title?: string; note?: string; testID?: string }) {
  const { colors } = useTheme();
  const bar = m.sale > 0 ? [[m.tezhelp, colors.brandPrimary], [m.pro, colors.success]] : [];
  return (
    <Card style={{ gap: 0 }} testID={testID || "money-flow"}>
      {title ? <T v="h3">{title}</T> : null}
      {note ? <T v="caption" color={colors.muted} style={{ marginBottom: 6 }}>{note}</T> : null}
      <Line label="Order value" value={rupees(m.order_value)} note="Price of the laundry + Trust & Safety and pickup & drop charges" />
      <Line indent label="Discount" value={`− ${rupees(m.discount)}`} tone={m.discount ? COST : undefined} note="TezHelp's cost" />
      <Line label="Sale amount" value={rupees(m.sale)} bold />
      {m.sale > 0 ? (
        <View style={{ flexDirection: "row", height: 12, borderRadius: 6, overflow: "hidden", backgroundColor: colors.border, marginVertical: 6 }}>
          {bar.map(([v, c], i) => (Number(v) > 0 ? <View key={i} style={{ flex: Number(v), backgroundColor: String(c) }} /> : null))}
        </View>
      ) : null}
      <Line indent label="TezHelp share" value={rupees(m.tezhelp)} tone={colors.brandPrimary} note={m.sale > 0 ? `${pct(share(m.tezhelp, m.sale))} of the sale amount` : undefined} />
      <Line indent label="Pro share" value={rupees(m.pro)} tone={colors.success} note={m.sale > 0 ? `${pct(share(m.pro, m.sale))} of the sale amount` : undefined} />
      <Line label="GST on top" value={`+ ${rupees(m.gst)}`} tone={COST} note="The government's money, not TezHelp's" />
      <Line label="Customer pays" value={rupees(m.customer_pays)} bold />
    </Card>
  );
}


/** What TezHelp is holding or owes right now, whatever the period: customer wallets, Pros' earnings not yet paid out, GST not yet paid to the government. */
function MoneyHeld({ d }: { d: any }) {
  const { colors } = useTheme();
  const total = d.wallet_balances + d.owed_to_pros + d.gst.to_pay;
  return (
    <Card style={{ gap: space.md }} testID="money-held">
      <View><T v="h3">Money held for others, right now</T><T v="caption" color={colors.muted}>Not TezHelp's money. It sits in the bank until it is spent, paid out or paid to the government.</T></View>
      <View style={{ backgroundColor: colors.brandTertiary, borderRadius: radius.lg, padding: space.lg }}>
        <T v="caption" weight="bold" color={colors.onBrandTertiary}>In customer wallets</T>
        <T style={{ fontSize: 30, lineHeight: 36 }} weight="extrabold" color={colors.onBrandTertiary} testID="wallet-total">{rupees(d.wallet_balances)}</T>
        <T v="caption" color={colors.onBrandTertiary}>{d.wallet_customers} {d.wallet_customers === 1 ? "customer has" : "customers have"} money in their wallet. They can spend it on orders.</T>
      </View>
      <View>
        <Line label="Owed to Pros" value={rupees(d.owed_to_pros)} note="Earned, not yet paid out" />
        <Line label="GST still to pay" value={rupees(d.gst.to_pay)} note="Collected, not yet paid to the government" />
        <Line label="Total held for others" value={rupees(total)} bold />
      </View>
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

// ---------------------------------------------------------------- shared money blocks (Overview and Revenue use the same ones, so the numbers always match)
type BRow = { label: string; note?: string; vals: React.ReactNode[]; bold?: boolean; tone?: string; indent?: boolean };

/** One figure per block: its name and a short explanation on top, then the same figure for everything, for app orders and for pilot orders side by side, each with its own tag. */
function Breakup({ head, rows, testID }: { head: string[]; rows: BRow[]; testID?: string }) {
  const { colors } = useTheme();
  return (
    <View testID={testID}>
      {rows.map((r, n) => (
        <View key={n} style={{ paddingVertical: 10, borderBottomWidth: n === rows.length - 1 ? 0 : 1, borderBottomColor: colors.border, paddingLeft: r.indent ? space.md : 0, gap: 6 }}>
          <View>
            <T weight={r.bold ? "extrabold" : "bold"} color={r.tone}>{r.label}</T>
            {r.note ? <T v="caption" color={colors.muted}>{r.note}</T> : null}
          </View>
          <View style={{ flexDirection: "row", gap: space.sm }}>
            {r.vals.map((c, i) => (
              <View key={i} style={{ flex: 1, minWidth: 0, backgroundColor: i === 0 ? colors.surface : "transparent", borderRadius: radius.sm, paddingVertical: 4, paddingHorizontal: 8 }}>
                <T v="caption" color={colors.muted}>{head[i]}</T>
                {typeof c === "string" ? <T weight={r.bold ? "extrabold" : "bold"} color={r.tone} style={{ fontSize: 15 }}>{c}</T> : c}
              </View>
            ))}
          </View>
        </View>
      ))}
    </View>
  );
}

const SRC_HEAD = ["Total", "App", "Pilot"];
/** One figure for all three columns, taken from the totals of everything, of app orders and of pilot orders. */
const trio = (src: any, key: string, sign = ""): string[] => [src.total, src.app, src.pilot].map((t) => (sign && t[key] ? `${sign} ${rupees(t[key])}` : rupees(t[key])));
const srcOf = (d: any) => ({ total: d.totals, app: d.by_source.app, pilot: d.by_source.pilot });

/** Money that came in and went back out in the period, by who paid. This is cash: it counts the day the payment arrives, not the day the order is delivered. */
function ReceivedCard({ d, full }: { d: any; full?: boolean }) {
  const { colors } = useTheme();
  const s = srcOf(d), t = d.totals, pl = d.pilot;
  return (
    <Card style={{ gap: space.md }} testID="received-card">
      <View>
        <T v="h3">Money received</T>
        <T v="caption" color={colors.muted}>Counted on the day the payment arrives, whether or not the order is delivered yet. App = online payments and wallet top-ups. Pilot = UPI / QR payments you marked as received in Pilot.</T>
      </View>
      <Breakup head={SRC_HEAD} testID="received-table" rows={[
        { label: "Payments received", vals: trio(s, "cash_in") },
        { label: "Refunds paid back", note: "Pilot refunds and undone payments", vals: trio(s, "cash_back", "−"), tone: t.cash_back ? COST : undefined, indent: true },
        { label: "Net money received", vals: trio(s, "money_received"), bold: true },
        ...(full ? [
          { label: "Paid out to Pros", note: "Payouts sent in this period", vals: [t.paid_to_pros ? `− ${rupees(t.paid_to_pros)}` : rupees(0), "–", "–"], tone: COST, indent: true },
          { label: "GST paid to the government", note: "Payments you recorded in the GST card", vals: [t.gst_paid ? `− ${rupees(t.gst_paid)}` : rupees(0), "–", "–"], tone: COST, indent: true },
          { label: "Change in the bank balance", note: "Received, less refunds, Pro payouts and GST paid", vals: [rupees(t.money_received - t.paid_to_pros - t.gst_paid), "–", "–"], bold: true },
        ] : []),
      ]} />
      <View>
        <T weight="bold">Pilot orders: what is still open</T>
        <Line label="Still to collect from customers" value={rupees(pl.to_collect)} tone={pl.to_collect ? colors.warning : undefined} note={`${pl.to_collect_orders} ${pl.to_collect_orders === 1 ? "order" : "orders"} not fully paid (all dates)`} />
        <Line label="Received on orders still in progress" value={rupees(pl.paid_in_progress)} note={`${pl.paid_in_progress_orders} ${pl.paid_in_progress_orders === 1 ? "order" : "orders"}. Becomes a sale when delivered`} />
        <Line label="Received but to give back" value={rupees(pl.to_refund)} tone={pl.to_refund ? colors.error : undefined} note="Cancelled or overpaid orders, refund not recorded yet" />
      </View>
    </Card>
  );
}

const stageCell = (b: any) => <View><T weight="bold" style={{ fontSize: 15 }}>{b.n} {b.n === 1 ? "order" : "orders"}</T><T v="caption" color="#8A8A8A">{rupees(b.customer_pays)}</T></View>;

/** Orders by stage, split into app and pilot. Customer pays = sale amount + GST. */
function StagesCard({ d }: { d: any }) {
  const { colors } = useTheme();
  const p = d.pipeline;
  const row = (label: string, note: string, k: string, tone?: string): BRow => ({ label, note, tone, vals: [stageCell(p[k].total), stageCell(p[k].app), stageCell(p[k].pilot)] });
  return (
    <Card style={{ gap: space.md }} testID="stages-card">
      <View><T v="h3">Orders by stage</T><T v="caption" color={colors.muted}>Number of orders, and under it what the customers pay for them (sale amount + GST).</T></View>
      <Breakup head={SRC_HEAD} testID="stages-table" rows={[
        row("Booked in this period", "Orders placed, cancelled ones left out", "booked"),
        row("Delivered in this period", "These are the sales counted below", "delivered", colors.success),
        row("In progress right now", "Booked, not delivered yet, whatever the date", "active", colors.brandPrimary),
        row("Cancelled in this period", "Value shown is what they would have been", "cancelled", colors.error),
      ]} />
    </Card>
  );
}

/** What delivered orders earned and how it splits: order value, discount, sale amount, Pro share, TezHelp share, GST, then what is taken off to reach net revenue. */
function EarnedCard({ d, full }: { d: any; full?: boolean }) {
  const { colors } = useTheme();
  const s = srcOf(d), t = d.totals;
  const none = (v: number) => (v ? COST : undefined);
  return (
    <Card style={{ gap: space.md }} testID="earned-card">
      <View>
        <T v="h3">Sales and where the money goes</T>
        <T v="caption" color={colors.muted}>Delivered orders only: an order becomes a sale on the day it is delivered. Order value − discount = sale amount, which is split between the Pro and TezHelp. GST is added on top and belongs to the government.</T>
      </View>
      <Breakup head={SRC_HEAD} testID="earned-table" rows={[
        { label: "Orders delivered", vals: [d.pipeline.delivered.total.n, d.pipeline.delivered.app.n, d.pipeline.delivered.pilot.n].map(String) },
        { label: "Order value", note: "Price of the laundry + Trust & Safety Fee (+ cancellation fees)", vals: trio(s, "order_value") },
        { label: "Discount", note: "TezHelp's cost", vals: trio(s, "discounts", "−"), indent: true, tone: none(t.discounts) },
        { label: "Sale amount", vals: trio(s, "sale"), bold: true },
        { label: "Pro share", note: "The Pro's declared % of the price", vals: trio(s, "pro_share"), indent: true, tone: colors.success },
        { label: "TezHelp share", note: "Commission + Trust & Safety Fees − discounts", vals: trio(s, "tezhelp_kept"), indent: true, tone: colors.brandPrimary },
        { label: "GST on top", note: "The government's money, not TezHelp's", vals: trio(s, "gst_billed", "+"), tone: COST },
        { label: "Customers paid", note: "Sale amount + GST", vals: trio(s, "customers_paid"), bold: true },
        { label: "TezHelp share (from above)", vals: trio(s, "tezhelp_kept"), tone: colors.brandPrimary },
        { label: "Credits given", note: "Late, referral, goodwill", vals: trio(s, "credits_given", "−"), indent: true, tone: none(t.credits_given) },
        { label: "Refunds", vals: trio(s, "refunds", "−"), indent: true, tone: none(t.refunds) },
        { label: "Claims paid", vals: trio(s, "claims", "−"), indent: true, tone: none(t.claims) },
        { label: "TezHelp net revenue", note: t.billed ? `${t.net_margin}% of the price of the laundry, after credits, refunds and claims` : undefined, vals: trio(s, "tezhelp_net"), bold: true, tone: t.tezhelp_net < 0 ? colors.error : colors.brandPrimary },
      ]} />
      {full ? <T v="caption" color={colors.muted}>Pros also received {rupees(t.tips)} in tips in this period. Tips go straight to the Pro and are not part of any figure above.</T> : null}
    </Card>
  );
}

const PILOT_STATUS: Record<string, string> = { booked: "Booked", assigned: "Assigned", picked_up: "Picked up", washing: "Washing", ready: "Ready", out_for_delivery: "Out for delivery", delivered: "Delivered", closed: "Closed", claim_open: "Claim open", cancelled: "Cancelled" };

/** Pilot orders one by one, with what each customer owes, has paid and still has to pay. */
function PilotOrders({ pilot }: { pilot: any }) {
  const { colors } = useTheme();
  const rows: any[] = pilot.orders;
  const tot = rows.reduce((a, o) => ({ total: a.total + o.total, paid: a.paid + o.paid, due: a.due + o.due }), { total: 0, paid: 0, due: 0 });
  return (
    <Card style={{ gap: space.md }} testID="pilot-orders-card">
      <View><T v="h3">Pilot orders in this period</T><T v="caption" color={colors.muted}>Orders booked or delivered in this period. Customer total is the final bill once weighed, the estimate before that.</T></View>
      {rows.length ? (
        <>
          <View>
            {rows.map((o) => (
              <View key={o.id} testID={`pilot-row-${o.no}`} style={{ paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: colors.border, gap: 2 }}>
                <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.md }}>
                  <T weight="bold" style={{ flex: 1 }}>{o.no} · {o.name || "Customer"}</T>
                  <T weight="bold">{rupees(o.total)}</T>
                </View>
                <T v="caption" color={colors.muted}>{PILOT_STATUS[o.status] || o.status} · {o.channel === "whatsapp" ? "WhatsApp" : o.channel === "app" ? "App" : "Order link"}{o.partner_code ? ` · code ${o.partner_code}` : ""} · {o.at ? istTime(o.at) : ""}</T>
                <T v="caption" color={o.due ? colors.warning : colors.success} weight="bold">Received {rupees(o.paid)}{o.due ? ` · still to collect ${rupees(o.due)}` : " · fully paid"}{o.refund_due ? ` · give back ${rupees(o.refund_due)}` : ""}</T>
              </View>
            ))}
          </View>
          <Line label="All these orders" value={rupees(tot.total)} bold note={`Received ${rupees(tot.paid)} · still to collect ${rupees(tot.due)}`} />
        </>
      ) : <T color={colors.muted}>No pilot orders in this period.</T>}
    </Card>
  );
}

const HowToRead = () => {
  const { colors } = useTheme();
  return (
    <Card tone="sage" style={{ gap: 4 }} testID="how-to-read">
      <T weight="bold">How to read this page</T>
      <T v="caption" color={colors.muted}>Money received is counted the day a payment arrives. A sale is counted the day the order is delivered, so a pilot order paid on the QR shows under Money received at once and under Sales once it is delivered. Every table has three columns: Total, App (customers who book in the app) and Pilot (WhatsApp and order-link orders).</T>
    </Card>
  );
};

// ---------------------------------------------------------------- overview
/** The things that need someone today. One green line when there is nothing. */
function Attention({ k }: { k: any }) {
  const { colors } = useTheme();
  const items: [string, number][] = [["Waiting for a Pro", k.unassigned], ["At risk of being late", k.late_risk], ["Open claims", k.open_claims], ["Pros to approve", k.pros_pending]].filter(([, n]) => Number(n) > 0) as [string, number][];
  return (
    <Card testID="attention" style={{ gap: space.sm, borderColor: items.length ? colors.error : colors.success, borderWidth: 1.5 }}>
      <T v="h3" color={items.length ? colors.error : colors.success}>{items.length ? "Needs your attention" : "All clear: nothing needs attention"}</T>
      {items.length ? <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{items.map(([l, n]) => <Pill key={l} text={`${n} ${l.toLowerCase()}`} color={colors.error} />)}</View> : null}
      <T v="caption" color={colors.muted}>{k.pros_online} {k.pros_online === 1 ? "Pro is" : "Pros are"} online now{k.scheduled ? ` · ${k.scheduled} ${k.scheduled === 1 ? "order is" : "orders are"} booked for later` : ""}</T>
    </Card>
  );
}

export function OverviewSection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const [days, setDays] = useState(7);
  const rev = usePoll<any>(`/laundry/admin/revenue?days=${days}`, [tick, days], 30);
  const an = usePoll<any>(`/laundry/admin/analytics?days=${days}`, [tick, days], 30);
  const live = usePoll<any>("/laundry/admin/overview", [tick], 15);
  if (!rev.data || !an.data) return rev.error || an.error ? <ErrorView message={(rev.error || an.error) as string} onRetry={() => { rev.reload(); an.reload(); }} /> : <Loading />;
  const d = rev.data, t = d.totals, p = d.previous, a = an.data, ds = d.discount_spend, s = srcOf(d);
  return (
    <View style={{ gap: space.lg }}>
      <Periods days={days} set={setDays} />
      {live.data?.kpis ? <Attention k={live.data.kpis} /> : null}
      <HowToRead />

      <T v="h2">1. Money received</T>
      <Grid>
        <Kpi testID="ov-received" label="Money received" value={rupees(t.money_received)} tone={colors.brandPrimary} sub={`Pilot ${rupees(s.pilot.money_received)} · App ${rupees(s.app.money_received)}`} delta={<Delta cur={t.money_received} prev={p?.money_received} />} />
        <Kpi label="Pilot still to collect" value={rupees(d.pilot.to_collect)} tone={d.pilot.to_collect ? colors.warning : undefined} sub={`${d.pilot.to_collect_orders} ${d.pilot.to_collect_orders === 1 ? "order" : "orders"} not fully paid`} />
      </Grid>
      <ReceivedCard d={d} />

      <T v="h2">2. Orders</T>
      <StagesCard d={d} />

      <T v="h2">3. Sales and revenue</T>
      <Grid>
        <Kpi testID="ov-sale" label="Sale amount" value={rupees(t.sale)} sub={`${t.orders} delivered · average ${rupees(t.avg_order)}`} delta={<Delta cur={t.sale} prev={p?.sale} />} />
        <Kpi testID="ov-net" label="TezHelp net revenue" value={rupees(t.tezhelp_net)} tone={t.tezhelp_net < 0 ? colors.error : colors.brandPrimary} sub={`${t.net_margin}% of the price, after credits, refunds and claims`} delta={<Delta cur={t.tezhelp_net} prev={p?.tezhelp_net} />} />
        <Kpi testID="ov-pro" label="Pros earned" value={rupees(t.pro_share)} tone={colors.success} sub={`plus ${rupees(t.tips)} in tips`} delta={<Delta cur={t.pro_share} prev={p?.pro_share} />} />
      </Grid>
      <EarnedCard d={d} />
      <Card style={{ gap: space.md }}>
        <T v="h3">Sale amount by day</T>
        <Bars rows={d.by_day} parts={[{ key: "pro_share", color: colors.success, label: "Pros' share" }, { key: "tezhelp", color: colors.brandPrimary, label: "TezHelp's share" }]} />
      </Card>

      <T v="h2">4. Money held for others, right now</T>
      <Grid>
        <Kpi testID="ov-wallet" label="In customer wallets" value={rupees(d.wallet_balances)} tone={COST} sub={`${d.wallet_customers} ${d.wallet_customers === 1 ? "customer" : "customers"}`} />
        <Kpi label="Owed to Pros" value={rupees(d.owed_to_pros)} tone={COST} sub="Earned, not yet paid out" />
        <Kpi testID="ov-gst" label="GST still to pay" value={rupees(d.gst.to_pay)} tone={d.gst.to_pay ? COST : undefined} sub="Collected, not yet paid" />
        <Kpi testID="ov-discounts" label="Discount spend" value={rupees(ds.total)} tone={ds.total ? COST : undefined} sub={`${pct(ds.total_pct_of_sales)} of sales · ${rupees(ds.committed)} promised`} />
      </Grid>

      <T v="h2">5. Service health</T>
      <Grid>
        <Kpi label="On time" value={a.quality.on_time_rate == null ? "n/a" : `${a.quality.on_time_rate}%`} tone={a.quality.on_time_rate != null && a.quality.on_time_rate < 85 ? colors.error : undefined} sub={`${a.quality.late} late`} />
        <Kpi label="Average rating" value={a.quality.avg_rating == null ? "n/a" : `${a.quality.avg_rating} ★`} sub={`${a.quality.ratings} ${a.quality.ratings === 1 ? "rating" : "ratings"}`} />
        <Kpi label="Cancelled" value={`${a.orders.cancel_rate}%`} tone={a.orders.cancel_rate >= 15 ? colors.error : undefined} sub={`${a.orders.cancelled} of ${a.orders.created} booked`} />
        <Kpi label="Customers ordering" value={String(a.customers.ordering)} sub={`${a.customers.new_buyers} new · ${a.customers.repeat} repeat`} />
      </Grid>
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
  const t = data.totals, s = srcOf(data);
  return (
    <View style={{ gap: space.lg }}>
      <Periods days={days} set={setDays} />
      <HowToRead />
      <Grid>
        <Kpi label="Money received" value={rupees(t.money_received)} tone={colors.brandPrimary} sub={`Pilot ${rupees(s.pilot.money_received)} · App ${rupees(s.app.money_received)}`} delta={<Delta cur={t.money_received} prev={data.previous?.money_received} />} testID="rev-received" />
        <Kpi label="Sale amount" value={rupees(t.sale)} sub={`${t.orders} delivered ${t.orders === 1 ? "order" : "orders"}`} delta={<Delta cur={t.sale} prev={data.previous?.sale} />} testID="rev-sale" />
        <Kpi label="TezHelp net revenue" value={rupees(t.tezhelp_net)} tone={t.tezhelp_net < 0 ? colors.error : colors.brandPrimary} sub={`${t.net_margin}% of the price`} delta={<Delta cur={t.tezhelp_net} prev={data.previous?.tezhelp_net} />} testID="rev-net" />
        <Kpi label="Pros' share" value={rupees(t.pro_share)} tone={colors.success} sub={`plus ${rupees(t.tips)} tips`} testID="rev-pro" />
      </Grid>

      <T v="h2">Money received</T>
      <ReceivedCard d={data} full />
      <T v="h2">Orders by stage</T>
      <StagesCard d={data} />
      <T v="h2">Sales and revenue</T>
      <EarnedCard d={data} full />
      <T v="h2">Pilot orders</T>
      <PilotOrders pilot={data.pilot} />

      <MoneyHeld d={data} />
      <DiscountSpend d={data.discount_spend} full />
      <GstCard data={data} reload={reload} />

      <T v="h2">The split you declared</T>
      <T color={colors.muted}>What the customer pays per kg and how it is shared. The Pro's share is exactly this percentage of the price, to the paisa. Change it in Prices.</T>
      <Table head={["Service", "Customer pays", "Pro gets", "TezHelp keeps"]} rows={data.declared.map((r: any) => [svcName(r.key), `${rupees(r.customer)}/kg`, `${pct(r.pro_pct)} · ${rupees(r.pro_rate)}/kg`, `${pct(r.tezhelp_pct)} · ${rupees(r.tezhelp_rate)}/kg`])} />

      <Card style={{ gap: space.md }}>
        <T v="h3">Daily split of sales</T>
        <Bars rows={data.by_day} parts={[{ key: "pro_share", color: colors.success, label: "Pros' share" }, { key: "tezhelp", color: colors.brandPrimary, label: "TezHelp's share" }]} />
      </Card>

      <T v="h2">Order by order</T>
      <T color={colors.muted}>Each delivered order: order value − discount = sale amount, split into TezHelp and Pro, GST on top.</T>
      {data.orders.length ? data.orders.map((o: any) => (
        <Card key={o.id} testID={`rev-order-${o.no}`} style={{ gap: 2 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T weight="bold">{o.no}{o.source === "pilot" ? " · Pilot" : ""}</T><T weight="bold">{rupees(o.customer_pays)}</T></View>
          <T v="caption" color={colors.muted}>{(SERVICE as any)[o.service] || o.service} · {(SPEED as any)[o.speed] || o.speed} · {o.at ? istTime(o.at) : ""}</T>
          <T>{rupees(o.order_value)}{o.discount ? ` − ${rupees(o.discount)}` : ""} = <T weight="bold">{rupees(o.sale)}</T> sale</T>
          <T v="caption" color={colors.muted}>TezHelp {rupees(o.tezhelp)} · Pro {rupees(o.pro)} · GST {rupees(o.gst)}</T>
          {o.source === "pilot" ? <T v="caption" weight="bold" color={o.due ? colors.warning : colors.success}>Received {rupees(o.paid)}{o.due ? ` · still to collect ${rupees(o.due)}` : " · fully paid"}</T> : null}
        </Card>
      )) : <Empty icon="package" title="No delivered orders in this period" />}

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
