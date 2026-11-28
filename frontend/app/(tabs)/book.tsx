import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { useFocusEffect } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import { ServiceCard } from "@/src/components/ServiceCard";
import { useTabBarSpace } from "@/src/navigation";
import { space, useTheme } from "@/src/theme";
import { Empty, ErrorView, Loading, T } from "@/src/ui";

export default function Services() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const tabSpace = useTabBarSpace();
  const { isMember } = useAuth();
  const [services, setServices] = useState<any[] | null>(null);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try {
      setServices(await api("/catalog/services", { auth: false }));
    } catch (e: any) {
      setError(e.message);
    }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const active = (services || []).filter((s) => !s.coming_soon);
  const soon = (services || []).filter((s) => s.coming_soon);

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.md, paddingHorizontal: space.lg, paddingBottom: space.md, gap: 4 }}>
        <T v="display" testID="services-title">Our Services</T>
        <T color={colors.muted}>{isMember ? "Your member prices are applied automatically." : "Book any service — no membership needed."}</T>
      </View>
      <ScrollView
        contentContainerStyle={{ padding: space.lg, paddingTop: space.sm, gap: space.lg, paddingBottom: tabSpace + space.lg }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
      >
        {error ? <ErrorView message={error} onRetry={load} /> : !services ? <Loading /> : !services.length ? (
          <Empty pose="emptyState" title="No services open right now" text="TezHelp will open bookings here soon." />
        ) : (
          <>
            {active.map((s) => <ServiceCard key={s.id} s={s} isMember={isMember} />)}
            {soon.length ? <T v="label" color={colors.muted} style={{ marginTop: space.sm }}>COMING SOON</T> : null}
            {soon.map((s) => <ServiceCard key={s.id} s={s} isMember={isMember} />)}
          </>
        )}
      </ScrollView>
    </View>
  );
}
