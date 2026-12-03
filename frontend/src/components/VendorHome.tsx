import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate, fmtDateTime } from "@/src/api";
import { Avatar } from "@/src/components/Partner";
import { space, useTheme } from "@/src/theme";
import CrewTab from "@/src/components/CrewTab";
import { Badge, Button, Card, Chip, Empty, ErrorView, Icon, Loading, T } from "@/src/ui";

export const LEAD_LABEL: Record<string, string> = { open: "Needs your quote", quoted: "Quote sent", declined: "Declined", won: "Booked: start with code", started: "In progress", lost: "Not selected", work_done: "Work done", confirmed: "Completed", redo_requested: "Re-do requested", cancelled: "Cancelled", vendor_cancelled: "You cancelled", no_show: "No-show" };
const pretty = (c?: string) => (c || "").replace(/_/g, " ").replace(/^\w/, (m) => m.toUpperCase());

function LeadCard({ l }: { l: any }) {
  const { colors } = useTheme();
  const router = useRouter();
  return (
    <Card testID={`vendor-lead-${l.id}`} onPress={() => router.push(`/partner/lead/${l.id}`)} style={{ gap: 4, borderLeftWidth: 4, borderLeftColor: l.status === "open" ? colors.warning : l.status === "won" ? colors.success : colors.border }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <T v="h3" style={{ flex: 1 }}>{pretty(l.subcategory || l.category)}</T>
        {l.urgency === "urgent" ? <Badge label="Urgent" status="cancelled" /> : null}
        <Badge label={LEAD_LABEL[l.status] || l.status} status={["won", "started", "work_done", "confirmed"].includes(l.status) ? "completed" : l.status === "open" ? "paused" : "active"} />
      </View>
      <T v="small" numberOfLines={2}>{l.description}</T>
      <T v="caption" color={colors.muted}>{l.area || "Area not shared"}{l.quote ? ` · Your quote ₹${Number(l.quote.amount_inr).toLocaleString("en-IN")}` : ""}</T>
    </Card>
  );
}

/** Home screen for a vendor (service business): quote requests, quotes sent, and jobs won. */
export default function VendorHome({ me, user, signOut }: { me: any; user: any; signOut: () => void }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<"new" | "quoted" | "jobs" | "crew" | "earn">("new");
  const [refreshing, setRefreshing] = useState(false);
  const load = useCallback(async () => { setError(""); try { setData(await api("/vendor/leads")); } catch (e: any) { setError(e.message); } }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const leads: any[] = data?.leads || [];
  const groups = {
    new: leads.filter((l) => l.status === "open"),
    quoted: leads.filter((l) => ["quoted", "declined", "lost", "cancelled", "vendor_cancelled", "no_show"].includes(l.status)),
    jobs: leads.filter((l) => ["won", "started", "work_done", "confirmed", "redo_requested"].includes(l.status)),
  };
  const list = tab === "earn" || tab === "crew" ? [] : groups[tab];
  const v = me?.vendor || {};
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.lg, paddingBottom: space.sm, flexDirection: "row", alignItems: "center", gap: space.md }}>
        <Avatar url={me?.photo_url} />
        <View style={{ flex: 1 }}>
          <T v="h2" testID="partner-name">{v.business_name || user.name}</T>
          <T v="caption" color={colors.muted}>TezHelp vendor · {user.name}{data?.stats?.rating ? ` · ★ ${data.stats.rating} (${data.stats.reviews})` : ""}</T>
        </View>
        <Button small variant="ghost" title="Sign out" onPress={signOut} testID="partner-signout" />
      </View>
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}>
        {error ? <ErrorView message={error} onRetry={load} /> : null}
        {data && !data.verified ? (
          <Card tone="sage" testID="vendor-unverified" style={{ flexDirection: "row", gap: space.md, alignItems: "center" }}>
            <Icon name="shield-alert" size={24} color={colors.warning} />
            <View style={{ flex: 1 }}>
              <T v="h3">Verification in progress</T>
              <T v="small" color={colors.muted}>TezHelp is finishing your checks. You'll receive quote requests once your business is verified.</T>
            </View>
          </Card>
        ) : null}
        <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
          <Chip label={`New (${groups.new.length})`} selected={tab === "new"} onPress={() => setTab("new")} testID="vendor-tab-new" />
          <Chip label={`Quoted (${groups.quoted.length})`} selected={tab === "quoted"} onPress={() => setTab("quoted")} testID="vendor-tab-quoted" />
          <Chip label={`My jobs (${groups.jobs.length})`} selected={tab === "jobs"} onPress={() => setTab("jobs")} testID="vendor-tab-jobs" />
          <Chip label="My crew" selected={tab === "crew"} onPress={() => setTab("crew")} testID="vendor-tab-crew" />
          <Chip label="Earnings" selected={tab === "earn"} onPress={() => setTab("earn")} testID="vendor-tab-earn" />
        </View>
        {tab === "earn" ? <Earnings /> : tab === "crew" ? <CrewTab verified={!!data?.verified} /> : !data ? <Loading /> : list.length ? list.map((l) => <LeadCard key={l.id} l={l} />) : (
          <Empty icon={tab === "jobs" ? "briefcase" : "inbox"} title={tab === "new" ? "No new requests" : tab === "quoted" ? "No quotes yet" : "No jobs yet"}
            text={tab === "new" ? "When TezHelp has a customer request that fits your services, it shows up here." : tab === "quoted" ? "Quotes you've sent show here until TezHelp picks a provider." : "Jobs you win show here with the customer's details."} />
        )}
      </ScrollView>
    </View>
  );
}

const STATE_LABEL: Record<string, string> = { upcoming: "Booked", in_progress: "In progress", awaiting_customer: "Waiting for customer to confirm", hold_refund: "On hold: refund being reviewed", hold_redo: "Payable after the re-do window", due: "Ready to be paid", processing: "Being sent to you", paid: "Paid" };
const rs = (n: number) => `${n < 0 ? "-" : ""}₹${Math.abs(n).toLocaleString("en-IN")}`;

/** What TezHelp owes this vendor and has paid them. Their own price only. */
function Earnings() {
  const { colors } = useTheme();
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState("");
  const load = useCallback(async () => { setErr(""); try { setD(await api("/vendor/earnings")); } catch (e: any) { setErr(e.message); } }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  if (err) return <ErrorView message={err} onRetry={load} />;
  if (!d) return <Loading />;
  return (
    <View style={{ gap: space.md }} testID="vendor-earnings">
      <View style={{ flexDirection: "row", gap: space.sm }}>
        {[["Ready to be paid", d.due_inr], ["Coming", d.coming_inr], ["Paid so far", d.paid_inr]].map(([l, v]: any) => (
          <Card key={l} tone={l === "Ready to be paid" ? "sage" : undefined} style={{ flex: 1, gap: 2 }}><T v="caption" color={colors.muted}>{l}</T><T v="h3">{rs(v)}</T></Card>
        ))}
      </View>
      {d.on_hold ? <Card style={{ gap: 2 }} testID="vendor-payout-hold"><T weight="semibold">Your payouts are on hold</T><T v="small">{d.on_hold}. Please contact TezHelp.</T></Card> : null}
      {d.processing_inr > 0 ? <Card tone="sage" style={{ gap: 2 }}><T weight="semibold">{rs(d.processing_inr)} is being sent to you</T><T v="small" color={colors.muted}>We'll tell you as soon as it's paid.</T></Card> : null}
      <T v="caption" color={colors.muted}>Jobs become payable 24 hours after the work is done, once the customer's re-do window has passed. TezHelp pays you by bank or UPI and records the reference here.</T>
      {d.adjustments?.length ? <Card style={{ gap: 4 }}><T v="h3">Adjustments</T>{d.adjustments.map((a: any, i: number) => <T key={i} v="small">{rs(a.amount_inr)} · {a.reason}</T>)}</Card> : null}
      <T v="h3">Jobs</T>
      {d.jobs.length ? d.jobs.map((j: any) => (
        <Card key={j.lead_id} style={{ gap: 2 }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}><T weight="semibold" style={{ flex: 1 }} numberOfLines={1}>{j.title}</T><T weight="semibold">{rs(j.amount_inr)}</T></View>
          <T v="caption" color={colors.muted}>{STATE_LABEL[j.state] || j.state}{j.ready_at ? ` · ${fmtDateTime(j.ready_at)}` : ""}{j.paid_on ? ` · ${fmtDate(j.paid_on.slice(0, 10))}` : ""}</T>
        </Card>
      )) : <Empty icon="wallet" title="No earnings yet" text="Jobs you win and finish appear here." />}
      {d.payouts.length ? <><T v="h3">Payments</T>{d.payouts.map((p: any) => (
        <Card key={p.id} style={{ gap: 2 }}><View style={{ flexDirection: "row" }}><T weight="semibold" style={{ flex: 1 }}>{rs(p.amount_inr)}</T><T v="caption" color={colors.muted}>{p.status === "processing" ? "Processing" : fmtDate((p.paid_at || p.started_at).slice(0, 10))}</T></View>
          <T v="caption" color={colors.muted}>{p.method.toUpperCase()}{p.status === "processing" ? " · on its way" : ` · ref ${p.reference}`} · {p.jobs.length} job(s)</T></Card>
      ))}</> : null}
    </View>
  );
}
