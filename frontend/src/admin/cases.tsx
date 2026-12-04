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
export const STAGE: Record<string, string> = { reopened: "Provider dropped, re-quoting", cancelled: "Cancelled", vendor_cancelled: "Vendor cancelled", no_show: "Vendor no-show", no_vendors: "No vendors yet", awaiting_quotes: "Waiting for quotes", quotes_in: "Quotes in", won: "Booked", started: "In progress", work_done: "Done, awaiting customer", confirmed: "Completed", redo_requested: "Re-do requested" };
const FILTERS = ["", "awaiting_quotes", "quotes_in", "won", "started", "work_done", "redo_requested", "reopened", "cancelled", "confirmed"];
const inr = (n: any) => (n == null ? "—" : `₹${Number(n).toLocaleString("en-IN")}`);
const when = (t: string) => fmtDateTime(t);
const ACTOR: Record<string, string> = { customer: "Customer", vendor: "Vendor", admin: "Admin", system: "System", agent: "Tez" };

/** Who is doing a vendor job, how far they are, and any extra work waiting on TezHelp. */
function CrewExtras({ l, reload }: { l: any; reload: () => void }) {
  const { colors } = useTheme();
  const [opts, setOpts] = useState<any[] | null>(null);
  const live = ["won", "started", "redo_requested"].includes(l.status);
  const act = async (path: string, body: any, ok: string) => { try { await api(path, { method: "POST", body }); toast(ok); reload(); } catch (e: any) { toast(e.message, "error"); } };
  const photos = (l.photos || []) as any[];
  if (!live && !l.crew_name && !(l.extras || []).length) return null;
  return (
    <View style={{ gap: 4, marginTop: 4 }} testID={`admin-case-crew-${l.id}`}>
      <T v="small" weight="bold">{l.crew_name ? `Crew: ${l.crew_name}${l.crew_ack?.status === "pending" ? " (not accepted yet)" : l.progress ? ` · ${String(l.progress).replace(/_/g, " ")}` : ""}` : live ? "No crew assigned (the vendor may do it themselves)" : ""}</T>
      {photos.length ? <T v="caption" color={colors.muted}>{photos.filter((p) => p.kind === "before").length} before / {photos.filter((p) => p.kind === "after").length} after photo(s)</T> : null}
      {live ? (
        opts ? (
          <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
            {opts.length ? opts.map((o) => <Chip key={o.id} label={o.name} selected={l.crew_id === o.id} onPress={() => act(`/admin/vendor-leads/${l.id}/assign`, { crew_id: o.id }, `Assigned to ${o.name}`)} />) : <T v="caption" color={colors.muted}>This vendor has no active crew.</T>}
          </View>
        ) : <Button small variant="ghost" title="Assign or change crew" onPress={async () => { try { setOpts(await api(`/admin/vendor-leads/${l.id}/crew-options`)); } catch (e: any) { toast(e.message, "error"); } }} style={{ alignSelf: "flex-start" }} testID={`admin-case-crew-open-${l.id}`} />
      ) : null}
      {(l.extras || []).map((x: any) => (
        <View key={x.id} style={{ gap: 2, paddingVertical: 4, borderTopWidth: 1, borderTopColor: colors.border }}>
          <T v="small">Extra: {x.title} · vendor {inr(x.amount_inr)} · customer {inr(x.customer_price_inr)} · {String(x.status).replace(/_/g, " ")}</T>
          {x.comparison ? <T v="caption" color={colors.muted}>Original {inr(x.comparison.original_inr)}{x.comparison.ratio ? ` · ${Math.round(x.comparison.ratio * 100)}% of it` : ""} · {x.comparison.verdict}</T> : null}
          {x.status === "paid" ? <Button small variant="ghost" title="Refund this extra" onPress={() => act(`/admin/lead-extras/${x.id}/refund`, { reason: "Refunded by TezHelp" }, "Refund sent")} style={{ alignSelf: "flex-start" }} testID={`admin-lead-extra-refund-${x.id}`} /> : null}
          {x.status === "pending_admin" ? (
            <View style={{ flexDirection: "row", gap: space.sm }}>
              <Button small title="Let the customer decide" onPress={() => act(`/admin/lead-extras/${x.id}/decision`, { approve: true }, "Sent to the customer")} testID={`admin-lead-extra-ok-${x.id}`} />
              <Button small variant="danger" title="Reject" onPress={() => act(`/admin/lead-extras/${x.id}/decision`, { approve: false, note: "Not approved by TezHelp" }, "Rejected")} />
            </View>
          ) : null}
        </View>
      ))}
    </View>
  );
}

export function CaseDetail({ id }: { id: string }) {
  const { colors } = useTheme();
  const d = useLoad<any>(`/admin/cases/${id}`, [id]);
  const [reason, setReason] = useState("");
  if (d.error) return <ErrorView message={d.error} onRetry={d.load} />;
  if (!d.data) return <Loading />;
  const { request: r, customer: c, leads, events } = d.data;
  const job = leads.find((l: any) => ["won", "started", "work_done", "confirmed", "redo_requested"].includes(l.status));
  const act = async (path: string, body: any, ok: string) => {
    try { await api(`/admin/vendor-leads/${path}`, { method: "POST", body }); toast(ok); setReason(""); d.load(); }
    catch (e: any) { toast(e.message, "error"); }
  };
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
          {l.schedule ? <T v="small">Visit: {new Date(l.schedule.start_at).toLocaleString("en-IN", { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })} (arrival window {l.schedule.window_mins} min){l.reschedules ? ` · rescheduled ${l.reschedules}x` : ""}</T> : l.status === "won" ? <T v="small" color={colors.warning}>No time agreed yet</T> : null}
          {l.schedule_proposal ? <T v="caption" color={colors.muted}>Proposed by {l.schedule_proposal.by}: {l.schedule_proposal.date} {l.schedule_proposal.time}</T> : null}
          {l.cancel ? <T v="small" color={colors.warning}>Cancelled by {l.cancel.by}: {l.cancel.reason}</T> : null}
          {l.needs_admin ? <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center", flexWrap: "wrap" }}><Badge label="Needs attention" status="paused" /><Button small variant="ghost" title="Clear flag" onPress={() => act(`${l.id}/resolve`, {}, "Flag cleared")} testID={`admin-case-resolve-${l.id}`} /></View> : null}
          <CrewExtras l={l} reload={d.load} />
          {l.refund && l.refund.status !== "none" ? (
            <View style={{ gap: 4, marginTop: 4 }} testID={`admin-case-refund-${l.id}`}>
              <T v="small" weight="bold">{l.refund.status === "refunded" ? `Refunded ${inr(l.refund.amount_inr)}` : `Refund due ${inr(l.refund.due_inr)}${l.refund.fee_inr ? ` (fee ${inr(l.refund.fee_inr)} kept)` : ""}`}</T>
              {l.refund.status === "pending" ? <Button small title={`Approve refund of ${inr(l.refund.due_inr)}`} onPress={() => act(`${l.id}/refund`, {}, "Refund sent")} testID={`admin-case-refund-approve-${l.id}`} style={{ alignSelf: "flex-start" }} /> : null}
            </View>
          ) : null}
        </Card>
      ))}
      {job?.status === "won" ? (
        <Card style={{ gap: space.sm }}>
          <T v="h3">Start without code, or no-show</T>
          <T v="caption" color={colors.muted}>Use a reason for either action. Your name and the reason go into the trail.</T>
          <Input label="Reason" value={reason} onChangeText={setReason} testID="admin-case-override-reason" />
          <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
            <Button small variant="secondary" title="Start without code" disabled={reason.trim().length < 5} onPress={forceStart} testID="admin-case-override" />
            <Button small variant="danger" title="Mark vendor no-show" disabled={reason.trim().length < 5} onPress={() => act(`${job.id}/no-show`, { reason }, "Marked as no-show. Full refund is waiting for approval.")} testID="admin-case-noshow" />
          </View>
          <T v="caption" color={colors.muted}>No-show gives the customer a full refund to approve, reopens their other quotes, and counts against the vendor.</T>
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

const ACTION: Record<string, string> = { send_rfq: "Ask vendors for quotes", recommend: "Tell customer quotes are in", escalate: "Alert team when stuck", schedule_help: "Nudge both to settle a time", assign_partner: "Find a partner for a booking" };
const SKILL: Record<string, string> = { request_quotes: "Ask vendors for quotes", recommend: "Help the customer choose", no_vendor: "Needs a vendor", schedule_help: "Settle a visit time", no_show: "Vendor no-show", assign_partner: "Assign a partner" };

function Drafts({ tick, onDone }: { tick: number; onDone: () => void }) {
  const { colors } = useTheme();
  const d = useLoad<any>("/admin/agent/drafts", [tick]);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<Record<string, string>>({});
  const list: any[] = d.data?.drafts || [];
  const act = async (id: string, kind: "approve" | "reject") => {
    setBusy(id);
    try {
      const r = await api(`/admin/agent/drafts/${id}/${kind}`, { method: "POST", body: kind === "approve" ? (msg[id] ? { message: msg[id] } : {}) : {} });
      toast(kind === "approve" ? r.result || "Done" : "Dismissed");
    } catch (e: any) { toast(e.message, "error"); }
    setBusy(""); d.load(); onDone();
  };
  const auto: string[] = d.data?.autonomy || [];
  const toggle = async (a: string) => {
    const next = auto.includes(a) ? auto.filter((x) => x !== a) : [...auto, a];
    try { await api("/admin/agent/autonomy", { method: "PUT", body: { actions: next } }); toast(next.includes(a) ? "Tez will do this on its own" : "Tez will ask first"); d.load(); }
    catch (e: any) { toast(e.message, "error"); }
  };
  const setMode = async (m: string) => {
    try { await api("/admin/agent/mode", { method: "PUT", body: { mode: m } }); toast(m === "off" ? "Tez agent paused" : "Tez agent on"); d.load(); }
    catch (e: any) { toast(e.message, "error"); }
  };
  const settings = d.data ? (
    <View style={{ gap: 6, paddingTop: space.sm, borderTopWidth: list.length ? 1 : 0, borderTopColor: colors.border }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <T v="small" weight="semibold" style={{ flex: 1 }}>Let Tez do these on its own</T>
        <Chip label={d.data.mode === "off" ? "Agent paused" : "Agent on"} selected={d.data.mode !== "off"} onPress={() => setMode(d.data.mode === "off" ? "shadow" : "off")} testID="agent-mode" />
      </View>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        {(d.data.auto_allowed || []).map((a: string) => <Chip key={a} label={ACTION[a] || a} selected={auto.includes(a)} onPress={() => toggle(a)} testID={`agent-auto-${a}`} />)}
      </View>
      <T v="caption" color={colors.muted}>Everything else, including recording a no-show, always waits for your approval. At most 20 automatic actions an hour. Pause the agent to stop it all.</T>
    </View>
  ) : null;
  if (!list.length && !settings) return null;
  return (
    <Card style={{ gap: space.sm, borderColor: colors.brandPrimary }} testID="agent-drafts">
      <T v="h3">{list.length ? `Tez suggests (${list.length})` : "Tez agent"}</T>
      {list.length ? <T v="caption" color={colors.muted}>Tez has worked out the next step on these cases. Nothing is sent until you approve it.</T> : <T v="caption" color={colors.muted}>Nothing waiting for you.</T>}
      {list.map((x) => (
        <View key={x.id} style={{ gap: 4, paddingTop: space.sm, borderTopWidth: 1, borderTopColor: colors.border }}>
          <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}><Badge label={SKILL[x.skill] || x.skill} /><T v="caption" color={colors.muted}>{x.ref || x.rid}</T></View>
          <T weight="semibold">{x.title}</T>
          <T v="small" color={colors.muted}>{x.why}</T>
          {x.customer_message ? <Input label="Message to customer" value={msg[x.id] ?? x.customer_message} onChangeText={(t) => setMsg({ ...msg, [x.id]: t })} multiline maxLength={300} /> : null}
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Button small title="Approve" loading={busy === x.id} onPress={() => act(x.id, "approve")} testID={`draft-approve-${x.id}`} />
            <Button small variant="ghost" title="Dismiss" onPress={() => act(x.id, "reject")} />
          </View>
        </View>
      ))}
      {settings}
    </Card>
  );
}

export function CasesSection({ tick }: P) {
  const { colors } = useTheme();
  const wide = useWide();
  const [stage, setStage] = useState("");
  const [sel, setSel] = useState<any>(null);
  const { data, error, load } = useLoad<any[]>("/admin/cases", [tick]);
  const [n, setN] = useState(0);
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
      <Drafts tick={tick + n} onDone={() => { setN((x) => x + 1); load(); }} />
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
