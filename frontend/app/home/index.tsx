import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { Redirect, useFocusEffect } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAuth } from "@/src/auth";
import { AccountTab } from "@/src/laundry/customer/account";
import { BookTab } from "@/src/laundry/customer/book";
import { WalletTab } from "@/src/laundry/wallet";
import { OrdersTab } from "@/src/laundry/customer/orders";
import { BottomTabs, Logo } from "@/src/laundry/kit";
import { space, useTheme } from "@/src/theme";
import { useT } from "@/src/i18n";

/** The customer app: Book, Orders, Account. */
export default function Home() {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const { user, ready } = useAuth();
  const [tab, setTab] = useState("book");
  const [tick, setTick] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  useFocusEffect(useCallback(() => setTick((x) => x + 1), []));
  if (!ready) return <View style={{ flex: 1, backgroundColor: colors.surface }} />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: "/home" } }} />;
  if (user.role !== "customer") return <Redirect href="/" />;
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.lg, paddingBottom: space.sm }}><Logo size={32} /></View>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.lg, paddingBottom: space.xxl, maxWidth: 640, width: "100%", alignSelf: "center" }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={() => { setRefreshing(true); setTick((x) => x + 1); setTimeout(() => setRefreshing(false), 600); }} />}>
        {tab === "book" ? <BookTab tick={tick} onWallet={() => setTab("wallet")} /> : null}
        {tab === "orders" ? <OrdersTab tick={tick} onBook={() => setTab("book")} /> : null}
        {tab === "wallet" ? <WalletTab tick={tick} /> : null}
        {tab === "account" ? <AccountTab /> : null}
      </ScrollView>
      <BottomTabs value={tab} onChange={setTab} tabs={[["book", t("Book"), "washing-machine"], ["orders", t("Orders"), "package"], ["wallet", t("Wallet"), "wallet"], ["account", t("Account"), "user"]]} />
    </View>
  );
}
