import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useTabBarSpace } from "@/src/navigation";
import { Button, Chip, Empty, ErrorView, Header, Loading, T } from "@/src/ui";
import { space, useTheme } from "@/src/theme";
import { BookingCard } from "../(tabs)/home";

export default function Bookings() {
  return <BookingsScreen />;
}

export function BookingsScreen({ inTab = false }: { inTab?: boolean }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const tabSpace = useTabBarSpace();
  const router = useRouter();
  const [data, setData] = useState<{ upcoming: any[]; past: any[] } | null>(null);
  const [tab, setTab] = useState<"upcoming" | "past">("upcoming");
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const load = useCallback(async () => {
    setError("");
    try { setData(await api("/bookings")); } catch (e: any) { setError(e.message); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  const items = data ? data[tab] : [];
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
      <ScrollView contentContainerStyle={{ padding: space.lg, paddingTop: space.sm, gap: space.md, paddingBottom: (inTab ? tabSpace : insets.bottom) + space.lg }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}>
        {error ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !items.length ? (
          <Empty pose={tab === "upcoming" ? "schedule" : "emptyState"} title={tab === "upcoming" ? "No upcoming bookings" : "No past bookings"} text="Book your first service today." action={<Button small title="Book a service" onPress={() => router.push("/(tabs)/book")} testID="bookings-empty-book-button" />} />
        ) : items.map((b) => <BookingCard key={b.id} b={b} />)}
      </ScrollView>
    </View>
  );
}
