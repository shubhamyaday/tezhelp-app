import React, { useCallback, useEffect, useState } from "react";
import { Switch, View } from "react-native";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";

import { api, money } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Icon, Input, Loading, Row, Sheet, T, toast } from "@/src/ui";

const PERIODS: [string, string][] = [["today", "Today"], ["week", "This week"], ["month", "This month"], ["last_month", "Last month"], ["quarter", "This quarter"]];
const pctText = (n: number | null | undefined) => (n == null ? "–" : `${n}%`);
const monthLabel = (k: string) => new Date(`${k}-01T00:00:00`).toLocaleDateString("en-IN", { month: "short", year: "numeric" });

function Tile({ label, value, sub, tone, good }: { label: string; value: string; sub?: string; tone?: "sage"; good?: boolean | null }) {
  const { colors } = useTheme();
  return (
    <Card tone={tone} style={{ flex: 1, minWidth: 150, gap: 2 }}>
      <T v="caption" color={colors.muted}>{label}</T>
      <T v="h2" color={good == null ? undefined : good ? colors.success : colors.error}>{value}</T>
      {sub ? <T v="caption" color={colors.muted}>{sub}</T> : null}
    </Card>
  );
}

function Bar({ pct, color }: { pct: number; color: string }) {
  const { colors } = useTheme();
  return <View style={{ height: 8, borderRadius: 4, backgroundColor: colors.surfaceTertiary, overflow: "hidden" }}><View style={{ width: `${Math.max(0, Math.min(100, pct))}%`, height: 8, backgroundColor: color }} /></View>;
}

function Block({ title, hint, children, testID }: { title: string; hint?: string; children: React.ReactNode; testID?: string }) {
  const { colors } = useTheme();
  return (
    <Card style={{ gap: space.sm }} testID={testID}>
      <View><T v="h3">{title}</T>{hint ? <T v="caption" color={colors.muted}>{hint}</T> : null}</View>
      {children}
    </Card>
  );
}

/** Live financial health: what came in, what it cost, what's owed, and where the month is heading. Refreshes by itself every minute. */
const usd = (n: number) => `$${Number(n).toLocaleString("en-IN")}`;
const tokens = (n: number) => (n >= 1000000 ? `${(n / 1000000).toFixed(2)}M` : n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));

/** What the Tez agent (Claude) costs to run: counted as an operating expense above, shown here per call, per user and overall. */
function AgentCredits({ a, onSaved }: { a: any; onSaved: () => void }) {
  const { colors } = useTheme();
  const [edit, setEdit] = useState(false);
  const [r, setR] = useState({ i: String(a.rates.input_usd_per_mtok), o: String(a.rates.output_usd_per_mtok), mi: String(a.rates.main_input_usd_per_mtok), mo: String(a.rates.main_output_usd_per_mtok), x: String(a.rates.usd_inr) });
  const save = async () => {
    try { await api("/admin/finance/agent-rates", { method: "PUT", body: { input_usd_per_mtok: Number(r.i), output_usd_per_mtok: Number(r.o), main_input_usd_per_mtok: Number(r.mi), main_output_usd_per_mtok: Number(r.mo), usd_inr: Number(r.x) } }); toast("Rates saved — history repriced"); setEdit(false); onSaved(); }
    catch (e: any) { toast(e.message, "error"); }
  };
  return (
    <Block title="Agent credits" hint="Claude usage by the Tez agent, counted as an operating expense" testID="finance-agent">
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
        {[["Total spend", money(a.cost_inr), `${a.calls} calls · ${tokens(a.input_tokens + a.output_tokens + a.cache_write_tokens + a.cache_read_tokens)} tokens`], ["Avg per user", money(a.avg_per_user), `${a.users} customer(s) used it`],
          ["Avg per customer", money(a.avg_per_customer), `across all ${a.customers} customers`], ["Avg per call", money(a.avg_per_call), a.failed_calls ? `${a.failed_calls} failed (not charged)` : ""],
          ["Per order", money(a.avg_per_order), ""], ["Cache hit rate", `${a.cache_hit_pct}%`, "of input tokens read from cache (cheaper)"], ["Share of revenue", `${a.pct_of_revenue}%`, "of net revenue"]].map(([l, v, sub]) => (
          <View key={l} style={{ width: "30%", minWidth: 130, gap: 1 }}><T v="caption" color={colors.muted}>{l}</T><T v="h3">{v}</T>{sub ? <T v="caption" color={colors.muted}>{sub}</T> : null}</View>
        ))}
      </View>
      {a.by_feature.length ? a.by_feature.map((f: any) => <Row key={f.feature} label={`${f.label} · ${f.calls} calls`} value={money(f.cost)} />) : <T v="caption" color={colors.muted}>No agent calls in this period.</T>}
      {a.top_users.length ? <><T v="small" weight="semibold">Highest users</T>{a.top_users.map((u: any) => <Row key={u.user_id} label={`${u.name} · ${u.calls} calls`} value={money(u.cost)} />)}</> : null}
      <T v="caption" color={colors.muted}>{a.note} Rates now, small model (notes): {usd(a.rates.input_usd_per_mtok)} in / {usd(a.rates.output_usd_per_mtok)} out; main model (Tez chat): {usd(a.rates.main_input_usd_per_mtok)} in / {usd(a.rates.main_output_usd_per_mtok)} out, per million tokens; ₹{a.rates.usd_inr} per $1. Cache reads are charged at {a.rates.cache_read_x}x the input price and writes at {a.rates.cache_write_x}x.</T>
      {edit ? (
        <View style={{ gap: space.sm }}>
          <Input label="Small model (notes) input price ($ per million tokens)" value={r.i} onChangeText={(v: string) => setR({ ...r, i: v.replace(/[^\d.]/g, "") })} keyboardType="decimal-pad" />
          <Input label="Small model (notes) output price ($ per million tokens)" value={r.o} onChangeText={(v: string) => setR({ ...r, o: v.replace(/[^\d.]/g, "") })} keyboardType="decimal-pad" />
          <Input label="Main model (Tez chat) input price ($ per million tokens)" value={r.mi} onChangeText={(v: string) => setR({ ...r, mi: v.replace(/[^\d.]/g, "") })} keyboardType="decimal-pad" />
          <Input label="Main model (Tez chat) output price ($ per million tokens)" value={r.mo} onChangeText={(v: string) => setR({ ...r, mo: v.replace(/[^\d.]/g, "") })} keyboardType="decimal-pad" />
          <Input label="₹ per $1" value={r.x} onChangeText={(v: string) => setR({ ...r, x: v.replace(/[^\d.]/g, "") })} keyboardType="decimal-pad" />
          <View style={{ flexDirection: "row", gap: space.sm }}><Button small title="Save rates" disabled={!Number(r.i) && !Number(r.o) || !Number(r.x)} onPress={save} /><Button small variant="ghost" title="Cancel" onPress={() => setEdit(false)} /></View>
        </View>
      ) : <Button small variant="outline" title="Edit rates" onPress={() => setEdit(true)} style={{ alignSelf: "flex-start" }} />}
    </Block>
  );
}

export function FinanceDashboard({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const [period, setPeriod] = useState("month");
  const [d, setD] = useState<any>(null);
  const [error, setError] = useState("");
  const [edit, setEdit] = useState(false);
  const [f, setF] = useState({ cash: "", target: "" });
  const load = useCallback(async () => { try { setD(await api(`/admin/finance/overview?period=${period}`)); setError(""); } catch (e: any) { setError(e.message); } }, [period]);
  useEffect(() => { load(); }, [load, tick]);
  useEffect(() => { const t = setInterval(load, 60000); return () => clearInterval(t); }, [load]);
  if (error && !d) return <ErrorView message={error} onRetry={load} />;
  if (!d) return <Loading />;
  const { revenue: rev, costs, profit, gst, payouts, cash, kpis, membership: mem, utilization: ut, projection: pr } = d;
  const maxDay = Math.max(1, ...d.daily.map((x: any) => Math.max(x.revenue, x.costs)));
  const saveSettings = async () => {
    try {
      await api("/admin/finance/settings", { method: "PUT", body: { ...(f.cash !== "" ? { cash_balance: Number(f.cash) } : {}), ...(f.target !== "" ? { monthly_revenue_target: Number(f.target) } : {}) } });
      toast("Saved"); setEdit(false); load();
    } catch (e: any) { toast(e.message, "error"); }
  };
  const srcName: Record<string, string> = { membership: "Memberships", visit: "Home visits", vendor: "Vendor jobs" };
  return (
    <View style={{ gap: space.md }} testID="finance-dashboard">
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <View style={{ flex: 1 }}>
          <T v="h2">Business health</T>
          <T v="caption" color={colors.muted}>Live · updated {new Date(d.as_of).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" })}</T>
        </View>
        <Button small variant="ghost" icon="refresh-cw" title="Refresh" onPress={load} />
      </View>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        {PERIODS.map(([k, l]) => <Chip key={k} label={l} selected={period === k} onPress={() => setPeriod(k)} testID={`finance-period-${k}`} />)}
      </View>

      <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
        <Tile tone="sage" label="Revenue (excl. GST)" value={money(rev.net)} sub={`${money(rev.gross)} collected incl. GST`} />
        <Tile label="Costs" value={money(costs.total)} sub="payouts + partner pay + expenses + agent" />
        <Tile label="Operating profit" value={money(profit.operating_profit)} sub={`${pctText(profit.operating_margin_pct)} margin`} good={profit.operating_profit >= 0} />
        <Tile label="Cash in − out" value={money(cash.net)} sub={`${money(cash.in)} in · ${money(cash.out)} out`} good={cash.net >= 0} />
      </View>

      <Block title="Profit and loss" hint={`${d.label} · excl. GST`} testID="finance-pnl">
        <Row label="Revenue" value={money(rev.net)} />
        <Row label="Vendor payouts (accrued)" value={`− ${money(costs.vendor_payout_accrued)}`} />
        <Row label="Part-time partner pay" value={`− ${money(costs.partner_pay_accrued)}`} />
        <Row label={`Gross profit · ${pctText(profit.gross_margin_pct)}`} value={money(profit.gross_profit)} />
        <Row label="Operating expenses" value={`− ${money(costs.operating)}`} />
        {costs.by_category.map((c: any) => <Row key={c.category} label={`   ${c.label}`} value={money(c.amount)} />)}
        <Row label={`Operating profit · ${pctText(profit.operating_margin_pct)}`} value={money(profit.operating_profit)} color={profit.operating_profit >= 0 ? colors.success : colors.error} />
      </Block>

      <Block title="Where the revenue comes from">
        {Object.entries(rev.by_source).map(([k, v]: any) => (
          <View key={k} style={{ gap: 4 }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T v="small">{srcName[k]} · {v.count}</T><T v="small" weight="semibold">{money(v.net)}</T></View>
            <Bar pct={rev.net ? (v.net / rev.net) * 100 : 0} color={k === "membership" ? colors.brandPrimary : k === "visit" ? colors.warning : colors.success} />
          </View>
        ))}
      </Block>

      <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
        <Block title="GST" hint="Collected minus input credit on expenses">
          <Row label="GST collected" value={money(gst.collected)} />
          <Row label="Input credit (expenses)" value={`− ${money(gst.input_credit)}`} />
          <Row label="Net GST payable" value={money(gst.net_payable)} />
          <T v="caption" color={colors.muted}>{gst.note}</T>
        </Block>
        <Block title="Payouts" hint="Paid in this period, and owed right now">
          <Row label="Vendors paid" value={money(payouts.vendor_paid)} />
          <Row label="Vendors owed now" value={money(payouts.vendor_due_now)} color={payouts.vendor_due_now ? colors.warning : undefined} />
          <Row label="Part-time partners paid" value={money(payouts.partner_paid)} />
          <Row label="Part-time partners owed now" value={money(payouts.partner_due_now)} color={payouts.partner_due_now ? colors.warning : undefined} />
        </Block>
      </View>

      <AgentCredits key={`${d.agent.rates.input_usd_per_mtok}-${d.agent.rates.output_usd_per_mtok}-${d.agent.rates.main_input_usd_per_mtok}-${d.agent.rates.main_output_usd_per_mtok}-${d.agent.rates.usd_inr}`} a={d.agent} onSaved={load} />

      <Block title="Customers and orders">
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
          {[["Avg order value", money(kpis.aov), `${money(kpis.aov_net)} excl. GST`], ["Orders", String(kpis.orders), "visits and vendor jobs paid"], ["Visits scheduled", String(kpis.visits_scheduled), ""],
            ["New customers", String(kpis.new_customers), kpis.cac != null ? `CAC ${money(kpis.cac)}` : "no marketing spend recorded"], ["Repeat customers", pctText(kpis.repeat_customer_pct), "last 90 days"],
            ["Cancellations", pctText(kpis.cancellation_pct), `${kpis.bookings_made} bookings made`], ["Avg rating", kpis.avg_rating != null ? `${kpis.avg_rating} ★` : "–", ""]].map(([l, v, s]) => (
            <View key={l} style={{ width: "30%", minWidth: 130, gap: 1 }}><T v="caption" color={colors.muted}>{l}</T><T v="h3">{v}</T>{s ? <T v="caption" color={colors.muted}>{s}</T> : null}</View>
          ))}
        </View>
      </Block>

      <Block title="Memberships" testID="finance-membership">
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
          {[["Revenue", money(mem.revenue), `${pctText(mem.share_of_revenue_pct)} of revenue`], ["Monthly recurring (MRR)", money(mem.mrr), `${mem.active} active members`], ["Avg per member", money(mem.arpu), "per month"],
            ["New members", String(mem.new), ""], ["On autopay", pctText(mem.autopay_pct), ""], ["Renewals due (7 days)", String(mem.renewals_due_7d), ""]].map(([l, v, s]) => (
            <View key={l} style={{ width: "30%", minWidth: 130, gap: 1 }}><T v="caption" color={colors.muted}>{l}</T><T v="h3">{v}</T>{s ? <T v="caption" color={colors.muted}>{s}</T> : null}</View>
          ))}
        </View>
      </Block>

      <Block title="Team utilization" hint={`Booked ${ut.booked_hours}h of ${ut.capacity_hours}h available (our own partners)`} testID="finance-utilization">
        <T v="h2">{ut.pct}%</T>
        <Bar pct={ut.pct} color={ut.pct > 85 ? colors.warning : colors.brandPrimary} />
        {ut.partners.slice(0, 8).map((p: any) => (
          <View key={p.id} style={{ gap: 2 }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T v="small">{p.name} · {p.engagement === "part_time" ? "part-time" : "full-time"}</T><T v="small" weight="semibold">{p.pct}% · {p.booked_hours}h</T></View>
            <Bar pct={p.pct} color={colors.brandPrimary} />
          </View>
        ))}
        {ut.pct < 40 && ut.capacity_hours > 0 ? <T v="caption" color={colors.muted}>Low use of available hours. More bookings, or fewer scheduled hours, would improve margin.</T> : null}
      </Block>

      <Block title={`Projection for ${monthLabel(pr.month)}`} hint={`Day ${pr.days_elapsed} of ${pr.days_total}. Based on this month so far and the last 7 days, plus every recurring and dated expense.`} testID="finance-projection">
        <Row label="Revenue so far (excl. GST)" value={money(pr.mtd_net)} />
        <Row label="Projected revenue by month end" value={money(pr.net_revenue)} />
        <Row label="Projected vendor and partner costs" value={`− ${money(pr.variable_costs)}`} />
        <Row label="Operating expenses for the month" value={`− ${money(pr.operating_expenses)}`} />
        <Row label={`Projected profit · ${pctText(pr.margin_pct)}`} value={money(pr.operating_profit)} color={pr.operating_profit >= 0 ? colors.success : colors.error} />
        {pr.breakeven_net_revenue != null ? (
          <View style={{ gap: 4 }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}><T v="small">Break-even revenue {money(pr.breakeven_net_revenue)}</T><Badge label={pr.on_track ? "On track" : "Below break-even"} status={pr.on_track ? "active" : "paused"} /></View>
            <Bar pct={(pr.net_revenue / pr.breakeven_net_revenue) * 100} color={pr.on_track ? colors.success : colors.warning} />
          </View>
        ) : <T v="caption" color={colors.muted}>Break-even shows once there's revenue this month.</T>}
        {pr.target ? <View style={{ gap: 4 }}><T v="small">Target {money(pr.target)} · projected {pctText(pr.target_pct)}</T><Bar pct={pr.target_pct || 0} color={colors.brandPrimary} /></View> : null}
        {pr.mrr_covers_recurring_pct != null ? <T v="small">Membership recurring revenue covers {pr.mrr_covers_recurring_pct}% of your monthly recurring costs ({money(pr.recurring_costs_monthly)}).</T> : null}
      </Block>

      <Block title="Cash and runway" testID="finance-cash">
        <Row label="Cash in the bank" value={cash.balance != null ? money(cash.balance) : "Not set"} />
        <Row label="Cash burn, last 30 days" value={cash.burn_30d > 0 ? money(cash.burn_30d) : "Cash positive"} />
        <Row label="Runway" value={cash.runway_days != null ? `${Math.round(cash.runway_days)} days` : "–"} />
        <Button small variant="secondary" title="Set balance and monthly target" onPress={() => { setF({ cash: cash.balance != null ? String(cash.balance) : "", target: d.settings.monthly_revenue_target ? String(d.settings.monthly_revenue_target) : "" }); setEdit(true); }} style={{ alignSelf: "flex-start" }} testID="finance-settings-open" />
      </Block>

      <Block title="This month, day by day" hint="Revenue (blue) against costs (orange)">
        <View style={{ flexDirection: "row", alignItems: "flex-end", gap: 3, height: 90 }}>
          {d.daily.map((x: any) => (
            <View key={x.date} style={{ flex: 1, flexDirection: "row", alignItems: "flex-end", gap: 1, height: 90 }}>
              <View style={{ flex: 1, height: Math.max(2, (x.revenue / maxDay) * 90), backgroundColor: colors.brandPrimary, borderRadius: 2 }} />
              <View style={{ flex: 1, height: Math.max(2, (x.costs / maxDay) * 90), backgroundColor: colors.warning, borderRadius: 2 }} />
            </View>
          ))}
        </View>
        <T v="caption" color={colors.muted}>Profit so far this month: {money(d.daily[d.daily.length - 1]?.cumulative_profit || 0)}</T>
      </Block>
      {(d.notes as string[]).map((n, i) => <T key={i} v="caption" color={colors.muted}>{n}</T>)}

      <Sheet visible={edit} onClose={() => setEdit(false)} title="Balance and target" testID="finance-settings-sheet">
        <View style={{ gap: space.md }}>
          <Input label="Cash in the bank today ₹" value={f.cash} onChangeText={(v) => setF({ ...f, cash: v.replace(/[^0-9.-]/g, "") })} keyboardType="numbers-and-punctuation" testID="finance-cash-input" />
          <Input label="Monthly revenue target ₹ (excl. GST)" value={f.target} onChangeText={(v) => setF({ ...f, target: v.replace(/[^0-9.]/g, "") })} keyboardType="decimal-pad" testID="finance-target-input" />
          <Button title="Save" onPress={saveSettings} testID="finance-settings-save" />
        </View>
      </Sheet>
    </View>
  );
}

const GST_RATES = [0, 5, 12, 18, 28];
const METHODS = ["upi", "bank", "card", "cash"];
const blank = () => ({ id: "", date: new Date().toISOString().slice(0, 10), category: "tech", description: "", amount: "", gst_rate: 18, itc: true, payee: "", method: "bank", repeat: "none", end_date: "", note: "" });

/** Record the money the business spends. Recurring bills (rent, salaries, subscriptions) count in every month automatically. */
export function ExpensesManager({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const now = new Date();
  const months = Array.from({ length: 6 }, (_, i) => { const x = new Date(now.getFullYear(), now.getMonth() - i, 1); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}`; });
  const [month, setMonth] = useState(months[0]);
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState("");
  const [f, setF] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => { try { setD(await api(`/admin/expenses?month=${month}`)); setErr(""); } catch (e: any) { setErr(e.message); } }, [month]);
  useEffect(() => { load(); }, [load, tick]);
  const set = (k: string) => (v: any) => setF((x: any) => ({ ...x, [k]: v }));
  const save = async () => {
    setBusy(true);
    try {
      const body = { date: f.date, category: f.category, description: f.description.trim(), amount: Number(f.amount), gst_rate: f.gst_rate, itc: f.itc, payee: f.payee.trim(), method: f.method, repeat: f.repeat, end_date: f.repeat === "monthly" && f.end_date ? f.end_date : null, note: f.note.trim() };
      await api(f.id ? `/admin/expenses/${f.id}` : "/admin/expenses", { method: f.id ? "PUT" : "POST", body });
      toast(f.id ? "Updated" : "Expense added"); setF(null); load();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const remove = async () => { try { await api(`/admin/expenses/${f.id}`, { method: "DELETE" }); toast(f.repeat === "monthly" ? "Recurring expense removed from every month" : "Deleted"); setF(null); load(); } catch (e: any) { toast(e.message, "error"); } };
  const bad = !f || f.description.trim().length < 2 || !(Number(f.amount) > 0) || !/^\d{4}-\d{2}-\d{2}$/.test(f.date);
  return (
    <View style={{ gap: space.md }} testID="expenses-manager">
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <T v="h2" style={{ flex: 1 }}>Expenses</T>
        <Button small icon="plus" title="Add expense" onPress={() => setF(blank())} testID="expense-add" />
      </View>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>{months.map((m) => <Chip key={m} label={monthLabel(m)} selected={m === month} onPress={() => setMonth(m)} />)}</View>
      {err ? <ErrorView message={err} onRetry={load} /> : !d ? <Loading /> : (
        <>
          <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
            <Tile tone="sage" label="Spent (excl. GST)" value={money(d.excl_gst)} />
            <Tile label="GST paid" value={money(d.gst)} sub="claimable as input credit" />
            <Tile label="Total paid" value={money(d.total)} />
          </View>
          {d.by_category.map((c: any) => (
            <View key={c.category} style={{ gap: 3 }}>
              <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T v="small">{c.label}</T><T v="small" weight="semibold">{money(c.amount)}</T></View>
              <Bar pct={d.excl_gst ? (c.amount / d.excl_gst) * 100 : 0} color={colors.warning} />
            </View>
          ))}
          {d.rows.length ? d.rows.map((x: any, i: number) => (
            <Card key={`${x.id}-${x.date}-${i}`} testID={`expense-${x.id}`} onPress={() => x.auto ? toast("This salary comes from the partner's account. Change it on the partner's page.", "info") : setF({ id: x.id, date: x.start_date, category: x.category, description: x.description, amount: String(x.amount), gst_rate: x.gst_rate, itc: x.itc, payee: x.payee || "", method: x.method, repeat: x.repeat, end_date: x.end_date || "", note: x.note || "" })} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <View style={{ flex: 1, gap: 2 }}>
                <T weight="semibold" numberOfLines={1}>{x.description}</T>
                <T v="caption" color={colors.muted}>{(d.categories.find((c: any) => c.id === x.category) || {}).label} · {x.date}{x.payee ? ` · ${x.payee}` : ""}</T>
              </View>
              {x.auto ? <Badge label="From partner" status="active" /> : null}
              {x.recurring ? <Badge label="Monthly" status="active" /> : null}
              <View style={{ alignItems: "flex-end" }}><T weight="bold">{money(x.total)}</T>{x.gst ? <T v="caption" color={colors.muted}>incl. GST {money(x.gst)}</T> : null}{x.tds_pct ? <T v="caption" color={colors.muted}>TDS {x.tds_pct}% {money(x.tds_amount)} withheld</T> : null}</View>
            </Card>
          )) : <Empty icon="receipt" title="No expenses this month" text="Add rent, salaries, software, ads and other costs so profit is accurate." />}
        </>
      )}
      <Sheet visible={!!f} onClose={() => setF(null)} title={f?.id ? "Edit expense" : "Add expense"} testID="expense-sheet">
        {f ? (
          <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled">
          <View style={{ gap: space.md }}>
            <Input label="Date (YYYY-MM-DD)" value={f.date} onChangeText={set("date")} maxLength={10} testID="expense-date" />
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{(d?.categories || []).map((c: any) => <Chip key={c.id} label={c.label} selected={f.category === c.id} onPress={() => set("category")(c.id)} />)}</View>
            <Input label="What was it for?" value={f.description} onChangeText={set("description")} maxLength={120} testID="expense-description" />
            <Input label="Amount ₹ (before GST)" value={f.amount} onChangeText={(v: string) => set("amount")(v.replace(/[^0-9.]/g, ""))} keyboardType="decimal-pad" testID="expense-amount" />
            <T v="label" color={colors.muted}>GST ON IT</T>
            <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>{GST_RATES.map((r) => <Chip key={r} label={`${r}%`} selected={f.gst_rate === r} onPress={() => set("gst_rate")(r)} />)}</View>
            {f.gst_rate ? <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}><T style={{ flex: 1 }}>Claim this GST as input credit</T><Switch value={f.itc} onValueChange={set("itc")} trackColor={{ true: colors.brandPrimary, false: colors.border }} /></View> : null}
            <Input label="Paid to (optional)" value={f.payee} onChangeText={set("payee")} maxLength={80} />
            <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>{METHODS.map((m) => <Chip key={m} label={m.toUpperCase()} selected={f.method === m} onPress={() => set("method")(m)} />)}</View>
            <T v="label" color={colors.muted}>HOW OFTEN</T>
            <View style={{ flexDirection: "row", gap: space.sm }}><Chip label="One-time" selected={f.repeat === "none"} onPress={() => set("repeat")("none")} /><Chip label="Every month" selected={f.repeat === "monthly"} onPress={() => set("repeat")("monthly")} testID="expense-monthly" /></View>
            {f.repeat === "monthly" ? <Input label="Stops on (optional, YYYY-MM-DD)" value={f.end_date} onChangeText={set("end_date")} maxLength={10} /> : null}
            <Input label="Note (optional)" value={f.note} onChangeText={set("note")} maxLength={300} />
            <Button title={f.id ? "Save changes" : "Add expense"} disabled={bad} loading={busy} onPress={save} testID="expense-save" />
            {f.id ? <Button variant="danger" title={f.repeat === "monthly" ? "Remove this recurring expense" : "Delete"} onPress={remove} testID="expense-delete" /> : null}
          </View>
          </KeyboardAwareScrollView>
        ) : null}
      </Sheet>
    </View>
  );
}
