import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate } from "@/src/api";
import { Avatar } from "@/src/components/Partner";
import { space, useTheme } from "@/src/theme";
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
  const [tab, setTab] = useState<"new" | "quoted" | "jobs">("new");
  const [refreshing, setRefreshing] = useState(false);
  const load = useCallback(async () => { setError(""); try { setData(await api("/vendor/leads")); } catch (e: any) { setError(e.message); } }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const leads: any[] = data?.leads || [];
  const groups = {
    new: leads.filter((l) => l.status === "open"),
    quoted: leads.filter((l) => ["quoted", "declined", "lost", "cancelled", "vendor_cancelled", "no_show"].includes(l.status)),
    jobs: leads.filter((l) => ["won", "started", "work_done", "confirmed", "redo_requested"].includes(l.status)),
  };
  const list = groups[tab];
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
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <Chip label={`New (${groups.new.length})`} selected={tab === "new"} onPress={() => setTab("new")} testID="vendor-tab-new" />
          <Chip label={`Quoted (${groups.quoted.length})`} selected={tab === "quoted"} onPress={() => setTab("quoted")} testID="vendor-tab-quoted" />
          <Chip label={`My jobs (${groups.jobs.length})`} selected={tab === "jobs"} onPress={() => setTab("jobs")} testID="vendor-tab-jobs" />
        </View>
        {!data ? <Loading /> : list.length ? list.map((l) => <LeadCard key={l.id} l={l} />) : (
          <Empty icon={tab === "jobs" ? "briefcase" : "inbox"} title={tab === "new" ? "No new requests" : tab === "quoted" ? "No quotes yet" : "No jobs yet"}
            text={tab === "new" ? "When TezHelp has a customer request that fits your services, it shows up here." : tab === "quoted" ? "Quotes you've sent show here until TezHelp picks a provider." : "Jobs you win show here with the customer's details."} />
        )}
      </ScrollView>
    </View>
  );
}
