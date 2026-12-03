import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, Switch, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate, fmtSlot } from "@/src/api";
import { useAuth } from "@/src/auth";
import PartnerEarnings from "@/src/components/PartnerEarnings";
import VendorHome from "@/src/components/VendorHome";
import { Avatar, PROGRESS_LABEL } from "@/src/components/Partner";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Empty, ErrorView, Icon, Loading, Section, T, toast } from "@/src/ui";

export function JobCard({ j }: { j: any }) {
  const { colors } = useTheme();
  const router = useRouter();
  return (
    <Card testID={`partner-job-${j.id}`} onPress={() => router.push(`/partner/job/${j.id}`)} style={{ gap: 4 }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <T v="h3" style={{ flex: 1 }}>{fmtSlot(j.slot)} · {j.service_name}</T>
        {j.ack === "pending" ? <Badge label="Needs your reply" status="paused" /> : <Badge label={PROGRESS_LABEL[j.progress] || j.status} status={j.status === "completed" ? "completed" : "active"} />}
      </View>
      <T v="small" color={colors.muted} numberOfLines={1}>{j.customer_name} · {j.address}</T>
      <T v="caption" color={colors.muted}>{fmtDate(j.date)} · {j.code}{j.pay && j.status === "completed" ? ` · You earned ₹${Number(j.pay).toLocaleString("en-IN")}` : ""}</T>
    </Card>
  );
}

export default function PartnerHome() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { user, ready, signOut } = useAuth();
  const [me, setMe] = useState<any>(null);
  const [jobs, setJobs] = useState<any>(null);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try {
      const m = await api("/partner/me");
      setMe(m);
      if (m.type !== "vendor") setJobs(await api("/partner/jobs"));
    } catch (e: any) { setError(e.message); }
  }, []);
  useFocusEffect(useCallback(() => { if (user?.role === "partner") load(); }, [load, user?.role]));

  if (!ready) return <Loading />;
  if (user?.role !== "partner") {
    return <View style={{ flex: 1, backgroundColor: colors.surface, justifyContent: "center", padding: space.lg }}><Empty icon="lock" title="Partners only" text="Sign in with your partner mobile number and PIN." action={<Button title="Sign in" onPress={() => router.replace("/auth/login")} />} /></View>;
  }
  if (!me && !error) return <Loading />;
  if (me?.type === "vendor") return <VendorHome me={me} user={user} signOut={async () => { await signOut(); router.replace("/auth/login"); }} />;
  const toggle = async (online: boolean) => {
    setMe((m: any) => ({ ...m, online }));
    try { await api("/partner/online", { method: "PUT", body: { online } }); toast(online ? "You're online for new jobs" : "You're offline — no new jobs will be assigned"); }
    catch (e: any) { toast(e.message, "error"); setMe((m: any) => ({ ...m, online: !online })); }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.lg, paddingBottom: space.sm, flexDirection: "row", alignItems: "center", gap: space.md }}>
        <Avatar url={me?.photo_url} />
        <View style={{ flex: 1 }}>
          <T v="h2" testID="partner-name">{user.name}</T>
          <T v="caption" color={colors.muted}>TezHelp partner{me?.engagement === "part_time" ? " · part-time" : ""}{me?.categories?.length ? ` · ${me.categories.join(", ")}` : ""}</T>
        </View>
        <Button small variant="ghost" title="Sign out" onPress={async () => { await signOut(); router.replace("/auth/login"); }} testID="partner-signout" />
      </View>
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.xl, paddingBottom: insets.bottom + space.xl }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}>
        {error ? <ErrorView message={error} onRetry={load} /> : null}
        {me ? (
          <Card tone={me.online ? "sage" : undefined} testID="partner-online-card" style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
            <Icon name={me.online ? "circle-check" : "circle-pause"} size={24} color={me.online ? colors.success : colors.muted} />
            <View style={{ flex: 1 }}>
              <T v="h3">{me.online ? "Available for work" : "Offline"}</T>
              <T v="small" color={colors.muted}>{me.online ? "New jobs can be assigned to you." : "You won't get new jobs. Assigned jobs stay."}</T>
            </View>
            <Switch testID="partner-online-switch" value={!!me.online} onValueChange={toggle} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
          </Card>
        ) : null}
        {!jobs ? <Loading /> : (
          <>
            {me?.shows_earnings ? <PartnerEarnings /> : null}
            <Section title={`Today · ${jobs.today.length} job${jobs.today.length === 1 ? "" : "s"}`}>
              {jobs.today.length ? jobs.today.map((j: any) => <JobCard key={j.id} j={j} />) : <Empty icon="sun" title="No jobs today" text="Enjoy your day — new jobs show here." />}
            </Section>
            {jobs.upcoming.length ? <Section title="Upcoming">{jobs.upcoming.map((j: any) => <JobCard key={j.id} j={j} />)}</Section> : null}
            {jobs.recent.length ? <Section title="Recent">{jobs.recent.map((j: any) => <JobCard key={j.id} j={j} />)}</Section> : null}
          </>
        )}
      </ScrollView>
    </View>
  );
}
