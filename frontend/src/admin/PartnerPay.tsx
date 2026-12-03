import React, { useEffect, useState } from "react";
import { View } from "react-native";

import { api, fmtDate, money } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Chip, Input, Loading, Row, T, toast } from "@/src/ui";

/** Admin: what a part-time partner has earned, record a payout, add a bonus or deduction. */
export default function PartnerPay({ pid }: { pid: string }) {
  const { colors } = useTheme();
  const [d, setD] = useState<any>(null);
  const [method, setMethod] = useState("upi");
  const [ref, setRef] = useState("");
  const [adj, setAdj] = useState({ amount: "", reason: "" });
  const [busy, setBusy] = useState("");
  const load = () => api(`/admin/partners/${pid}/earnings`).then(setD).catch((e) => toast(e.message, "error"));
  useEffect(() => { load(); }, [pid]);
  if (!d) return <Loading />;
  const run = async (key: string, path: string, body: any, ok: string) => {
    setBusy(key);
    try { await api(`/admin/partners/${pid}/${path}`, { method: "POST", body }); toast(ok); setRef(""); setAdj({ amount: "", reason: "" }); load(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  return (
    <Card style={{ gap: space.sm }} testID="partner-pay-card">
      <T v="h3">Earnings (paid per job)</T>
      <View style={{ flexDirection: "row", gap: space.md }}>
        <View style={{ flex: 1 }}><T v="caption" color={colors.muted}>This month</T><T v="h3">{money(d.earned_month)}</T></View>
        <View style={{ flex: 1 }}><T v="caption" color={colors.muted}>Due now</T><T v="h3">{money(d.due)}</T></View>
        <View style={{ flex: 1 }}><T v="caption" color={colors.muted}>Paid so far</T><T v="h3">{money(d.paid_total)}</T></View>
      </View>
      {d.jobs.slice(0, 15).map((j: any) => <Row key={j.booking_id} label={`${j.service_name} · ${fmtDate(j.date)}${j.paid ? " · paid" : ""}`} value={money(j.amount)} />)}
      {d.adjustments.map((a: any) => <Row key={a.id} label={`Adjustment: ${a.reason}`} value={money(a.amount)} />)}
      {d.due > 0 ? (
        <View style={{ gap: space.sm, borderTopWidth: 1, borderTopColor: colors.border, paddingTop: space.sm }}>
          <T v="label" color={colors.muted}>RECORD A PAYMENT OF {money(d.due)}</T>
          <View style={{ flexDirection: "row", gap: space.sm }}>{["upi", "bank", "cash"].map((m) => <Chip key={m} label={m.toUpperCase()} selected={method === m} onPress={() => setMethod(m)} />)}</View>
          <Input label="Reference (UTR / receipt no.)" value={ref} onChangeText={setRef} maxLength={60} testID="partner-payout-ref" />
          <Button title={`Mark ${money(d.due)} as paid`} disabled={ref.trim().length < 3} loading={busy === "pay"} onPress={() => run("pay", "payouts", { method, reference: ref.trim() }, "Payment recorded")} testID="partner-payout-confirm" />
        </View>
      ) : null}
      <View style={{ gap: space.sm, borderTopWidth: 1, borderTopColor: colors.border, paddingTop: space.sm }}>
        <T v="label" color={colors.muted}>BONUS OR DEDUCTION (use a minus for a deduction)</T>
        <Input label="Amount ₹" value={adj.amount} onChangeText={(v) => setAdj({ ...adj, amount: v.replace(/[^0-9.-]/g, "") })} keyboardType="numbers-and-punctuation" />
        <Input label="Reason" value={adj.reason} onChangeText={(v) => setAdj({ ...adj, reason: v })} maxLength={200} />
        <Button small variant="secondary" title="Add to next payout" disabled={!Number(adj.amount) || adj.reason.trim().length < 3} loading={busy === "adj"} onPress={() => run("adj", "adjustments", { amount: Number(adj.amount), reason: adj.reason.trim() }, "Added")} />
      </View>
      {d.payouts.length ? <><T v="h3">Past payments</T>{d.payouts.map((p: any) => <Row key={p.id} label={`${fmtDate(p.paid_at.slice(0, 10))} · ${p.method.toUpperCase()} · ${p.reference}`} value={money(p.amount)} />)}</> : null}
    </Card>
  );
}
