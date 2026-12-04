import React, { useState } from "react";
import { ScrollView, Switch, View } from "react-native";

import { api, fmtDate, fmtDateTime } from "@/src/api";
import { prettyCategory } from "@/src/te/types";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Input, Loading, Row, T, toast } from "@/src/ui";
import { useLoad } from "./sections";

type P = { tick: number; go: (s: string) => void };

const FILTERS = ["all", "submitted", "under_review", "clarification_required", "sourcing", "quote_pending", "proposal_ready", "awaiting_customer_approval", "approved", "payment_pending", "confirmed", "scheduled", "in_progress", "completed", "issue_reported", "resolution_in_progress"];
const TARGETS = FILTERS.slice(1).concat(["resolved", "cancelled", "unable_to_fulfill", "closed"]);
const label = (s: string) => s.replace(/_/g, " ");

function VendorQuotes({ rid, onAwarded }: { rid: string; onAwarded: (a: any) => void }) {
  const { colors } = useTheme();
  const v = useLoad<any[]>(`/admin/te-requests/${rid}/vendors`, [rid]);
  const [pick, setPick] = useState<string[]>([]);
  const [busy, setBusy] = useState("");
  const list = v.data || [];
  const fresh = list.filter((x) => !x.lead && x.verified);
  const send = async () => {
    setBusy("send");
    try { const r = await api(`/admin/te-requests/${rid}/vendor-leads`, { method: "POST", body: { vendor_ids: pick } }); toast(`Quote request sent to ${r.sent} vendor(s)`); setPick([]); v.load(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const award = async (lid: string) => {
    setBusy(lid);
    try { const a = await api(`/admin/vendor-leads/${lid}/award`, { method: "POST" }); toast("Vendor booked. A proposal is pre-filled below if you want to send one."); onAwarded(a); v.load(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const LEAD: Record<string, string> = { open: "Waiting for quote", quoted: "Quoted", declined: "Declined", won: "Selected", lost: "Not selected", work_done: "Work done" };
  return (
    <Card style={{ gap: space.sm }} testID="admin-te-vendors">
      <T v="h3">Vendors</T>
      <T v="caption" color={colors.muted}>Ask verified vendors to quote. The customer sees each quote with its scope, rating and price, and books and pays in the app. If you've agreed a deal by phone, you can also book a vendor yourself.</T>
      {v.error ? <T v="small" color={colors.error}>{v.error}</T> : null}
      {list.filter((x) => x.lead).map((x) => (
        <View key={x.id} style={{ gap: 2, paddingVertical: 6, borderTopWidth: 1, borderTopColor: colors.divider }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <T weight="bold" style={{ flex: 1 }}>{x.business_name}</T>
            <Badge label={LEAD[x.lead.status] || x.lead.status} status={x.lead.status === "won" || x.lead.status === "work_done" ? "completed" : x.lead.status === "quoted" ? "active" : "paused"} />
          </View>
          {x.lead.quote ? (
            <>
              <T v="small">₹{Number(x.lead.quote.amount_inr).toLocaleString("en-IN")} · {x.lead.quote.note}{x.lead.quote.available_from ? ` · from ${x.lead.quote.available_from}` : ""}</T>
              <T v="caption" color={colors.muted}>{x.stats?.rating ? `★ ${x.stats.rating} (${x.stats.reviews}) · ` : ""}{x.stats?.completion_rate != null ? `${x.stats.completion_rate}% completed · ` : ""}customer sees ₹{Math.round(x.lead.quote.amount_inr * (1 + x.commission_pct / 100)).toLocaleString("en-IN")} ({x.commission_pct}% margin)</T>
            </>
          ) : null}
          {(x.lead.updates || []).map((u: any, i: number) => <T key={i} v="caption" color={colors.muted}>Update: {u.text}</T>)}
          {x.lead.status === "quoted" ? <Button small title="Book this vendor (offline)" loading={busy === x.lead.id} onPress={() => award(x.lead.id)} testID={`admin-te-award-${x.id}`} style={{ alignSelf: "flex-start", marginTop: 4 }} /> : null}
        </View>
      ))}
      {fresh.length ? <T v="label" color={colors.muted} style={{ marginTop: space.sm }}>ASK FOR A QUOTE</T> : null}
      {fresh.map((x) => (
        <View key={x.id} style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
          <Chip label={x.business_name} selected={pick.includes(x.id)} onPress={() => setPick((p) => (p.includes(x.id) ? p.filter((i) => i !== x.id) : [...p, x.id]))} testID={`admin-te-vendor-${x.id}`} />
          {x.match ? <T v="caption" color={colors.success}>Matches category</T> : <T v="caption" color={colors.muted}>Other category</T>}
        </View>
      ))}
      {!list.length && !v.error ? <T v="small" color={colors.muted}>No vendors yet. Add one in Partners → Add partner → Vendor.</T> : null}
      {list.length && !fresh.length && !list.some((x) => x.lead) ? <T v="small" color={colors.muted}>No verified vendors available. Finish a vendor's checks in Partners.</T> : null}
      {fresh.length ? <Button small variant="secondary" title={pick.length ? `Request quotes (${pick.length})` : "Pick vendors"} disabled={!pick.length} loading={busy === "send"} onPress={send} testID="admin-te-send-leads" /> : null}
    </Card>
  );
}

export function Detail({ id, onBack }: { id: string; onBack?: () => void }) {
  const { colors } = useTheme();
  const d = useLoad<any>(`/admin/te/requests/${id}`, [id]);
  const [owner, setOwner] = useState("");
  const [providerName, setProviderName] = useState("");
  const [note, setNote] = useState("");
  const [internal, setInternal] = useState(true);
  const [to, setTo] = useState("");
  const [toNote, setToNote] = useState("");
  const [payRef, setPayRef] = useState("");
  const [sched, setSched] = useState("");
  const [pName, setPName] = useState("");
  const [pAmt, setPAmt] = useState("");
  const [pDesc, setPDesc] = useState("");
  const [busy, setBusy] = useState("");

  if (d.error) return <ErrorView message={d.error} onRetry={d.load} />;
  if (!d.data) return <Loading />;
  const r = d.data;

  const call = async (key: string, path: string, body: any, ok: string, after?: () => void) => {
    setBusy(key);
    try {
      d.setData(await api(`/admin/te/requests/${id}/${path}`, { method: "POST", body }));
      toast(ok);
      after?.();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const p = r.proposal;

  return (
    <View style={{ gap: space.md }}>
      {onBack ? <Button small variant="ghost" icon="chevron-left" title="Queue" onPress={onBack} testID="admin-te-back" style={{ alignSelf: "flex-start" }} /> : null}
      <Card style={{ gap: 4 }} testID="admin-te-detail">
        <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
          <T v="h3" style={{ flex: 1 }}>{prettyCategory(r.subcategory || r.category)}</T>
          {r.urgency === "urgent" ? <Badge label="Urgent" status="cancelled" /> : null}
          <Badge label={label(r.status)} />
        </View>
        <T v="caption" color={colors.muted}>{r.request_id}{r.exploratory ? " · exploratory" : ""}</T>
        <T>{r.description}</T>
        {r.preferred_time ? <Row label="Preferred time" value={r.preferred_time} /> : null}
        <Row label="Customer" value={`${r.customer?.name || "—"} · ${r.customer?.mobile || "—"}`} />
        <Row label="Address" value={[r.home?.flat, r.home?.society, r.home?.locality, r.home?.city].filter(Boolean).join(", ") || "—"} />
        {r.home?.access_instructions ? <Row label="Access" value={r.home.access_instructions} /> : null}
        <Row label="Owner" value={r.assigned_owner || "Unassigned"} />
        <Row label="Provider" value={r.provider?.name || "—"} />
        <T v="caption" color={colors.muted}>Original message: “{r.original_message}”</T>
        {r.ops_handoff ? <T v="caption" color={r.ops_handoff.status === "queued" ? colors.muted : colors.error}>Hand-off: {r.ops_handoff.status}</T> : null}
      </Card>

      {p ? (
        <Card tone="sage" style={{ gap: 2 }}>
          <T v="h3">Proposal · ₹{(p.amount_minor / 100).toLocaleString("en-IN")}</T>
          <T v="small">{p.provider_name} · {p.status}</T>
          <T v="small" color={colors.muted}>{p.description}</T>
          {p.status !== "published" && r.status !== "awaiting_customer_approval" && !r.approval ? (
            <Button small title="Show to customer" loading={busy === "pub"} testID="admin-te-publish" onPress={() => call("pub", "publish-proposal", {}, "Proposal sent to the customer")} style={{ marginTop: space.sm }} />
          ) : null}
        </Card>
      ) : null}

      <Card style={{ gap: space.sm }}>
        <T v="h3">Status</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
          {TARGETS.map((s) => <Chip key={s} label={label(s)} selected={to === s} onPress={() => setTo(s)} testID={`admin-te-to-${s}`} />)}
        </View>
        <Input label="Note (optional)" value={toNote} onChangeText={setToNote} maxLength={300} />
        {to === "payment_pending" || to === "confirmed" ? <Input label="Payment reference (optional)" value={payRef} onChangeText={setPayRef} /> : null}
        {to === "scheduled" || to === "confirmed" ? <Input label="Scheduled for" value={sched} onChangeText={setSched} placeholder="e.g. Sat 5 Dec, 10:00" /> : null}
        <Button title={to ? `Move to ${label(to)}` : "Pick a status"} disabled={!to} loading={busy === "tr"} testID="admin-te-transition"
          onPress={() => call("tr", "transition", { to, note: toNote.trim() || undefined, payment_reference: payRef.trim() || undefined, scheduled_for: sched.trim() || undefined }, "Status updated", () => { setTo(""); setToNote(""); })} />
      </Card>

      <VendorQuotes rid={id} onAwarded={(a) => { setPName(a.provider_name); setPAmt(String(a.suggested_price_inr)); setPDesc(a.description || ""); d.load(); }} />

      <Card style={{ gap: space.sm }}>
        <T v="h3">Assign</T>
        <Input label="Owner" value={owner} onChangeText={setOwner} />
        <Input label="Provider name" value={providerName} onChangeText={setProviderName} />
        <Button small variant="secondary" title="Save assignment" loading={busy === "as"} testID="admin-te-assign"
          onPress={() => call("as", "assign", { owner: owner.trim() || undefined, provider_name: providerName.trim() || undefined }, "Assignment saved")} />
      </Card>

      <Card style={{ gap: space.sm }}>
        <T v="h3">Proposal</T>
        <T v="caption" color={colors.muted}>Created here, then shown to the customer with “Show to customer”. The customer approves it themselves; no payment is taken in the app.</T>
        <Input label="Provider" value={pName} onChangeText={setPName} />
        <Input label="Amount (₹)" value={pAmt} onChangeText={setPAmt} keyboardType="decimal-pad" />
        <Input label="What it covers" value={pDesc} onChangeText={setPDesc} multiline />
        <Button small variant="secondary" title="Save proposal" loading={busy === "pr"} testID="admin-te-proposal"
          disabled={pName.trim().length < 2 || !(Number(pAmt) >= 0) || pAmt.trim() === "" || pDesc.trim().length < 5}
          onPress={() => call("pr", "proposal", { provider_name: pName.trim(), amount_inr: Number(pAmt), description: pDesc.trim() }, "Proposal saved", () => { setPName(""); setPAmt(""); setPDesc(""); })} />
      </Card>

      {(r.market_options || []).length ? (
        <Card style={{ gap: space.sm }}>
          <T v="h3">Found online (unverified)</T>
          <T v="caption" color={colors.muted}>Listed by third-party websites. Verify the provider and price yourself before making a proposal.</T>
          {r.market_options.map((o: any) => (
            <View key={o.option_id} style={{ gap: 2 }}>
              <T weight="bold">{o.provider_name}{o.shortlisted ? "  ★ customer picked" : ""}</T>
              <T v="small">{o.service} · {o.price_text ? `${o.price_text} ${o.price_unit || ""}` : "no price listed"}</T>
              <T v="caption" color={colors.muted}>{o.source_url}</T>
            </View>
          ))}
        </Card>
      ) : null}

      <Card style={{ gap: space.sm }}>
        <T v="h3">Notes</T>
        {(r.notes || []).map((n: any) => (
          <T key={n.note_id} v="small" color={n.visibility === "internal" ? colors.muted : colors.onSurface}>
            [{n.visibility}] {n.author}: {n.text}
          </T>
        ))}
        <Input label="Add a note" value={note} onChangeText={setNote} multiline maxLength={1000} testID="admin-te-note-input" />
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <Chip label="Internal" selected={internal} onPress={() => setInternal(true)} />
          <Chip label="Shown to customer" selected={!internal} onPress={() => setInternal(false)} />
        </View>
        <Button small variant="secondary" title="Add note" disabled={!note.trim()} loading={busy === "nt"} testID="admin-te-note"
          onPress={() => call("nt", "notes", { text: note.trim(), visibility: internal ? "internal" : "shared" }, "Note added", () => setNote(""))} />
      </Card>

      <Card style={{ gap: 2 }}>
        <T v="h3">Timeline</T>
        {(r.timeline || []).slice().reverse().map((e: any, i: number) => (
          <T key={i} v="caption" color={colors.muted}>{fmtDateTime(e.at)} · {e.actor}: {e.summary}</T>
        ))}
      </Card>
    </View>
  );
}

export function TeSection({ tick }: P) {
  const { colors } = useTheme();
  const [filter, setFilter] = useState("all");
  const [openId, setOpenId] = useState("");
  const q = useLoad<any[]>(`/admin/te/queue${filter === "all" ? "" : `?status=${filter}`}`, [tick, filter, openId]);
  const s = useLoad<any>("/admin/te/settings", [tick]);
  const [override, setMembers] = useState<boolean | null>(null);
  const members = override ?? !!s.data?.te_members_only;
  const [mOverride, setMarket] = useState<boolean | null>(null);
  const market = mOverride ?? (s.data?.te_market_enabled ?? true);
  const toggleMarket = async (v: boolean) => {
    setMarket(v);
    try { await api("/admin/te/settings", { method: "PUT", body: { te_market_enabled: v } }); toast(v ? "Web search for options is on" : "Web search for options is off"); }
    catch (e: any) { setMarket(null); toast(e.message, "error"); }
  };

  const lim = s.data?.te_actions;
  const [lf, setLf] = useState<Record<string, string> | null>(null);
  const [lsaving, setLsaving] = useState(false);
  const lv = (k: string) => (lf ? lf[k] : lim ? String(lim[k]) : "");
  const saveLimits = async (extra?: Record<string, any>) => {
    setLsaving(true);
    try {
      const body: any = { ...(lf || {}), ...(extra || {}) };
      await api("/admin/te/settings", { method: "PUT", body: { te_actions: body } });
      toast("Chat booking limits saved");
      setLf(null);
      s.load();
    } catch (e: any) { toast(e.message, "error"); } finally { setLsaving(false); }
  };

  if (openId) return <Detail id={openId} onBack={() => setOpenId("")} />;
  const rows = [...(q.data || [])].sort((a, b) => Number(b.urgency === "urgent") - Number(a.urgency === "urgent"));
  const toggle = async (v: boolean) => {
    setMembers(v);
    try { await api("/admin/te/settings", { method: "PUT", body: { te_members_only: v } }); toast(v ? "Tez is now members-only" : "Tez is open to all customers"); }
    catch (e: any) { setMembers(null); toast(e.message, "error"); }
  };

  return (
    <View style={{ gap: space.md }}>
      <Card tone="sage" style={{ gap: space.sm }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <View style={{ flex: 1 }}>
            <T v="h3">Members only</T>
            <T v="caption" color={colors.muted}>Off: every signed-in customer can use Tez. On: active members only.</T>
          </View>
          <Switch testID="admin-te-members-only" value={members} onValueChange={toggle} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
        </View>
      </Card>
      <Card tone="sage" style={{ gap: space.sm }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <View style={{ flex: 1 }}>
            <T v="h3">Web search for options</T>
            <T v="caption" color={colors.muted}>Lets Tez look up providers online by the customer&apos;s area (city and locality only). Results are shown as unverified.</T>
          </View>
          <Switch testID="admin-te-market" value={market} onValueChange={toggleMarket} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
        </View>
      </Card>
      {lim ? (
        <Card style={{ gap: space.sm }} testID="admin-te-limits">
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
            <View style={{ flex: 1 }}>
              <T v="h3">Booking from chat</T>
              <T v="caption" color={colors.muted}>Tez prepares bookings and plan changes; only the customer&apos;s tap approves them. These limits cap what Tez can put in front of a customer.</T>
            </View>
            <Switch testID="admin-te-actions-enabled" value={!!lim.enabled} onValueChange={(v) => saveLimits({ enabled: v })} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
          </View>
          <Input testID="admin-te-max-booking" label="Largest single booking (₹)" value={lv("max_booking_total")} keyboardType="number-pad" onChangeText={(x) => setLf({ ...(lf || {}), max_booking_total: x })} />
          <Input testID="admin-te-max-paid" label="Most chat-booked money per customer per day (₹)" value={lv("max_paid_per_day")} keyboardType="number-pad" onChangeText={(x) => setLf({ ...(lf || {}), max_paid_per_day: x })} />
          <Input testID="admin-te-max-proposals" label="Proposals per customer per day" value={lv("max_proposals_per_day")} keyboardType="number-pad" onChangeText={(x) => setLf({ ...(lf || {}), max_proposals_per_day: x })} />
          <Input testID="admin-te-ttl" label="Approval valid for (minutes)" value={lv("proposal_ttl_mins")} keyboardType="number-pad" onChangeText={(x) => setLf({ ...(lf || {}), proposal_ttl_mins: x })} />
          {lf ? <Button small title="Save limits" loading={lsaving} onPress={() => saveLimits()} testID="admin-te-limits-save" /> : null}
        </Card>
      ) : null}
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        {FILTERS.map((f) => <Chip key={f} label={label(f)} selected={filter === f} onPress={() => setFilter(f)} testID={`admin-te-filter-${f}`} />)}
      </ScrollView>
      {q.error ? <ErrorView message={q.error} onRetry={q.load} /> : !q.data ? <Loading /> : rows.length === 0 ? (
        <Empty icon="inbox" title="Nothing here" text="Requests raised through Tez appear in this queue." />
      ) : rows.map((r) => (
        <Card key={r.request_id} testID={`admin-te-row-${r.request_id}`} onPress={() => setOpenId(r.request_id)} style={{ gap: 4 }}>
          <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
            <T v="h3" style={{ flex: 1 }}>{prettyCategory(r.subcategory || r.category)}</T>
            {r.urgency === "urgent" ? <Badge label="Urgent" status="cancelled" /> : null}
            <Badge label={label(r.status)} />
          </View>
          <T v="small" color={colors.muted} numberOfLines={2}>{r.description}</T>
          <T v="caption" color={colors.muted}>{r.request_id} · {fmtDate(r.created_at)}</T>
        </Card>
      ))}
    </View>
  );
}
