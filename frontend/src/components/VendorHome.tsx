import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { softShadow } from "@/src/components/TezChatUI";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate, fmtDateTime } from "@/src/api";
import { Avatar } from "@/src/components/Partner";
import { mark, useT } from "@/src/i18n";
import { radius, space, useTheme } from "@/src/theme";
import VendorCalendar from "@/src/components/VendorCalendar";
import CrewTab from "@/src/components/CrewTab";
import { Badge, Button, Card, Chip, Empty, ErrorView, Icon, Loading, T } from "@/src/ui";

export const LEAD_LABEL: Record<string, string> = { open: mark("Needs your quote"), quoted: mark("Quote sent"), declined: mark("Declined"), won: mark("Booked: start with code"), started: mark("In progress"), lost: mark("Not selected"), work_done: mark("Work done"), confirmed: mark("Completed"), redo_requested: mark("Re-do requested"), cancelled: mark("Cancelled"), vendor_cancelled: mark("You cancelled"), no_show: mark("No-show") };
const pretty = (c?: string) => (c || "").replace(/_/g, " ").replace(/^\w/, (m) => m.toUpperCase());

const TONE = (c: any, st: string): [string, string] =>
  st === "open" ? [c.warningSoft, c.warning]
  : ["won", "started", "work_done", "confirmed"].includes(st) ? [c.brandTertiary, c.brandPrimary]
  : ["cancelled", "vendor_cancelled", "no_show", "declined", "lost"].includes(st) ? [c.surfaceTertiary, c.muted]
  : [c.surfaceTertiary, c.onSurface];

function LeadCard({ l }: { l: any }) {
  const { colors } = useTheme();
  const { t } = useT();
  const router = useRouter();
  const [bg, fg] = TONE(colors, l.status);
  return (
    <Card testID={`vendor-lead-${l.id}`} onPress={() => router.push(`/partner/lead/${l.id}`)} style={[{ gap: space.sm, borderRadius: radius.lg, padding: space.lg }, softShadow] as any}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
        <View style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: bg, alignItems: "center", justifyContent: "center" }}>
          <Icon name={l.status === "open" ? "inbox" : ["won", "started", "work_done", "confirmed"].includes(l.status) ? "briefcase" : "file-text"} size={20} color={fg} />
        </View>
        <View style={{ flex: 1, gap: 2 }}>
          <T v="h3" numberOfLines={1}>{pretty(l.subcategory || l.category)}</T>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
            <View style={{ paddingHorizontal: 8, paddingVertical: 2, borderRadius: radius.pill, backgroundColor: bg }}><T v="caption" weight="bold" color={fg}>{t(LEAD_LABEL[l.status] || l.status)}</T></View>
            {l.urgency === "urgent" ? <View style={{ paddingHorizontal: 8, paddingVertical: 2, borderRadius: radius.pill, backgroundColor: colors.errorSoft }}><T v="caption" weight="bold" color={colors.error}>{t("Urgent")}</T></View> : null}
          </View>
        </View>
        <Icon name="chevron-right" size={18} color={colors.muted} />
      </View>
      <T v="small" numberOfLines={2}>{l.description}</T>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 6, paddingTop: 6, borderTopWidth: 1, borderTopColor: colors.border }}>
        <Icon name="map-pin" size={13} color={colors.muted} />
        <T v="caption" color={colors.muted} style={{ flex: 1 }} numberOfLines={1}>{l.area || t("Area not shared")}</T>
        {l.quote ? <T v="caption" weight="bold" color={colors.brandPrimary}>{t("Your quote ₹{amount}", { amount: Number(l.quote.amount_inr).toLocaleString("en-IN") })}</T> : null}
      </View>
    </Card>
  );
}

/** Home screen for a vendor (service business): quote requests, quotes sent, and jobs won. */
export default function VendorHome({ me, user, signOut }: { me: any; user: any; signOut: () => void }) {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<"new" | "quoted" | "jobs" | "calendar" | "crew" | "earn">("new");
  const [refreshing, setRefreshing] = useState(false);
  const load = useCallback(async () => { setError(""); try { setData(await api("/vendor/leads")); } catch (e: any) { setError(e.message); } }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const leads: any[] = data?.leads || [];
  const groups = {
    new: leads.filter((l) => l.status === "open"),
    quoted: leads.filter((l) => ["quoted", "declined", "lost", "cancelled", "vendor_cancelled", "no_show"].includes(l.status)),
    jobs: leads.filter((l) => ["won", "started", "work_done", "confirmed", "redo_requested"].includes(l.status)),
  };
  const list = tab === "earn" || tab === "crew" || tab === "calendar" ? [] : groups[tab];
  const v = me?.vendor || {};
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.lg, paddingBottom: space.sm, flexDirection: "row", alignItems: "center", gap: space.md }}>
        <Avatar url={me?.photo_url} />
        <View style={{ flex: 1 }}>
          <T v="h2" testID="partner-name">{v.business_name || user.name}</T>
          <T v="caption" color={colors.muted}>{t("TezHelp vendor")} · {user.name}{data?.stats?.rating ? ` · ★ ${data.stats.rating} (${data.stats.reviews})` : ""}</T>
        </View>
        <Button small variant="ghost" title={t("Sign out")} onPress={signOut} testID="partner-signout" />
      </View>
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}>
        {error ? <ErrorView message={error} onRetry={load} /> : null}
        {data && !data.verified ? (
          <Card tone="sage" testID="vendor-unverified" style={{ flexDirection: "row", gap: space.md, alignItems: "center" }}>
            <Icon name="shield-alert" size={24} color={colors.warning} />
            <View style={{ flex: 1 }}>
              <T v="h3">{t("Verification in progress")}</T>
              <T v="small" color={colors.muted}>{t("TezHelp is finishing your checks. You'll receive quote requests once your business is verified.")}</T>
            </View>
          </Card>
        ) : null}
        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0, marginHorizontal: -space.lg }} contentContainerStyle={{ gap: space.sm, paddingHorizontal: space.lg }}>
          <Chip label={t("New ({n})", { n: groups.new.length })} selected={tab === "new"} onPress={() => setTab("new")} testID="vendor-tab-new" />
          <Chip label={t("Quoted ({n})", { n: groups.quoted.length })} selected={tab === "quoted"} onPress={() => setTab("quoted")} testID="vendor-tab-quoted" />
          <Chip label={t("My jobs ({n})", { n: groups.jobs.length })} selected={tab === "jobs"} onPress={() => setTab("jobs")} testID="vendor-tab-jobs" />
          <Chip label={t("Calendar")} selected={tab === "calendar"} onPress={() => setTab("calendar")} testID="vendor-tab-calendar" />
          <Chip label={t("My crew")} selected={tab === "crew"} onPress={() => setTab("crew")} testID="vendor-tab-crew" />
          <Chip label={t("Earnings")} selected={tab === "earn"} onPress={() => setTab("earn")} testID="vendor-tab-earn" />
        </ScrollView>
        {tab === "earn" ? <Earnings /> : tab === "calendar" ? <VendorCalendar /> : tab === "crew" ? <CrewTab verified={!!data?.verified} /> : !data ? <Loading /> : list.length ? list.map((l) => <LeadCard key={l.id} l={l} />) : (
          <Empty icon={tab === "jobs" ? "briefcase" : "inbox"} title={tab === "new" ? t("No new requests") : tab === "quoted" ? t("No quotes yet") : t("No jobs yet")}
            text={tab === "new" ? "When TezHelp has a customer request that fits your services, it shows up here." : tab === "quoted" ? "Quotes you've sent show here until TezHelp picks a provider." : "Jobs you win show here with the customer's details."} />
        )}
      </ScrollView>
    </View>
  );
}

const STATE_LABEL: Record<string, string> = { upcoming: mark("Booked"), in_progress: mark("In progress"), awaiting_customer: mark("Waiting for customer to confirm"), hold_refund: mark("On hold: refund being reviewed"), hold_redo: mark("Payable after the re-do window"), due: mark("Ready to be paid"), processing: mark("Being sent to you"), paid: mark("Paid") };
const rs = (n: number) => `${n < 0 ? "-" : ""}₹${Math.abs(n).toLocaleString("en-IN")}`;

/** What TezHelp owes this vendor and has paid them. Their own price only. */
function Earnings() {
  const { colors } = useTheme();
  const { t } = useT();
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState("");
  const load = useCallback(async () => { setErr(""); try { setD(await api("/vendor/earnings")); } catch (e: any) { setErr(e.message); } }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  if (err) return <ErrorView message={err} onRetry={load} />;
  if (!d) return <Loading />;
  return (
    <View style={{ gap: space.md }} testID="vendor-earnings">
      <View style={{ flexDirection: "row", gap: space.sm }}>
        {[[mark("Ready to be paid"), d.due_inr], [mark("Coming"), d.coming_inr], [mark("Paid so far"), d.paid_inr]].map(([l, v]: any) => (
          <Card key={l} tone={l === "Ready to be paid" ? "sage" : undefined} style={{ flex: 1, gap: 2 }}><T v="caption" color={colors.muted}>{t(l)}</T><T v="h3">{rs(v)}</T></Card>
        ))}
      </View>
      {d.on_hold ? <Card style={{ gap: 2 }} testID="vendor-payout-hold"><T weight="semibold">{t("Your payouts are on hold")}</T><T v="small">{d.on_hold}. Please contact TezHelp.</T></Card> : null}
      {d.processing_inr > 0 ? <Card tone="sage" style={{ gap: 2 }}><T weight="semibold">{t("{amount} is being sent to you", { amount: rs(d.processing_inr) })}</T><T v="small" color={colors.muted}>{t("We'll tell you as soon as it's paid.")}</T></Card> : null}
      <T v="caption" color={colors.muted}>{t("Jobs become payable 24 hours after the work is done, once the customer's re-do window has passed. TezHelp pays you by bank or UPI and records the reference here.")}</T>
      {d.adjustments?.length ? <Card style={{ gap: 4 }}><T v="h3">{t("Adjustments")}</T>{d.adjustments.map((a: any, i: number) => <T key={i} v="small">{rs(a.amount_inr)} · {a.reason}</T>)}</Card> : null}
      <T v="h3">{t("Jobs")}</T>
      {d.jobs.length ? d.jobs.map((j: any) => (
        <Card key={j.lead_id} style={{ gap: 2 }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}><T weight="semibold" style={{ flex: 1 }} numberOfLines={1}>{j.title}</T><T weight="semibold">{rs(j.amount_inr)}</T></View>
          <T v="caption" color={colors.muted}>{t(STATE_LABEL[j.state] || j.state)}{j.ready_at ? ` · ${fmtDateTime(j.ready_at)}` : ""}{j.paid_on ? ` · ${fmtDate(j.paid_on.slice(0, 10))}` : ""}</T>
        </Card>
      )) : <Empty icon="wallet" title={t("No earnings yet")} text={t("Jobs you win and finish appear here.")} />}
      {d.payouts.length ? <><T v="h3">{t("Payments")}</T>{d.payouts.map((p: any) => (
        <Card key={p.id} style={{ gap: 2 }}><View style={{ flexDirection: "row" }}><T weight="semibold" style={{ flex: 1 }}>{rs(p.amount_inr)}</T><T v="caption" color={colors.muted}>{p.status === "processing" ? t("Processing") : fmtDate((p.paid_at || p.started_at).slice(0, 10))}</T></View>
          <T v="caption" color={colors.muted}>{p.method.toUpperCase()}{p.status === "processing" ? ` · ${t("on its way")}` : ` · ${t("ref {r}", { r: p.reference })}`} · {t("{n} job(s)", { n: p.jobs.length })}</T></Card>
      ))}</> : null}
    </View>
  );
}
