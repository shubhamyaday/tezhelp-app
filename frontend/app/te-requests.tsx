import React, { useCallback, useEffect, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { FeatureGuard } from "@/src/features";
import { api, fmtDate } from "@/src/api";
import VendorOffers from "@/src/components/VendorOffers";
import { TeRequestCard } from "@/src/components/TeRequestCard";
import { RequestGroup, TeRequest, friendlyDescription, prettyCategory, requestStatus } from "@/src/te/types";
import { radius, space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Empty, ErrorView, Header, Loading, T } from "@/src/ui";

type Summary = { request_id: string; category: string; subcategory?: string | null; status: string; status_label: string; description: string; created_at: string };

function TeRequestsScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { id: openId } = useLocalSearchParams<{ id?: string }>();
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
  useEffect(() => { if (openId) show(String(openId)); }, [openId]); // eslint-disable-line react-hooks/exhaustive-deps

  const show = async (id: string) => {
    setLoadingOne(id);
    try { setOpen((await api(`/te/requests/${id}`)).request); } catch (e: any) { setError(e.message); } finally { setLoadingOne(""); }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={open ? prettyCategory(open.subcategory || open.category) : "My requests"} subtitle={open ? `#${open.request_id.replace("REQ-", "")}` : "Everything you asked Tez for"} back={false} />
      <ScrollView
        contentContainerStyle={{ padding: space.lg, gap: space.md, paddingBottom: insets.bottom + space.xxl }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
      >
        <Button small variant="ghost" icon="chevron-left" title={open ? "All requests" : "Back to Tez"} testID="te-requests-back"
          onPress={() => (open ? (setOpen(null), load()) : router.canGoBack() ? router.back() : router.replace("/te"))} style={{ alignSelf: "flex-start" }} />
        {error ? <ErrorView message={error} onRetry={load} /> : null}
        {open ? <><TeRequestCard request={open} onChange={setOpen} /><VendorOffers requestId={open.request_id} /></> : rows === null && !error ? <Loading /> : null}
        {!open && rows && rows.length === 0 ? <Empty icon="inbox" title="No requests yet" text="When you ask Tez for something, it shows up here with its status." action={<Button title="Talk to Tez" onPress={() => router.push("/te")} testID="te-requests-empty-cta" />} /> : null}
        {!open ? (["action", "active", "done"] as RequestGroup[]).map((g) => {
          const list = (rows || []).filter((r) => requestStatus(r.status, r.status_label).group === g);
          if (!list.length) return null;
          return (
            <View key={g} style={{ gap: space.sm }}>
              <T v="caption" weight="bold" color={g === "action" ? colors.warning : colors.muted} style={{ textTransform: "uppercase", letterSpacing: 0.8, marginTop: space.sm }}>
                {g === "action" ? `Needs you · ${list.length}` : g === "active" ? `In progress · ${list.length}` : "Finished"}
              </T>
              {list.map((r) => {
                const st = requestStatus(r.status, r.status_label);
                const tone = st.tone === "muted" ? colors.muted : st.tone === "danger" ? colors.error : (colors as any)[st.tone];
                return (
                  <Card key={r.request_id} testID={`te-row-${r.request_id}`} onPress={() => show(r.request_id)}
                    style={{ padding: 0, overflow: "hidden", flexDirection: "row", opacity: loadingOne === r.request_id ? 0.6 : g === "done" ? 0.8 : 1 }}>
                    <View style={{ width: 4, backgroundColor: tone }} />
                    <View style={{ flex: 1, padding: space.md, gap: 6 }}>
                      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
                        <T v="h3" style={{ flex: 1 }} numberOfLines={1}>{prettyCategory(r.subcategory || r.category)}</T>
                        <View style={{ paddingHorizontal: 10, paddingVertical: 4, borderRadius: radius.pill, backgroundColor: colors.surfaceTertiary, flexShrink: 0 }}>
                          <T v="caption" weight="bold" color={tone} numberOfLines={1}>{st.label}</T>
                        </View>
                      </View>
                      <T v="small" color={colors.muted} numberOfLines={2}>{friendlyDescription(r.description)}</T>
                      <T v="caption" color={colors.muted}>{fmtDate(r.created_at)} · #{r.request_id.replace("REQ-", "")}</T>
                    </View>
                  </Card>
                );
              })}
            </View>
          );
        }) : null}
      </ScrollView>
    </View>
  );
}

export default function TeRequests() {
  return <FeatureGuard feature="tez_ai"><TeRequestsScreen /></FeatureGuard>;
}
