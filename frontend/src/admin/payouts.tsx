import React, { useRef, useState } from "react";
import { ScrollView, View } from "react-native";

import { api, fmtDate } from "@/src/api";
import { Split, Table } from "@/src/admin/split";
import { space, useTheme } from "@/src/theme";
import { useWide } from "@/src/useWide";
import { Button, Card, Chip, Empty, ErrorView, Input, Loading, Row, T, toast } from "@/src/ui";
import { VendorLedger } from "./money";
import { useLoad } from "./sections";

type P = { tick: number; go: (s: string) => void };
const rs = (n: any) => (n == null ? "—" : `${n < 0 ? "-" : ""}₹${Math.abs(Number(n)).toLocaleString("en-IN")}`);
const LABEL: Record<string, string> = { on_hold: "On hold", processing: "Processing", due: "Due", clear: "Up to date" };
const newKey = () => `pay-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
const JOB: Record<string, string> = { upcoming: "Booked", in_progress: "In progress", awaiting_customer: "Awaiting customer", hold_refund: "Refund hold", hold_redo: "Re-do window", due: "Due", processing: "Processing", paid: "Paid" };

/** Everything for one payee: start a payment, mark it paid or failed, hold/release. Vendors keep their full ledger (adjustments, CSV) below. */
function PayeeDetail({ kind, id, onChanged }: { kind: string; id: string; onChanged: () => void }) {
  const { colors } = useTheme();
  const d = useLoad<any>(`/admin/payouts/${kind}/${id}`, [kind, id]);
  const key = useRef(newKey());
  const [method, setMethod] = useState("upi");
  const [ref, setRef] = useState("");
  const [why, setWhy] = useState("");
  const [busy, setBusy] = useState("");
  if (d.error) return <ErrorView message={d.error} onRetry={d.load} />;
  if (!d.data) return <Loading />;
  const x = d.data;
  const processing = x.history.filter((h: any) => (h.status || "paid") === "processing");
  const done = async (label: string) => { toast(label); setRef(""); setWhy(""); key.current = newKey(); d.load(); onChanged(); };
  const run = async (name: string, fn: () => Promise<any>, ok: string) => {
    setBusy(name);
    try { await fn(); await done(ok); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const start = (status: "paid" | "processing") => run(status, () => kind === "vendor"
    ? api("/admin/vendor-payouts", { method: "POST", body: { vendor_id: id, method, reference: ref.trim(), status, idempotency_key: key.current } })
    : api(`/admin/partners/${id}/payouts`, { method: "POST", body: { method, reference: ref.trim(), status } }), status === "paid" ? "Marked paid — they've been told" : "Marked processing — they've been told");
  return (
    <ScrollView contentContainerStyle={{ padding: space.md, gap: space.md }} testID="payout-hub-detail">
      <Card style={{ gap: 2 }}>
        <T v="h3">{x.name}</T>
        <T v="caption" color={colors.muted}>{kind === "vendor" ? "Vendor" : "Part-time partner"} · {x.mobile}</T>
        <Row label="To pay now" value={rs(x.due)} />
        {x.hold ? <T v="small" color={colors.error}>On hold: {x.hold}</T> : null}
      </Card>

      {processing.map((p: any) => (
        <Card key={p.id} style={{ gap: space.sm }} testID="payout-processing">
          <T v="h3">{rs(p.amount ?? p.amount_inr)} is being sent</T>
          <T v="caption" color={colors.muted}>{p.method.toUpperCase()} · started {fmtDate((p.started_at || "").slice(0, 10))}</T>
          <Input label="Reference (UTR / transaction id)" value={ref} onChangeText={setRef} maxLength={60} testID="payout-paid-ref" />
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Button title="Mark paid" disabled={ref.trim().length < 3} loading={busy === "ok" + p.id} style={{ flex: 1 }}
              onPress={() => run("ok" + p.id, () => api(`/admin/payouts/${kind}/${p.id}/paid`, { method: "POST", body: { reference: ref.trim() } }), "Marked paid — they've been told")} />
            <Button variant="danger" title="Failed" disabled={why.trim().length < 3} loading={busy === "bad" + p.id}
              onPress={() => run("bad" + p.id, () => api(`/admin/payouts/${kind}/${p.id}/fail`, { method: "POST", body: { reason: why.trim() } }), "Marked failed — back to due")} />
          </View>
          <Input label="Reason (only needed if it failed)" value={why} onChangeText={setWhy} maxLength={200} />
        </Card>
      ))}

      {x.due > 0 && !x.hold && !processing.length ? (
        <Card style={{ gap: space.sm }} testID="payout-hub-form">
          <T v="h3">Pay {rs(x.due)}</T>
          <T v="caption" color={colors.muted}>Choose how you're paying. "Processing" tells them it's on its way; "Paid" needs the bank reference and closes it. This does not move money itself.</T>
          <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>{(kind === "vendor" ? ["upi", "bank", "cash", "other"] : ["upi", "bank", "cash"]).map((m) => <Chip key={m} label={m.toUpperCase()} selected={method === m} onPress={() => setMethod(m)} />)}</View>
          <Input label="Reference (UTR / transaction id)" value={ref} onChangeText={setRef} maxLength={60} testID="payout-hub-ref" />
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Button variant="outline" title="Mark processing" loading={busy === "processing"} onPress={() => start("processing")} style={{ flex: 1 }} testID="payout-hub-processing" />
            <Button title="Mark paid" disabled={ref.trim().length < 3} loading={busy === "paid"} onPress={() => start("paid")} style={{ flex: 1 }} testID="payout-hub-paid" />
          </View>
        </Card>
      ) : null}

      <Card style={{ gap: space.sm }}>
        <T v="h3">{x.hold ? "Payouts are on hold" : "Hold payouts"}</T>
        {x.hold ? (
          <Button variant="outline" title="Release hold" loading={busy === "rel"} onPress={() => run("rel", () => api(`/admin/payouts/${kind}/${id}/release`, { method: "POST" }), "Hold released — they've been told")} />
        ) : (
          <>
            <Input label="Reason (they will see this)" value={why} onChangeText={setWhy} maxLength={200} testID="payout-hold-reason" />
            <Button variant="outline" title="Put on hold" disabled={why.trim().length < 3} loading={busy === "hold"} onPress={() => run("hold", () => api(`/admin/payouts/${kind}/${id}/hold`, { method: "POST", body: { reason: why.trim() } }), "On hold — they've been told")} />
          </>
        )}
      </Card>

      <Card style={{ gap: space.sm }}>
        <T v="h3">Jobs</T>
        {x.jobs.length ? x.jobs.slice(0, 40).map((j: any) => (
          <View key={j.id} style={{ flexDirection: "row", gap: space.sm }}>
            <View style={{ flex: 1 }}><T v="small" weight="semibold" numberOfLines={1}>{j.title}</T><T v="caption" color={colors.muted}>{JOB[j.state] || j.state}{j.code ? ` · ${j.code}` : ""}</T></View>
            <T v="small" weight="semibold">{rs(j.amount)}</T>
          </View>
        )) : <T v="caption" color={colors.muted}>No jobs yet.</T>}
      </Card>

      {x.history.length ? (
        <Card style={{ gap: 4 }}>
          <T v="h3">Payment history</T>
          {x.history.map((p: any) => (
            <T key={p.id} v="small">{fmtDate((p.paid_at || p.started_at || "").slice(0, 10))} · {rs(p.amount)} · {p.method.toUpperCase()} · {(p.status || "paid") === "paid" ? `paid, ref ${p.reference}` : p.status === "failed" ? `failed (${p.failed_reason || ""})` : "processing"}</T>
          ))}
        </Card>
      ) : null}
      {kind === "vendor" ? <T v="caption" color={colors.muted}>Need to add a deduction or bonus, or download a CSV? Use the vendor ledger below.</T> : null}
      {kind === "vendor" ? <VendorLedger id={id} onChanged={() => { d.load(); onChanged(); }} /> : null}
    </ScrollView>
  );
}

export function PayoutHub({ tick }: P) {
  const { colors } = useTheme();
  const wide = useWide();
  const { data, error, load } = useLoad<any>("/admin/payouts/hub", [tick]);
  const [sel, setSel] = useState<any>(null);
  const [kind, setKind] = useState("all");
  const [st, setSt] = useState("all");
  if (error) return <ErrorView message={error} onRetry={load} />;
  if (!data) return <Loading />;
  const t = data.totals;
  const rows = data.payees.filter((r: any) => (kind === "all" || r.kind === kind) && (st === "all" || r.status === st)).map((r: any) => ({ ...r, key: `${r.kind}:${r.id}` }));
  const table = rows.length ? (
    <Table rows={rows.map((r: any) => ({ ...r, id: r.key }))} selectedId={sel?.key} onSelect={setSel} edge={(r: any) => r.status === "due" || r.status === "on_hold"}
      cols={[
        { key: "n", label: "Payee", flex: 1.6, render: (r: any) => <View style={{ gap: 2 }}><T weight="semibold">{r.name}</T><T v="caption" color={colors.muted}>{r.kind === "vendor" ? "Vendor" : "Part-time partner"} · {r.mobile}</T></View> },
        { key: "s", label: "Status", flex: 0.9, render: (r: any) => <T v="small" weight="semibold" color={r.status === "on_hold" ? colors.error : undefined}>{LABEL[r.status]}</T> },
        { key: "d", label: "To pay", flex: 0.9, render: (r: any) => <T weight="semibold">{rs(r.due)}</T> },
        { key: "p", label: "Processing", flex: 0.9, render: (r: any) => <T v="small">{rs(r.processing)}</T> },
        { key: "j", label: "Jobs due", flex: 0.6, render: (r: any) => <T v="small">{r.jobs_due}</T> },
        { key: "l", label: "Last paid", flex: 0.9, render: (r: any) => <T v="small">{r.last_paid_at ? fmtDate(r.last_paid_at.slice(0, 10)) : "—"}</T> },
      ]} />
  ) : null;
  const detail = (r: any) => <PayeeDetail key={r.key} kind={r.kind} id={r.id} onChanged={load} />;
  return (
    <View style={{ gap: space.md }} testID="payout-hub">
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        {[["Owed to vendors", t.vendor_due], ["Owed to partners", t.partner_due], ["Being sent", t.processing], ["Paid so far", t.paid_total]].map(([l, v]: any) => (
          <Card key={l} tone={l === "Owed to vendors" ? "sage" : undefined} style={{ flex: 1, minWidth: 140, gap: 2 }}><T v="caption" color={colors.muted}>{l}</T><T v="h3">{rs(v)}</T></Card>
        ))}
      </View>
      {t.on_hold ? <T v="small" color={colors.error}>{t.on_hold} payee(s) on hold.</T> : null}
      <T v="caption" color={colors.muted}>Vendors and part-time partners in one place. Pay them outside the app, then mark the payout processing or paid here. They are notified at each step and see it under Earnings in their app.</T>
      <View style={{ flexDirection: "row", gap: space.xs, flexWrap: "wrap" }}>
        {[["all", "Everyone"], ["vendor", "Vendors"], ["partner", "Partners"]].map(([k, l]) => <Chip key={k} label={l} selected={kind === k} onPress={() => setKind(k)} />)}
        {[["all", "Any status"], ["due", "Due"], ["processing", "Processing"], ["on_hold", "On hold"], ["clear", "Up to date"]].map(([k, l]) => <Chip key={k} label={l} selected={st === k} onPress={() => setSt(k)} />)}
      </View>
      {!rows.length ? <Empty icon="wallet" title="Nobody here yet" text="Vendors with paid jobs and part-time partners with completed jobs show up here." /> : wide ? (
        <Split list={table} detail={sel ? detail(sel) : null} onClose={() => setSel(null)} title={sel?.name || ""} />
      ) : sel ? (
        <View style={{ gap: space.sm }}><Button small variant="ghost" icon="chevron-left" title="All payouts" onPress={() => setSel(null)} style={{ alignSelf: "flex-start" }} />{detail(sel)}</View>
      ) : rows.map((r: any) => (
        <Card key={r.key} onPress={() => setSel(r)} style={{ gap: 2 }}>
          <View style={{ flexDirection: "row", gap: space.sm }}><T v="h3" style={{ flex: 1 }}>{r.name}</T><T weight="semibold">{rs(r.due)}</T></View>
          <T v="caption" color={colors.muted}>{r.kind === "vendor" ? "Vendor" : "Partner"} · {LABEL[r.status]}{r.processing ? ` · ${rs(r.processing)} sending` : ""}</T>
        </Card>
      ))}
    </View>
  );
}
