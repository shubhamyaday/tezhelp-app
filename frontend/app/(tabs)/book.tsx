import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { Image } from "expo-image";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, money } from "@/src/api";
import { useAuth } from "@/src/auth";
import { usesNativeTabs } from "@/src/navigation";
import { radius, space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Icon, Loading, T } from "@/src/ui";

export default function Book() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { membership, isMember } = useAuth();
  const [services, setServices] = useState<any[] | null>(null);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [cat, setCat] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      setServices(await api("/catalog/services", { auth: false }));
    } catch (e: any) {
      setError(e.message);
    }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const covered = (id: string) => isMember && membership?.plan_snapshot?.included_service_ids?.includes(id);

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.md, paddingHorizontal: space.lg, paddingBottom: space.md }}>
        <T v="display">Book a service</T>
        <T color={colors.muted}>Pick a service, choose your home and a slot. It takes a minute.</T>
      </View>
      <ScrollView
        contentContainerStyle={{ padding: space.lg, paddingTop: space.sm, gap: space.lg, paddingBottom: (usesNativeTabs ? insets.bottom : 0) + space.xl }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
      >
        <View style={{ flexDirection: "row", gap: space.md }}>
          <Card testID="entry-one-time" style={{ flex: 1, gap: 4 }}>
            <Icon name="calendar-plus" size={22} color={colors.brandPrimary} />
            <T v="h3">One-time service</T>
            <T v="caption" color={colors.muted}>Book once, pay per visit.</T>
          </Card>
          <Card tone="brand" testID="entry-membership" onPress={() => router.push("/(tabs)/membership")} style={{ flex: 1, gap: 4 }}>
            <Icon name="badge-check" size={22} color={colors.onBrand} />
            <T v="h3" color={colors.onBrand}>Explore memberships</T>
            <T v="caption" color={colors.onBrand}>Recurring care, better value.</T>
          </Card>
        </View>
        {services && new Set(services.map((s) => s.category)).size > 1 ? (
          <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0 }} contentContainerStyle={{ gap: space.sm }}>
            {["", ...Array.from(new Set(services.map((s) => s.category || "Other")))].map((c) => <Chip key={c || "all"} label={c || "All"} selected={cat === c} onPress={() => setCat(c)} testID={`book-category-${c || "all"}`} />)}
          </ScrollView>
        ) : null}
        {error ? <ErrorView message={error} onRetry={load} /> : !services ? <Loading /> : !services.length ? (
          <Empty pose="emptyState" title="No services open right now" text="TezHelp will open bookings here soon." />
        ) : services.filter((s) => !cat || (s.category || "Other") === cat).map((s) => (
          <Card key={s.id} testID={`book-service-${s.id}`} style={{ padding: 0, overflow: "hidden", borderRadius: radius.xl }}>
            <Image source={{ uri: s.image_url }} style={{ width: "100%", height: 160 }} contentFit="cover" transition={200} />
            <View style={{ padding: space.xl, gap: space.sm }}>
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                <T v="h1">{s.name}</T>
                {covered(s.id) ? <Badge label="In your membership" status="active" /> : null}
              </View>
              <T color={colors.muted}>{s.description}</T>
              <View style={{ flexDirection: "row", gap: space.lg, marginTop: space.xs }}>
                <View style={{ flexDirection: "row", gap: 6, alignItems: "center" }}>
                  <Icon name="clock" size={16} color={colors.brandPrimary} />
                  <T v="small" weight="semibold">~{s.duration_mins} mins</T>
                </View>
                <View style={{ flexDirection: "row", gap: 6, alignItems: "center" }}>
                  <Icon name="wallet" size={16} color={colors.brandPrimary} />
                  <T v="small" weight="semibold">{covered(s.id) && membership!.visits_remaining > 0 ? "Covered visit" : `${money(s.price)} + ${s.gst_rate}% GST`}</T>
                </View>
              </View>
              {s.includes?.length ? (
                <View style={{ gap: 6, marginTop: space.sm }}>
                  <T v="label" color={colors.muted}>WHAT'S INCLUDED</T>
                  {s.includes.map((i: string) => (
                    <View key={i} style={{ flexDirection: "row", gap: space.sm }}>
                      <Icon name="check" size={16} color={colors.success} />
                      <T v="small" style={{ flex: 1 }}>{i}</T>
                    </View>
                  ))}
                </View>
              ) : null}
              <Button style={{ marginTop: space.md }} testID={`book-service-button-${s.id}`} title={covered(s.id) ? "Book covered visit" : s.one_time_enabled ? "Book now" : "Members only"} disabled={!covered(s.id) && !s.one_time_enabled} onPress={() => router.push(`/booking/${s.id}`)} />
            </View>
          </Card>
        ))}
        <Card tone="sage" onPress={() => router.push("/bookings")} testID="book-my-bookings-link" style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <Icon name="calendar-check" size={22} color={colors.brandPrimary} />
          <T v="h3" style={{ flex: 1 }}>My bookings</T>
          <Icon name="chevron-right" size={20} color={colors.brandPrimary} />
        </Card>
      </ScrollView>
    </View>
  );
}
