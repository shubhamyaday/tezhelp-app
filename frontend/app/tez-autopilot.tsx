import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, Switch, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { FeatureGuard } from "@/src/features";
import { api, fmtDateTime } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Chip, ErrorView, Header, Input, Loading, T, toast } from "@/src/ui";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const WINDOWS: [string, string][] = [["any", "Any time"], ["morning", "Morning"], ["afternoon", "Afternoon"], ["evening", "Evening"]];
const KIND_LABEL: Record<string, string> = { preference: "Preference", access: "Access", vendor: "Vendor", appliance: "Appliance", routine: "Routine", note: "Note" };

function TezAutopilotScreen() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const [ap, setAp] = useState<any>(null);
  const [facts, setFacts] = useState<any[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [key, setKey] = useState("");
  const [val, setVal] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const [a, m] = await Promise.all([api("/te/autopilot"), api("/te/memory")]);
      setAp(a); setFacts(m.facts || []);
    } catch (e: any) { setError(e.message); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const save = async (patch: any, k = "save") => {
    setBusy(k);
    try { const r = await api("/te/autopilot", { method: "PUT", body: patch }); setAp((x: any) => ({ ...x, mandate: r.mandate })); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const m = ap?.mandate;
  const toggleDay = (i: number) => { const cur: number[] = m.preferred_days || []; save({ preferred_days: cur.includes(i) ? cur.filter((d) => d !== i) : [...cur, i] }); };
  const addFact = async () => {
    setBusy("fact");
    try { await api("/te/memory", { method: "POST", body: { key: key.trim(), value: val.trim(), kind: "note" } }); setKey(""); setVal(""); await load(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const forget = async (k: string) => { try { await api(`/te/memory/${encodeURIComponent(k)}`, { method: "DELETE" }); await load(); } catch (e: any) { toast(e.message, "error"); } };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="Autopilot" subtitle="Let Tez run your routine" back={false} />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xxl }}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}>
        <Button small variant="ghost" icon="chevron-left" title="Back to Tez" onPress={() => (router.canGoBack() ? router.back() : router.replace("/te"))} style={{ alignSelf: "flex-start" }} />
        {error ? <ErrorView message={error} onRetry={load} /> : !ap ? <Loading /> : !ap.available ? <Card><T color={colors.muted}>Autopilot isn't available right now.</T></Card> : (<>
          <Card style={{ gap: space.md }} testID="autopilot-card">
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <View style={{ flex: 1 }}>
                <T v="h3">Book my visits for me</T>
                <T v="small" color={colors.muted}>Tez books your plan's included visits on the days and times you choose, and tells you each time. You can change or cancel any visit.</T>
              </View>
              <Switch testID="autopilot-switch" value={!!m.enabled} onValueChange={(v) => save({ enabled: v }, "enable")} trackColor={{ true: colors.brandPrimary }} disabled={busy === "enable"} />
            </View>
            {ap.switched_off_by_admin ? <T v="small" color={colors.warning}>Autopilot is paused by TezHelp for now.</T> : null}
            <View style={{ padding: space.md, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary, gap: 2 }}>
              <T v="small" weight="bold">What Tez will never do on its own</T>
              <T v="small" color={colors.muted}>Spend your money, book anything your plan doesn't already cover, or change your plan. Those always wait for your tap.</T>
            </View>
            {m.enabled ? (<>
              <T v="label" color={colors.muted}>PREFERRED DAYS (NONE = ANY DAY)</T>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                {DAYS.map((d, i) => <Chip key={d} label={d} selected={(m.preferred_days || []).includes(i)} onPress={() => toggleDay(i)} testID={`autopilot-day-${i}`} />)}
              </View>
              <T v="label" color={colors.muted}>TIME OF DAY</T>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                {WINDOWS.map(([k, l]) => <Chip key={k} label={l} selected={m.preferred_window === k} onPress={() => save({ preferred_window: k })} />)}
              </View>
              <T v="label" color={colors.muted}>MOST VISITS TEZ MAY BOOK IN A WEEK</T>
              <View style={{ flexDirection: "row", gap: space.sm }}>
                {[1, 2, 3, 4].map((n) => <Chip key={n} label={String(n)} selected={m.max_per_week === n} onPress={() => save({ max_per_week: n })} />)}
              </View>
              <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
                <T style={{ flex: 1 }} weight="semibold">Pause for now</T>
                <Switch testID="autopilot-pause" value={!!m.paused} onValueChange={(v) => save({ paused: v }, "pause")} trackColor={{ true: colors.warning }} />
              </View>
            </>) : null}
          </Card>

          <Card style={{ gap: space.sm }} testID="autopilot-activity">
            <T v="h3">What Tez did for you</T>
            {(ap.activity || []).length === 0 ? <T v="small" color={colors.muted}>Nothing yet.</T> : ap.activity.map((a: any, i: number) => (
              <View key={i} style={{ gap: 2 }}>
                <T v="small">{a.summary}</T>
                <T v="caption" color={colors.muted}>{fmtDateTime(a.at)}</T>
              </View>
            ))}
          </Card>

          <Card style={{ gap: space.sm }} testID="memory-card">
            <T v="h3">What Tez remembers</T>
            <T v="caption" color={colors.muted}>Tez uses these to avoid asking twice. Delete anything you don't want kept.</T>
            {facts.length === 0 ? <T v="small" color={colors.muted}>Nothing yet. Tell Tez your preferences in chat, or add one below.</T> : facts.map((f) => (
              <View key={f.key} style={{ flexDirection: "row", alignItems: "center", gap: space.sm, padding: space.sm, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary }}>
                <View style={{ flex: 1 }}>
                  <T v="caption" weight="bold" color={colors.muted}>{KIND_LABEL[f.kind] || "Note"} · {String(f.key).replace(/_/g, " ")}</T>
                  <T>{f.value}</T>
                </View>
                <Button small variant="ghost" title="Forget" onPress={() => forget(f.key)} testID={`memory-forget-${f.key}`} />
              </View>
            ))}
            <Input label="Add something" value={key} onChangeText={setKey} placeholder="e.g. Gate access" testID="memory-key" />
            <Input value={val} onChangeText={setVal} placeholder="e.g. Guard at the gate has the spare key" testID="memory-value" />
            <Button small title="Remember this" disabled={key.trim().length < 2 || val.trim().length < 2} loading={busy === "fact"} onPress={addFact} testID="memory-add" style={{ alignSelf: "flex-start" }} />
          </Card>
        </>)}
      </ScrollView>
    </View>
  );
}

export default function TezAutopilot() {
  return <FeatureGuard feature="tez_ai"><TezAutopilotScreen /></FeatureGuard>;
}
