import React, { useCallback, useState } from "react";
import { Pressable, RefreshControl, ScrollView, View } from "react-native";
import { Redirect, useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAuth } from "@/src/auth";
import { AttendanceSection } from "@/src/admin/attendance";
import { ClientsSection } from "@/src/admin/clients";
import { TicketsSection } from "@/src/admin/tickets";
import { OfficeLeadsSection } from "@/src/admin/enquiries";
import { TodaySection } from "@/src/admin/today";
import { StaffSection } from "@/src/admin/staff";
import { BillingSection } from "@/src/admin/billing";
import { ReportsSection } from "@/src/admin/reports";
import { radius, space, useTheme } from "@/src/theme";
import { useWide } from "@/src/useWide";
import { Button, Chip, T } from "@/src/ui";

const DESK_GROUPS: [string, string[]][] = [
  ["", ["today"]],
  ["Daily work", ["attendance", "tickets", "clients", "staff"]],
  ["Money", ["billing", "reports"]],
  ["Growth", ["office_leads"]],
];

const SECTIONS = [
  ["today", "Today"], ["attendance", "Attendance & checklists"], ["tickets", "Repair tickets"], ["clients", "Clients & sites"], ["staff", "Staff"],
  ["billing", "Billing"], ["reports", "Reports"], ["office_leads", "Enquiries"],
] as const;

export default function Admin() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { user, ready, signOut } = useAuth();
  const wide = useWide();
  const [section, setSection] = useState<(typeof SECTIONS)[number][0]>("today");
  const [tick, setTick] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  useFocusEffect(useCallback(() => setTick((t) => t + 1), []));

  if (!ready) return <View style={{ flex: 1, backgroundColor: colors.surface }} />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: "/admin" } }} />;
  if (user.role !== "admin") return <Redirect href="/offices" />;
  const props = { tick, go: setSection as any };

  const hidden: string[] = [];
  const label = (k: string) => SECTIONS.find(([x]) => x === k)?.[1] ?? k;
  const content = (
    <ScrollView
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={{ padding: space.lg, paddingTop: space.sm, gap: space.lg, paddingBottom: insets.bottom + space.xxl, ...(wide ? { padding: space.xl, paddingTop: space.xl, maxWidth: 1180, width: "100%", alignSelf: "center" } : {}) }}
      refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={() => { setRefreshing(true); setTick((t) => t + 1); setTimeout(() => setRefreshing(false), 600); }} />}
    >
      {wide ? <T v="h1">{label(section)}</T> : null}
      {section === "today" ? <TodaySection {...props} /> : null}
      {section === "attendance" ? <AttendanceSection {...props} /> : null}
      {section === "tickets" ? <TicketsSection {...props} /> : null}
      {section === "clients" ? <ClientsSection {...props} /> : null}
      {section === "staff" ? <StaffSection {...props} /> : null}
      {section === "billing" ? <BillingSection {...props} /> : null}
      {section === "reports" ? <ReportsSection {...props} /> : null}
      {section === "office_leads" ? <OfficeLeadsSection {...props} /> : null}
    </ScrollView>
  );

  if (wide) {
    return (
      <View style={{ flex: 1, flexDirection: "row", backgroundColor: colors.surface }}>
        <View style={{ width: 248, backgroundColor: colors.surfaceInverse, paddingVertical: space.xl, paddingHorizontal: space.md, gap: space.xl }}>
          <View style={{ paddingHorizontal: space.sm, gap: 2 }}>
            <T v="h2" color={colors.onSurfaceInverse}>TezHelp</T>
            <T v="caption" color="#9FB5A9">ADMIN DASHBOARD</T>
          </View>
          <ScrollView contentContainerStyle={{ gap: space.lg }}>
            {DESK_GROUPS.map(([group, all]) => { const keys = all.filter((k) => !hidden.includes(k)); return (
              <View key={group} style={{ gap: 2 }}>
                {group ? <T v="caption" color="#7E968A" style={{ paddingHorizontal: space.sm, paddingBottom: 4 }}>{group.toUpperCase()}</T> : null}
                {keys.map((k) => {
                  const on = section === k;
                  return (
                    <Pressable key={k} testID={`admin-section-${k}`} onPress={() => setSection(k as any)} style={({ hovered }: any) => ({ paddingVertical: 10, paddingHorizontal: space.sm, borderRadius: radius.md, backgroundColor: on ? colors.brandPrimary : hovered ? "rgba(255,255,255,0.07)" : "transparent" })}>
                      <T v="body" color={on ? colors.onBrand : "#DCE7E0"} weight={on ? "bold" : "medium"}>{label(k)}</T>
                    </Pressable>
                  );
                })}
              </View>
            ); })}
          </ScrollView>
          <View style={{ gap: space.sm }}>
            <T v="small" color="#9FB5A9" numberOfLines={1} style={{ paddingHorizontal: space.sm }}>{user.name || user.mobile || "Admin"}</T>
            <Button small variant="danger" title="Log out" onPress={async () => { await signOut(); router.replace("/auth/login"); }} testID="admin-logout-button" />
          </View>
        </View>
        <View style={{ flex: 1 }}>{content}</View>
      </View>
    );
  }

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.lg, flexDirection: "row", alignItems: "center", gap: space.md }}>
        <View style={{ flex: 1 }}>
          <T v="caption" color={colors.muted}>TEZHELP ADMIN</T>
          <T v="h1">Dashboard</T>
        </View>
        <Button small variant="danger" title="Log out" onPress={async () => { await signOut(); router.replace("/offices"); }} testID="admin-logout-button" />
      </View>
      <View style={{ height: 56, justifyContent: "center", marginTop: space.sm }}>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm, paddingHorizontal: space.lg }}>
          {SECTIONS.filter(([k]) => !hidden.includes(k)).map(([k, l]) => <Chip key={k} label={l} selected={section === k} onPress={() => setSection(k)} testID={`admin-section-${k}`} />)}
        </ScrollView>
      </View>
      {content}
    </View>
  );
}
