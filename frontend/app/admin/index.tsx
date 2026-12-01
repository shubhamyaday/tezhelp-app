import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { Redirect, useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAuth } from "@/src/auth";
import { BookingsSection, CatalogSection, CustomersSection, MembershipsSection, Overview } from "@/src/admin/sections";
import { ImportSection, TezSection } from "@/src/admin/more";
import { HomesSection } from "@/src/admin/homes";
import { TeSection } from "@/src/admin/te";
import { PartnersSection, RevenueSection, ReviewsSection } from "@/src/admin/insights";
import { space, useTheme } from "@/src/theme";
import { Button, Chip, T } from "@/src/ui";

const SECTIONS = [
  ["overview", "Overview"], ["revenue", "Revenue"], ["bookings", "Bookings"], ["partners", "Partners"], ["customers", "Customers"], ["memberships", "Memberships"],
  ["catalog", "Services & add-ons"], ["reviews", "Reviews"], ["import", "CSV import"], ["homes", "Homes"], ["te", "Tez requests"], ["tez", "Tez settings (WhatsApp, hours)"],
] as const;

export default function Admin() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { user, ready, signOut } = useAuth();
  const [section, setSection] = useState<(typeof SECTIONS)[number][0]>("overview");
  const [tick, setTick] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  useFocusEffect(useCallback(() => setTick((t) => t + 1), []));

  if (!ready) return <View style={{ flex: 1, backgroundColor: colors.surface }} />;
  if (user?.role !== "admin") return <Redirect href="/(tabs)/home" />;
  const props = { tick, go: setSection as any };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.lg, flexDirection: "row", alignItems: "center", gap: space.md }}>
        <View style={{ flex: 1 }}>
          <T v="caption" color={colors.muted}>TEZHELP ADMIN</T>
          <T v="h1">Dashboard</T>
        </View>
        <Button small variant="secondary" title="App" onPress={() => router.push("/(tabs)/home")} testID="admin-open-app-button" />
        <Button small variant="danger" title="Log out" onPress={async () => { await signOut(); router.replace("/(tabs)/home"); }} testID="admin-logout-button" />
      </View>
      <View style={{ height: 56, justifyContent: "center", marginTop: space.sm }}>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm, paddingHorizontal: space.lg }}>
          {SECTIONS.map(([k, l]) => <Chip key={k} label={l} selected={section === k} onPress={() => setSection(k)} testID={`admin-section-${k}`} />)}
        </ScrollView>
      </View>
      <ScrollView
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={{ padding: space.lg, paddingTop: space.sm, gap: space.lg, paddingBottom: insets.bottom + space.xxl }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={() => { setRefreshing(true); setTick((t) => t + 1); setTimeout(() => setRefreshing(false), 600); }} />}
      >
        {section === "overview" ? <Overview {...props} /> : null}
        {section === "revenue" ? <RevenueSection {...props} /> : null}
        {section === "partners" ? <PartnersSection {...props} /> : null}
        {section === "reviews" ? <ReviewsSection {...props} /> : null}
        {section === "bookings" ? <BookingsSection {...props} /> : null}
        {section === "customers" ? <CustomersSection {...props} /> : null}
        {section === "memberships" ? <MembershipsSection {...props} /> : null}
        {section === "catalog" ? <CatalogSection {...props} /> : null}
        {section === "import" ? <ImportSection {...props} /> : null}
        {section === "homes" ? <HomesSection {...props} /> : null}
        {section === "te" ? <TeSection {...props} /> : null}
        {section === "tez" ? <TezSection {...props} /> : null}
      </ScrollView>
    </View>
  );
}
