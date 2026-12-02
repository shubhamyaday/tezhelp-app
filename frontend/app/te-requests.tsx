import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate } from "@/src/api";
import VendorOffers from "@/src/components/VendorOffers";
import { TeRequestCard } from "@/src/components/TeRequestCard";
import { TeRequest, prettyCategory } from "@/src/te/types";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Empty, ErrorView, Header, Loading, T } from "@/src/ui";

type Summary = { request_id: string; category: string; subcategory?: string | null; status: string; status_label: string; description: string; created_at: string };

export default function TeRequests() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const [rows, setRows] = useState<Summary[] | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<TeRequest | null>(null);
  const [loadingOne, setLoadingOne] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try { setRows(await api("/te/requests")); } catch (e: any) { setError(e.message); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const show = async (id: string) => {
    setLoadingOne(id);
    try { setOpen((await api(`/te/requests/${id}`)).request); } catch (e: any) { setError(e.message); } finally { setLoadingOne(""); }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={open ? open.request_id : "My requests"} subtitle="Raised with Tez" back={false} />
      <ScrollView
        contentContainerStyle={{ padding: space.lg, gap: space.md, paddingBottom: insets.bottom + space.xxl }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
      >
        <Button small variant="ghost" icon="chevron-left" title={open ? "All requests" : "Back to Tez"} testID="te-requests-back"
          onPress={() => (open ? (setOpen(null), load()) : router.canGoBack() ? router.back() : router.replace("/te"))} style={{ alignSelf: "flex-start" }} />
        {error ? <ErrorView message={error} onRetry={load} /> : null}
        {open ? <><TeRequestCard request={open} onChange={setOpen} /><VendorOffers requestId={open.request_id} /></> : rows === null && !error ? <Loading /> : null}
        {!open && rows && rows.length === 0 ? <Empty icon="inbox" title="No requests yet" text="When you ask Tez for something, it shows up here with its status." action={<Button title="Talk to Tez" onPress={() => router.push("/te")} testID="te-requests-empty-cta" />} /> : null}
        {!open ? (rows || []).map((r) => (
          <Card key={r.request_id} testID={`te-row-${r.request_id}`} onPress={() => show(r.request_id)} style={{ gap: 4, opacity: loadingOne === r.request_id ? 0.6 : 1 }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
              <T v="h3" style={{ flex: 1 }}>{prettyCategory(r.subcategory || r.category)}</T>
              <Badge label={r.status_label} />
            </View>
            <T v="small" color={colors.muted} numberOfLines={2}>{r.description}</T>
            <T v="caption" color={colors.muted}>{r.request_id} · {fmtDate(r.created_at)}</T>
          </Card>
        )) : null}
      </ScrollView>
    </View>
  );
}
