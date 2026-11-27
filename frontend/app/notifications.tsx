import React, { useCallback, useState } from "react";
import { FlatList, Pressable, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Empty, ErrorView, Header, Icon, Loading, T } from "@/src/ui";

const ICONS: Record<string, any> = { booking_confirmed: "calendar-check", booking_update: "calendar-check", booking_reminder: "clock", membership: "badge-check", payment: "receipt", tez_reminder: "sparkles", account: "user-round" };

export default function Notifications() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { refresh } = useAuth();
  const [items, setItems] = useState<any[] | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setError("");
    try {
      setItems(await api("/notifications"));
      await api("/notifications/read-all", { method: "POST" });
      refresh();
    } catch (e: any) { setError(e.message); }
  }, [refresh]);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="Notifications" right={<Button small variant="ghost" title="Settings" onPress={() => router.push("/settings")} testID="notifications-settings-button" />} />
      {error ? <ErrorView message={error} onRetry={load} /> : !items ? <Loading /> : (
        <FlatList
          data={items}
          keyExtractor={(n) => n.id}
          contentContainerStyle={{ padding: space.lg, gap: space.sm, paddingBottom: insets.bottom + space.xl }}
          ListEmptyComponent={<Empty icon="bell" title="You're all caught up" text="Booking updates and Tez reminders will appear here." />}
          renderItem={({ item }) => (
            <Pressable testID={`notification-${item.id}`} onPress={() => item.link && router.push(item.link)} style={{ flexDirection: "row", gap: space.md, padding: space.lg, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, backgroundColor: item.read ? colors.surfaceSecondary : colors.surfaceTertiary }}>
              <View style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: colors.surfaceSecondary, alignItems: "center", justifyContent: "center" }}>
                <Icon name={ICONS[item.type] || "bell"} size={18} color={colors.brandPrimary} />
              </View>
              <View style={{ flex: 1, gap: 2 }}>
                <T v="h3">{item.title}</T>
                <T v="small" color={colors.onSurfaceSecondary}>{item.body}</T>
                <T v="caption" color={colors.muted}>{new Date(item.created_at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}</T>
              </View>
            </Pressable>
          )}
        />
      )}
    </View>
  );
}
