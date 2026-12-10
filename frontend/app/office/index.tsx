import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { Redirect, useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAuth } from "@/src/auth";
import { OverviewTab } from "@/src/office/overview";
import { InvoicesTab } from "@/src/office/invoices";
import { RepairsTab } from "@/src/office/repairs";
import { TeamTab } from "@/src/office/team";
import { TodayTab } from "@/src/office/today";
import { space, useTheme } from "@/src/theme";
import { Button, Chip, T } from "@/src/ui";

const TABS = [["overview", "Overview"], ["today", "Day detail"], ["team", "Team"], ["repairs", "Repairs"], ["invoices", "Invoices"]] as const;

/** The office's own dashboard: its sites and staff, who turned up, repairs and invoices. */
export default function Office() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { user, ready, signOut } = useAuth();
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("overview");
  const [tick, setTick] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  useFocusEffect(useCallback(() => setTick((t) => t + 1), []));
  if (!ready) return <View style={{ flex: 1, backgroundColor: colors.surface }} />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: "/office" } }} />;
  if (user.role !== "client") return <Redirect href="/" />;
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.lg, flexDirection: "row", alignItems: "center", gap: space.md }}>
        <View style={{ flex: 1 }}>
          <T v="caption" color={colors.muted}>TEZHELP FOR OFFICES</T>
          <T v="h1">Hello, {(user.name || "").split(" ")[0] || "there"}</T>
        </View>
        <Button small variant="danger" title="Log out" onPress={async () => { await signOut(); router.replace("/auth/login"); }} testID="office-logout" />
      </View>
      <View style={{ height: 56, justifyContent: "center", marginTop: space.sm }}>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm, paddingHorizontal: space.lg }}>
          {TABS.map(([k, l]) => <Chip key={k} label={l} selected={tab === k} onPress={() => setTab(k)} testID={`office-tab-${k}`} />)}
        </ScrollView>
      </View>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xxl, maxWidth: 900, width: "100%", alignSelf: "center" }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={() => { setRefreshing(true); setTick((t) => t + 1); setTimeout(() => setRefreshing(false), 600); }} />}>
        {tab === "overview" ? <OverviewTab tick={tick} go={(t) => setTab(t as any)} /> : null}
        {tab === "today" ? <TodayTab tick={tick} /> : null}
        {tab === "team" ? <TeamTab tick={tick} /> : null}
        {tab === "repairs" ? <RepairsTab tick={tick} /> : null}
        {tab === "invoices" ? <InvoicesTab tick={tick} /> : null}
      </ScrollView>
    </View>
  );
}
