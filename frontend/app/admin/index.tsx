import React, { useCallback, useState } from "react";
import { Pressable, RefreshControl, ScrollView, View } from "react-native";
import { Redirect, useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAuth } from "@/src/auth";
import { Logo } from "@/src/laundry/kit";
import { FreshBanner, NotificationsSection, useAdminFeed } from "@/src/laundry/admin/notifications";
import { PoliciesSection } from "@/src/laundry/admin/policies";
import { AnalyticsSection, OverviewSection, RevenueSection } from "@/src/laundry/admin/reports";
import { PilotSection } from "@/src/laundry/admin/pilot";
import { SettingsSection } from "@/src/laundry/admin/settings";
import { AreasSection, ClaimsSection, CustomersSection, LiveOps, MoneySection, OrdersSection, PricesSection, ProsSection } from "@/src/laundry/admin/sections";
import { space, useTheme } from "@/src/theme";
import { useWide } from "@/src/useWide";
import { Button, Chip, T } from "@/src/ui";

const SECTIONS = [["notifications", "Notifications"], ["overview", "Overview"], ["ops", "Live Ops"], ["orders", "Orders & dispatch"], ["pilot", "Pilot"], ["pros", "Pros"], ["customers", "Customers"], ["areas", "Areas"], ["claims", "Claims"], ["revenue", "Revenue"], ["analytics", "Analytics"], ["money", "Money ledger"], ["prices", "Prices & offers"], ["settings", "Settings"], ["policies", "Policies"]] as const;

/** The TezHelp laundry admin dashboard. */
export default function Admin() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const wide = useWide();
  const { user, ready, signOut } = useAuth();
  const [section, setSection] = useState<(typeof SECTIONS)[number][0]>("overview");
  const [focus, setFocus] = useState("");
  const [tick, setTick] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  useFocusEffect(useCallback(() => setTick((t) => t + 1), []));
  const feed = useAdminFeed(ready && user?.role === "admin");          // keeps asking for news every 3 seconds, on every tab
  if (!ready) return <View style={{ flex: 1, backgroundColor: colors.surface }} />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: "/admin" } }} />;
  if (user.role !== "admin") return <Redirect href="/" />;
  const open = (id: string) => { setFocus(id); setSection("orders"); };
  const go = (s: string, id?: string) => { if (id) open(id); else setSection(s as any); };
  const label = SECTIONS.find(([k]) => k === section)![1];
  const body = (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: wide ? space.xl : space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xxl, maxWidth: 1180, width: "100%", alignSelf: "center" }}
      refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={() => { setRefreshing(true); setTick((t) => t + 1); setTimeout(() => setRefreshing(false), 600); }} />}>
      {wide ? <T v="h1">{label}</T> : null}
      {section === "notifications" ? <NotificationsSection hook={feed} go={go} /> : null}
      {section === "settings" ? <SettingsSection tick={tick} /> : null}
      {section === "policies" ? <PoliciesSection tick={tick} /> : null}
      {section === "overview" ? <OverviewSection tick={tick} /> : null}
      {section === "ops" ? <LiveOps tick={tick} open={open} /> : null}
      {section === "orders" ? <OrdersSection tick={tick} focus={focus} clear={() => setFocus("")} /> : null}
      {section === "pilot" ? <PilotSection tick={tick} go={go} /> : null}
      {section === "pros" ? <ProsSection tick={tick} /> : null}
      {section === "customers" ? <CustomersSection tick={tick} open={open} /> : null}
      {section === "areas" ? <AreasSection tick={tick} /> : null}
      {section === "claims" ? <ClaimsSection tick={tick} /> : null}
      {section === "revenue" ? <RevenueSection tick={tick} /> : null}
      {section === "analytics" ? <AnalyticsSection tick={tick} /> : null}
      {section === "money" ? <MoneySection tick={tick} /> : null}
      {section === "prices" ? <PricesSection tick={tick} /> : null}
    </ScrollView>
  );
  if (wide) {
    return (
      <View style={{ flex: 1, flexDirection: "row", backgroundColor: colors.surface }}>
        <FreshBanner hook={feed} go={go} />
        <View style={{ width: 248, backgroundColor: colors.surfaceInverse, paddingVertical: space.xl, paddingHorizontal: space.md, gap: space.xl }}>
          <View style={{ paddingHorizontal: space.sm, gap: 6 }}><Logo size={36} light /><T v="caption" color="#B9A6BD">ADMIN DASHBOARD</T></View>
          <View style={{ gap: 2 }}>
            {SECTIONS.map(([k, l]) => (
              <Pressable key={k} testID={`nav-${k}`} onPress={() => setSection(k)} style={{ minHeight: 44, borderRadius: 12, paddingHorizontal: space.md, flexDirection: "row", alignItems: "center", gap: 8, backgroundColor: section === k ? "rgba(255,255,255,0.12)" : "transparent" }}>
                <T weight={section === k ? "bold" : "medium"} color="#fff" style={{ flex: 1 }}>{l}</T>
                {k === "notifications" && feed.unread ? <View testID="nav-badge" style={{ minWidth: 22, height: 22, borderRadius: 11, paddingHorizontal: 6, backgroundColor: "#E5484D", alignItems: "center", justifyContent: "center" }}><T v="caption" weight="extrabold" color="#fff">{feed.unread > 99 ? "99+" : feed.unread}</T></View> : null}
              </Pressable>
            ))}
          </View>
          <View style={{ flex: 1 }} />
          <Button small variant="light" title="Log out" onPress={async () => { await signOut(); router.replace("/"); }} />
        </View>
        <View style={{ flex: 1 }}>{body}</View>
      </View>
    );
  }
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <FreshBanner hook={feed} go={go} />
      <View style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.lg, flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <Logo size={28} /><Button small variant="danger" title="Log out" onPress={async () => { await signOut(); router.replace("/"); }} />
      </View>
      <View style={{ height: 56, justifyContent: "center" }}>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm, paddingHorizontal: space.lg }}>
          {SECTIONS.map(([k, l]) => <Chip key={k} label={k === "notifications" && feed.unread ? `${l} (${feed.unread})` : l} selected={section === k} onPress={() => setSection(k)} testID={`nav-${k}`} />)}
        </ScrollView>
      </View>
      {body}
    </View>
  );
}
