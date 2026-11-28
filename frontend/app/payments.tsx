import React, { useCallback, useState } from "react";
import { Linking, Platform, RefreshControl, ScrollView, View } from "react-native";
import { useFocusEffect } from "expo-router";
import * as WebBrowser from "expo-web-browser";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, BACKEND_URL, fmtDate, money } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Empty, ErrorView, Header, Loading, T, toast } from "@/src/ui";

export default function Payments() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const [items, setItems] = useState<any[] | null>(null);
  const [error, setError] = useState("");
  const [opening, setOpening] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try { setItems(await api("/payments")); } catch (e: any) { setError(e.message); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const invoice = async (id: string) => {
    setOpening(id);
    try {
      const { url } = await api(`/payments/${id}/invoice-link`, { body: {} });
      const full = `${BACKEND_URL}${url}`;
      if (Platform.OS === "web") window.open(full, "_blank");
      else await WebBrowser.openBrowserAsync(full).catch(() => Linking.openURL(full));
    } catch (e: any) { toast(e.message, "error"); } finally { setOpening(""); }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="Payment history" />
      <ScrollView
        contentContainerStyle={{ padding: space.lg, gap: space.md, paddingBottom: insets.bottom + space.xl }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
      >
        {error ? <ErrorView message={error} onRetry={load} /> : !items ? <Loading /> : !items.length ? (
          <Empty icon="receipt" title="No payments yet" text="Your membership charges and booking payments will appear here." />
        ) : items.map((p) => (
          <Card key={p.id} testID={`payment-${p.id}`} style={{ gap: space.sm }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
              <T v="h3" style={{ flex: 1 }} numberOfLines={2}>{p.description}</T>
              <T v="h3" color={colors.brandPrimary}>{money(p.amount)}</T>
            </View>
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
              <T v="small" color={colors.muted} style={{ flex: 1 }}>{fmtDate(p.date.slice(0, 10), { day: "numeric", month: "short", year: "numeric" })} · incl. {money(p.gst)} GST</T>
              {p.autopay ? <Badge label="Autopay" status="active" /> : null}
            </View>
            <Button small variant="outline" icon="download" title="GST invoice" loading={opening === p.id} onPress={() => invoice(p.id)} testID={`payment-invoice-${p.id}`} />
          </Card>
        ))}
      </ScrollView>
    </View>
  );
}
