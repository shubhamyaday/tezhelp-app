import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useTabBarSpace } from "@/src/navigation";
import { Button, Chip, Empty, ErrorView, Header, Loading, T } from "@/src/ui";
import { space, useTheme } from "@/src/theme";
import { Activity, ActivityCard, Approval, ApprovalCard } from "@/src/components/ActivityCard";

export default function Bookings() {
  return <BookingsScreen />;
}

export function BookingsScreen({ inTab = false }: { inTab?: boolean }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const tabSpace = useTabBarSpace();
  const router = useRouter();
  const [data, setData] = useState<{ upcoming: Activity[]; past: Activity[]; approvals: Approval[]; counts: { tezhelp: number; marketplace: number } } | null>(null);
  const [src, setSrc] = useState<"all" | "tezhelp" | "marketplace">("all");
  const [tab, setTab] = useState<"upcoming" | "past">("upcoming");
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const load = useCallback(async () => {
    setError("");
    try { setData(await api("/my/activity")); } catch (e: any) { setError(e.message); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  const items = data ? data[tab].filter((x) => src === "all" || x.source === src) : [];
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      {inTab ? (
        <View style={{ paddingTop: insets.top + space.md, paddingHorizontal: space.lg, paddingBottom: space.sm }}>
          <T v="display">My Bookings</T>
        </View>
      ) : <Header title="My Bookings" />}
      <View style={{ height: 56, justifyContent: "center" }}>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm, paddingHorizontal: space.lg }}>
          <Chip testID="bookings-tab-upcoming" label={`Upcoming${data ? ` (${data.upcoming.length})` : ""}`} selected={tab === "upcoming"} onPress={() => setTab("upcoming")} />
          <Chip testID="bookings-tab-past" label="History" selected={tab === "past"} onPress={() => setTab("past")} />
        </ScrollView>
      </View>
      {data && data.counts.marketplace > 0 ? (
        <View style={{ flexDirection: "row", gap: space.sm, paddingHorizontal: space.lg, paddingBottom: space.xs }}>
          <Chip testID="bookings-src-all" label="All" selected={src === "all"} onPress={() => setSrc("all")} />
          <Chip testID="bookings-src-tezhelp" label="TezHelp services" selected={src === "tezhelp"} onPress={() => setSrc("tezhelp")} />
          <Chip testID="bookings-src-marketplace" label="Marketplace" selected={src === "marketplace"} onPress={() => setSrc("marketplace")} />
        </View>
      ) : null}
      <ScrollView contentContainerStyle={{ padding: space.lg, paddingTop: space.sm, gap: space.md, paddingBottom: (inTab ? tabSpace : insets.bottom) + space.lg }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}>
        {data && tab === "upcoming" && data.approvals.length ? (
          <View style={{ gap: space.sm }} testID="bookings-approvals">
            <T v="label" color={colors.warning}>WAITING FOR YOU · {data.approvals.length}</T>
            {data.approvals.map((a) => <ApprovalCard key={`${a.kind}-${a.ref}`} a={a} />)}
          </View>
        ) : null}
        {error ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !items.length ? (
          <Empty pose={tab === "upcoming" ? "schedule" : "emptyState"} title={tab === "upcoming" ? "No upcoming bookings" : "No past bookings"} text="Book your first service today." action={<Button small title="Book a service" onPress={() => router.push("/(tabs)/book")} testID="bookings-empty-book-button" />} />
        ) : items.map((b) => <ActivityCard key={`${b.source}-${b.id}`} a={b} />)}
      </ScrollView>
    </View>
  );
}
