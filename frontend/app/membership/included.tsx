import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { useFocusEffect } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { Included } from "@/src/components/MemberHome";
import { IncludedView } from "@/src/components/IncludedView";
import { space, useTheme } from "@/src/theme";
import { Card, ErrorView, Header, Loading, T } from "@/src/ui";

export default function IncludedScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const [inc, setInc] = useState<Included | null | undefined>(undefined);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const load = useCallback(async () => {
    setError("");
    try { const r = await api("/membership/included"); setInc(r.membership || null); } catch (e: any) { setError(e.message); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="What's included" subtitle={inc ? `${inc.plan_name} plan` : ""} />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xxl }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}>
        {error ? <ErrorView message={error} onRetry={load} /> : inc === undefined ? <Loading /> : inc === null ? (
          <Card><T color={colors.muted}>You don&apos;t have an active membership.</T></Card>
        ) : (<>
          <IncludedView inc={inc} onChange={load} />
        </>)}
      </ScrollView>
    </View>
  );
}
