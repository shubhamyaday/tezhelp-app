import React from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { Redirect, useLocalSearchParams } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAuth } from "@/src/auth";
import { OrderDetail } from "@/src/laundry/customer/orders";
import { space, useTheme } from "@/src/theme";
import { Header } from "@/src/ui";

export default function OrderScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user, ready } = useAuth();
  if (!ready) return <View style={{ flex: 1, backgroundColor: colors.surface }} />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: `/orders/${id}` } }} />;
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="Your order" />
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.lg, paddingBottom: insets.bottom + space.xxl, maxWidth: 640, width: "100%", alignSelf: "center" }}>
        <OrderDetail id={String(id)} />
      </ScrollView>
    </View>
  );
}
