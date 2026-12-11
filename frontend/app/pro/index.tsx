import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { Redirect, useFocusEffect } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAuth } from "@/src/auth";
import { useT } from "@/src/i18n";
import { BottomTabs, Logo, usePoll } from "@/src/laundry/kit";
import { EarningsTab, MeTab } from "@/src/laundry/pro/earnings";
import { JobsTab } from "@/src/laundry/pro/jobs";
import { space, useTheme } from "@/src/theme";
import { Loading } from "@/src/ui";

/** The Laundry Pro app: Jobs, Earnings, Me. Bigger text and buttons than the customer app. */
export default function ProHome() {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const { user, ready } = useAuth();
  const [tab, setTab] = useState("jobs");
  const [tick, setTick] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  const me = usePoll<any>("/laundry/pro/me", [tick, user?.id], 15);
  useFocusEffect(useCallback(() => setTick((x) => x + 1), []));
  if (!ready) return <View style={{ flex: 1, backgroundColor: colors.surface }} />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: "/pro" } }} />;
  if (user.role !== "pro") return <Redirect href="/" />;
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.lg, paddingBottom: space.sm }}><Logo size={32} /></View>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.lg, paddingBottom: space.xxl, maxWidth: 640, width: "100%", alignSelf: "center" }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={() => { setRefreshing(true); setTick((x) => x + 1); setTimeout(() => setRefreshing(false), 600); }} />}>
        {!me.data ? <Loading /> : tab === "jobs" ? <JobsTab me={me.data} reloadMe={me.reload} tick={tick} /> : tab === "earnings" ? <EarningsTab me={me.data} reloadMe={me.reload} tick={tick} /> : <MeTab me={me.data} reloadMe={me.reload} />}
      </ScrollView>
      <BottomTabs big value={tab} onChange={setTab} tabs={[["jobs", t("Jobs"), "briefcase"], ["earnings", t("Earnings"), "wallet"], ["me", t("Me"), "user"]]} />
    </View>
  );
}
