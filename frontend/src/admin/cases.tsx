import React, { useState } from "react";
import { View } from "react-native";

import { api, fmtDateTime } from "@/src/api";
import { Split, Table } from "@/src/admin/split";
import { prettyCategory } from "@/src/te/types";
import { space, useTheme } from "@/src/theme";
import { useWide } from "@/src/useWide";
import { Badge, Button, Card, Chip, Empty, ErrorView, Input, Loading, Row, T, toast } from "@/src/ui";
import { useLoad } from "./sections";

type P = { tick: number; go: (s: string) => void };
export const STAGE: Record<string, string> = { no_vendors: "No vendors yet", awaiting_quotes: "Waiting for quotes", quotes_in: "Quotes in", won: "Booked", started: "In progress", work_done: "Done, awaiting customer", confirmed: "Completed", redo_requested: "Re-do requested" };
const FILTERS = ["", "awaiting_quotes", "quotes_in", "won", "started", "work_done", "redo_requested", "confirmed"];
const inr = (n: any) => (n == null ? "—" : `₹${Number(n).toLocaleString("en-IN")}`);
const when = (t: string) => fmtDateTime(t);
const ACTOR: Record<string, string> = { customer: "Customer", vendor: "Vendor", admin: "Admin", system: "System", agent: "Tez" };

function CaseDetail({ id }: { id: string }) {
  const { colors } = useTheme();
  const d = useLoad<any>(`/admin/cases/${id}`, [id]);
  const [reason, setReason] = useState("");
  if (d.error) return <ErrorView message={d.error} onRetry={d.load} />;
  if (!d.data) return <Loading />;
  const { request: r, customer: c, leads, events } = d.data;
  const job = leads.find((l: any) => ["won", "started", "work_done", "confirmed", "redo_requested"].includes(l.status));
  const forceStart = async () => {
    try { await api(`/admin/vendor-leads/${job.id}/force-start`, { method: "POST", body: { reason } }); toast("Job started with an override"); setReason(""); d.load(); }
    catch (e: any) { toast(e.message, "error"); }
  };
  return (
    <View style={{ gap: space.md, padding: space.md }} testID="admin-case-detail">
      <Card style={{ gap: 4 }}>
        <T v="h3">{prettyCategory(r.category)}</T>
        <T>{r.description}</T>
        <Row label="Customer" value={`${c.name || "—"} · ${c.mobile || "—"}`} />
        <Row label="Request" value={r.request_id} />
      </Card>
      {leads.map((l: any) => (
        <Card key={l.id} style={{ gap: 3 }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <T weight="bold" style={{ flex: 1 }}>{l.business_name}</T>
            <Badge label={STAGE[l.status] || l.status} />
          </View>
          <T v="caption" color={colors.muted}>{l.stats.rating ? `★ ${l.stats.rating} (${l.stats.reviews})` : "New"} · {l.stats.completion_rate != null ? `${l.stats.completion_rate}% completed` : "no jobs yet"} · {l.mobile}</T>
          {l.quote ? <T v="small">Quote {inr(l.quote.amount_inr)}{l.payment ? ` · customer paid ${inr(l.payment.amount)} (TezHelp keeps ${inr(l.payment.amount - l.payment.quote_inr)})` : ""} · {l.quote.note}</T> : null}
          {l.booking_code ? <T v="caption" color={colors.muted}>{l.booking_code}{l.otp_state ? ` · start code ${l.otp_state.used ? "used" : l.otp_state.locked ? "LOCKED" : `unused (${l.otp_state.attempts} wrong tries)`}` : ""}</T> : null}
          {l.feedback ? <T v="small">Customer rated {l.feedback.rating}/5{l.feedback.comment ? `: ${l.feedback.comment}` : ""}</T> : null}
          {l.redo_reason ? <T v="small" color={colors.warning}>Re-do asked: {l.redo_reason}</T> : null}
        </Card>
      ))}
      {job?.status === "won" ? (
        <Card style={{ gap: space.sm }}>
          <T v="h3">Override start</T>
          <T v="caption" color={colors.muted}>Only if the customer can't give the code. Your name and reason go into the trail.</T>
          <Input label="Reason" value={reason} onChangeText={setReason} testID="admin-case-override-reason" />
          <Button small variant="secondary" title="Start without code" disabled={reason.trim().length < 5} onPress={forceStart} testID="admin-case-override" />
        </Card>
      ) : null}
      <Card style={{ gap: 6 }} testID="admin-case-trail">
        <T v="h3">Trail</T>
        {events.map((e: any) => (
          <View key={e.id} style={{ gap: 1 }}>
            <T v="caption" color={colors.muted}>{when(e.at)} · {ACTOR[e.actor] || e.actor}</T>
            <T v="small">{e.summary}</T>
          </View>
        ))}
      </Card>
    </View>
  );
}

export function CasesSection({ tick }: P) {
  const { colors } = useTheme();
  const wide = useWide();
  const [stage, setStage] = useState("");
  const [sel, setSel] = useState<any>(null);
  const { data, error, load } = useLoad<any[]>("/admin/cases", [tick]);
  const rows = (data || []).filter((r) => !stage || r.stage === stage);
  const table = rows.length ? (
    <Table rows={rows.map((r) => ({ ...r, id: r.request_id }))} selectedId={sel?.request_id} onSelect={setSel} edge={(r) => r.needs_attention}
      cols={[
        { key: "svc", label: "Service", flex: 1.5, render: (r) => <View style={{ gap: 2 }}><T weight="semibold">{prettyCategory(r.category)}</T><T v="caption" color={colors.muted}>{r.customer}</T></View> },
        { key: "stage", label: "Stage", flex: 1.4, render: (r) => <Badge label={STAGE[r.stage] || r.stage} status={r.needs_attention ? "paused" : undefined} /> },
        { key: "v", label: "Vendor", flex: 1.2, render: (r) => <T v="small">{r.vendor || `${r.quotes}/${r.vendors} quoted`}</T> },
        { key: "p", label: "Paid", flex: 0.8, render: (r) => <T v="small" weight="semibold">{inr(r.price_inr)}</T> },
        { key: "last", label: "Latest", flex: 2, render: (r) => <T v="caption" color={colors.muted} numberOfLines={2}>{r.last_event}</T> },
      ]} />
  ) : null;
  return (
    <View style={{ gap: space.md }}>
      <T v="caption" color={colors.muted}>Every request sent to vendors, with the full trail of quotes, payments, start codes, delays and re-dos. Rows with a green edge need your attention.</T>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        {FILTERS.map((s) => <Chip key={s} label={s ? STAGE[s] : "All"} selected={stage === s} onPress={() => setStage(s)} testID={`admin-cases-${s || "all"}`} />)}
      </View>
      {error ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !rows.length ? <Empty icon="inbox" title="No cases" text="Send a request to vendors from Tez requests and it shows up here." /> : wide ? (
        <Split list={table} detail={sel ? <CaseDetail key={sel.request_id} id={sel.request_id} /> : null} onClose={() => setSel(null)} title={sel ? prettyCategory(sel.category) : ""} />
      ) : sel ? (
        <View style={{ gap: space.sm }}><Button small variant="ghost" icon="chevron-left" title="All cases" onPress={() => setSel(null)} style={{ alignSelf: "flex-start" }} /><CaseDetail id={sel.request_id} /></View>
      ) : rows.map((r) => (
        <Card key={r.request_id} onPress={() => setSel(r)} testID={`admin-case-${r.request_id}`} style={{ gap: 3 }}>
          <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}><T v="h3" style={{ flex: 1 }}>{prettyCategory(r.category)}</T><Badge label={STAGE[r.stage] || r.stage} /></View>
          <T v="small" color={colors.muted}>{r.customer} · {r.vendor || `${r.quotes}/${r.vendors} quoted`} · {inr(r.price_inr)}</T>
          <T v="caption" color={colors.muted}>{r.last_event}</T>
        </Card>
      ))}
    </View>
  );
}
