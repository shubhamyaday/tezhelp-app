import React, { useState } from "react";
import { Platform, ScrollView, View } from "react-native";

import { api, BACKEND_URL, loadToken, money as rupees } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Input, Loading, Sheet, T, toast } from "@/src/ui";
import { MonthNav, monthLabel, shiftMonth, ym } from "./monthNav";
import { useLoad } from "./useLoad";

type P = { tick: number; go: (s: string) => void };
const money = (n: number) => (n < 0 ? "-" : "") + rupees(Math.abs(n));
const STATUS: Record<string, string> = { draft: "Draft", issued: "Sent", paid: "Paid", void: "Void" };
const METHODS = ["bank", "upi", "cheque", "cash", "other"];

async function downloadPdf(inv: any) {
  if (Platform.OS !== "web") return toast("Open the web dashboard to download invoice PDFs.", "error");
  try {
    const token = await loadToken();
    const r = await fetch(`${BACKEND_URL}/api/admin/b2b/invoices/${inv.id}/pdf`, { headers: { Authorization: `Bearer ${token}` } });
    if (!r.ok) throw new Error("Could not make the PDF");
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a");
    a.href = url; a.download = `${(inv.number || "draft-invoice").replace(/\//g, "-")}.pdf`; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  } catch (e: any) { toast(e.message, "error"); }
}

function BusinessSheet({ onClose }: { onClose: () => void }) {
  const q = useLoad<any>("/admin/b2b/business", []);
  const [f, setF] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const v = f || q.data;
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!v) return <Loading />;
  const set = (k: string) => (t: string) => setF({ ...v, [k]: t });
  const save = async () => {
    setBusy(true);
    try { await api("/admin/b2b/business", { method: "PUT", body: v }); toast("Saved"); onClose(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      <T>These details print at the top of every invoice. The first two digits of the GSTIN decide whether clients are charged CGST and SGST or IGST.</T>
      <Input label="Business name" value={v.business_name} onChangeText={set("business_name")} />
      <Input label="GSTIN" value={v.business_gstin} onChangeText={set("business_gstin")} autoCapitalize="characters" />
      <Input label="Address" value={v.business_address} onChangeText={set("business_address")} multiline />
      <Button title="Save" loading={busy} onPress={save} />
    </ScrollView>
  );
}

function PaySheet({ inv, onClose, onDone }: { inv: any; onClose: () => void; onDone: () => void }) {
  const [amount, setAmount] = useState(String(inv.balance));
  const [tds, setTds] = useState("");
  const [method, setMethod] = useState("bank");
  const [ref, setRef] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try { await api(`/admin/b2b/invoices/${inv.id}/pay`, { body: { amount: Number(amount), tds: Number(tds) || 0, method, reference: ref } }); toast("Payment recorded"); onDone(); onClose(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      <T>Balance to collect: <T weight="bold">{money(inv.balance)}</T></T>
      <Input label="Amount received (₹)" value={amount} onChangeText={setAmount} keyboardType="numeric" testID="pay-amount" />
      <Input label="TDS the client deducted (₹)" value={tds} onChangeText={setTds} keyboardType="numeric" />
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{METHODS.map((m) => <Chip key={m} label={m.toUpperCase()} selected={method === m} onPress={() => setMethod(m)} />)}</View>
      <Input label="Reference (UTR or cheque number)" value={ref} onChangeText={setRef} />
      <Button title="Record payment" loading={busy} onPress={save} testID="pay-save" />
    </ScrollView>
  );
}

function Detail({ id, onClose, onDone }: { id: string; onClose: () => void; onDone: () => void }) {
  const { colors } = useTheme();
  const q = useLoad<any>(`/admin/b2b/invoices/${id}`, [id]);
  const [pay, setPay] = useState(false);
  const [busy, setBusy] = useState(false);
  const [desc, setDesc] = useState("");
  const [amt, setAmt] = useState("");
  const [reason, setReason] = useState("");
  const [voiding, setVoiding] = useState(false);
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  const i = q.data;
  const act = async (fn: () => Promise<any>, msg: string) => {
    setBusy(true);
    try { await fn(); toast(msg); await q.load(); onDone(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const extras = i.extra_lines || [];
  const saveExtras = (list: any[]) => act(() => api(`/admin/b2b/invoices/${id}`, { method: "PUT", body: { extra_lines: list } }), "Updated");
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
        <Badge label={STATUS[i.status]} />{i.overdue ? <Badge label="Overdue" /> : null}
        <T color={colors.muted}>{i.number || "No number until issued"}</T>
      </View>
      <T v="h2">{i.client_name}</T>
      <T color={colors.muted}>{monthLabel(i.month)} · {i.client_gstin ? `GSTIN ${i.client_gstin}` : "No GSTIN on file"}</T>
      {i.status === "draft" && !i.client_gstin ? <T v="caption" color={colors.warning}>This client has no GSTIN. Add it under Clients & sites if they are GST registered.</T> : null}

      <Card style={{ gap: space.sm }}>
        {i.lines.map((l: any, n: number) => (
          <View key={n} style={{ flexDirection: "row", gap: space.sm }}>
            <T style={{ flex: 1 }} color={l.kind === "credit" ? colors.warning : colors.onSurface}>{l.description}</T>
            <T weight="bold">{money(l.amount)}</T>
          </View>
        ))}
        <View style={{ height: 1, backgroundColor: colors.border }} />
        <View style={{ flexDirection: "row" }}><T style={{ flex: 1 }} color={colors.muted}>Subtotal</T><T>{money(i.subtotal)}</T></View>
        {i.intra_state ? <>
          <View style={{ flexDirection: "row" }}><T style={{ flex: 1 }} color={colors.muted}>CGST 9%</T><T>{money(i.cgst)}</T></View>
          <View style={{ flexDirection: "row" }}><T style={{ flex: 1 }} color={colors.muted}>SGST 9%</T><T>{money(i.sgst)}</T></View>
        </> : <View style={{ flexDirection: "row" }}><T style={{ flex: 1 }} color={colors.muted}>IGST 18%</T><T>{money(i.igst)}</T></View>}
        {i.round_off ? <View style={{ flexDirection: "row" }}><T style={{ flex: 1 }} color={colors.muted}>Round off</T><T>{money(i.round_off)}</T></View> : null}
        <View style={{ flexDirection: "row" }}><T v="h3" style={{ flex: 1 }}>Total</T><T v="h3">{money(i.total)}</T></View>
        {i.status !== "draft" ? <View style={{ flexDirection: "row" }}><T style={{ flex: 1 }} color={colors.muted}>Balance</T><T weight="bold" color={i.balance ? colors.warning : colors.success}>{money(i.balance)}</T></View> : null}
      </Card>

      {i.status === "draft" ? (
        <Card style={{ gap: space.sm }}>
          <T v="label">Adjust this draft</T>
          {i.service_days.missed ? <Chip label={i.waive_credit ? "Credit waived (tap to apply)" : `Credit for ${i.service_days.missed} missed day(s) applied (tap to waive)`} selected={!i.waive_credit} onPress={() => act(() => api(`/admin/b2b/invoices/${id}`, { method: "PUT", body: { waive_credit: !i.waive_credit } }), "Updated")} /> : null}
          {extras.map((e: any, n: number) => <View key={n} style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}><T style={{ flex: 1 }}>{e.description}: {money(e.amount)}</T><Button small variant="danger" title="Remove" onPress={() => saveExtras(extras.filter((_: any, j: number) => j !== n))} /></View>)}
          <Input label="Extra line, e.g. Deep clean" value={desc} onChangeText={setDesc} />
          <Input label="Amount before GST (₹, negative for a discount)" value={amt} onChangeText={setAmt} keyboardType="numbers-and-punctuation" />
          <Button small variant="light" icon="plus" title="Add line" onPress={() => { if (!desc.trim() || !Number(amt)) return toast("Add a description and an amount.", "error"); saveExtras([...extras, { description: desc, amount: Number(amt) }]).then(() => { setDesc(""); setAmt(""); }); }} />
          <Button small variant="outline" title="Rebuild from latest data" loading={busy} onPress={() => act(() => api("/admin/b2b/invoices/generate", { body: { client_id: i.client_id, month: i.month } }), "Rebuilt")} />
        </Card>
      ) : null}

      {i.payments?.length ? <View style={{ gap: 2 }}><T v="label">Payments</T>{i.payments.map((p: any, n: number) => <T key={n} v="caption" color={colors.muted}>{p.date} · {money(p.amount)}{p.tds ? ` + ${money(p.tds)} TDS` : ""} · {p.method.toUpperCase()}{p.reference ? ` · ${p.reference}` : ""}</T>)}</View> : null}
      {i.status === "issued" || i.status === "paid" ? <T v="caption" color={colors.muted}>Issued {i.issued_on} · due {i.due_date}</T> : null}

      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
        {i.status === "draft" ? <Button title="Issue invoice" loading={busy} onPress={() => act(() => api(`/admin/b2b/invoices/${id}/issue`, { body: {} }), "Invoice issued")} testID="invoice-issue" /> : null}
        {i.status === "issued" ? <Button title="Record payment" onPress={() => setPay(true)} testID="invoice-pay" /> : null}
        <Button variant="outline" icon="download" title="PDF" onPress={() => downloadPdf(i)} />
        {i.status === "draft" || (i.status === "issued" && !i.paid_amount) ? <Button variant="danger" title={i.status === "draft" ? "Discard" : "Void"} onPress={() => setVoiding(true)} /> : null}
      </View>
      {voiding ? <Card style={{ gap: space.sm }}><Input label="Why? (needed)" value={reason} onChangeText={setReason} /><Button small variant="danger" title="Confirm" loading={busy} onPress={() => act(async () => { await api(`/admin/b2b/invoices/${id}/void`, { body: { reason } }); setVoiding(false); }, "Done")} /></Card> : null}
      <Sheet visible={pay} onClose={() => setPay(false)} title="Record payment"><PaySheet inv={i} onClose={() => setPay(false)} onDone={() => { q.load(); onDone(); }} /></Sheet>
    </ScrollView>
  );
}

export function BillingSection({ tick }: P) {
  const { colors } = useTheme();
  const [month, setMonth] = useState(shiftMonth(ym(new Date()), 0));
  const [open, setOpen] = useState("");
  const [biz, setBiz] = useState(false);
  const [busy, setBusy] = useState("");
  const inv = useLoad<any>(`/admin/b2b/invoices?month=${month}`, [month, tick]);
  const clients = useLoad<any[]>("/admin/b2b/clients", [tick]);
  if (inv.error) return <ErrorView message={inv.error} onRetry={inv.load} />;
  if (!inv.data || !clients.data) return <Loading />;
  const t = inv.data.totals;
  const billed = new Set(inv.data.invoices.filter((x: any) => x.status !== "void").map((x: any) => x.client_id));
  const ready = clients.data.filter((c) => ["trial", "active"].includes(c.status) && c.monthly_fee > 0 && !billed.has(c.id));
  const make = async (cid: string) => {
    setBusy(cid);
    try { const r = await api("/admin/b2b/invoices/generate", { body: { client_id: cid, month } }); await inv.load(); setOpen(r.id); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: space.sm }}>
        <MonthNav month={month} onChange={setMonth} />
        <Button small variant="light" title="Business details" onPress={() => setBiz(true)} testID="billing-business" />
      </View>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
        <Badge label={`Billed ${money(t.billed)}`} /><Badge label={`Collected ${money(t.collected)}`} /><Badge label={`To collect ${money(t.outstanding)}`} />{t.overdue ? <Badge label={`Overdue ${money(t.overdue)}`} /> : null}
      </View>

      {ready.length ? (
        <Card tone="sage" style={{ gap: space.sm }}>
          <T v="label">Ready to invoice for {monthLabel(month)}</T>
          {ready.map((c) => (
            <View key={c.id} style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
              <T style={{ flex: 1 }}>{c.name} <T color={colors.muted}>· {money(c.monthly_fee)}/month</T></T>
              <Button small title="Create invoice" loading={busy === c.id} onPress={() => make(c.id)} testID={`bill-${c.id}`} />
            </View>
          ))}
        </Card>
      ) : null}

      {!inv.data.invoices.length ? <Empty icon="receipt" title="No invoices this month" text="Create one from the list above. The fee, any credit for missed days, and billable repairs are filled in for you." /> : inv.data.invoices.map((x: any) => (
        <Card key={x.id} onPress={() => setOpen(x.id)} style={{ gap: 2 }} testID={`invoice-${x.id}`}>
          <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
            <T v="h3" style={{ flex: 1 }}>{x.client_name}</T>
            <Badge label={x.overdue ? "Overdue" : STATUS[x.status]} />
          </View>
          <T color={colors.muted}>{x.number || "Draft"} · Total {money(x.total)}{x.balance ? ` · Balance ${money(x.balance)}` : ""}</T>
        </Card>
      ))}
      <Sheet visible={!!open} onClose={() => setOpen("")} title="Invoice">{open ? <Detail id={open} onClose={() => setOpen("")} onDone={inv.load} /> : null}</Sheet>
      <Sheet visible={biz} onClose={() => setBiz(false)} title="Business details">{biz ? <BusinessSheet onClose={() => setBiz(false)} /> : null}</Sheet>
    </View>
  );
}
