import React, { useCallback, useState } from "react";
import { Switch, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";

import { api, fmtDateTime } from "@/src/api";
import { friendlyDescription, prettyCategory, requestStatus } from "@/src/te/types";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Chip, Icon, Loading, T, toast } from "@/src/ui";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const WINDOWS: [string, string][] = [["any", "Any time"], ["morning", "Morning"], ["afternoon", "Afternoon"], ["evening", "Evening"]];

/** Requests and Autopilot, right on the Tez AI screen so members can use them without opening the chat first. */
export default function TezDesk({ reqs }: { reqs: any[] | null }) {
  const { colors } = useTheme();
  const router = useRouter();
  const [tab, setTab] = useState<"requests" | "autopilot">("requests");
  const [ap, setAp] = useState<any>(null);
  const [busy, setBusy] = useState("");

  const loadAp = useCallback(() => { api("/te/autopilot").then(setAp).catch(() => setAp({ available: false })); }, []);
  useFocusEffect(useCallback(() => { loadAp(); }, [loadAp]));

  const save = async (patch: any, k: string) => {
    setBusy(k);
    try { const r = await api("/te/autopilot", { method: "PUT", body: patch }); setAp((x: any) => ({ ...x, mandate: r.mandate })); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };

  const group = (g: string) => (reqs || []).filter((r) => requestStatus(r.status, r.status_label).group === g);
  const needs = group("action"), active = group("active"), done = group("done").slice(0, 3);
  const m = ap?.mandate;
  const toggleDay = (i: number) => { const cur: number[] = m.preferred_days || []; save({ preferred_days: cur.includes(i) ? cur.filter((d) => d !== i) : [...cur, i] }, "days"); };

  const row = (r: any) => {
    const st = requestStatus(r.status, r.status_label);
    const tone = st.tone === "muted" ? colors.muted : st.tone === "danger" ? colors.error : (colors as any)[st.tone];
    return (
      <Card key={r.request_id} testID={`tez-active-${r.request_id}`} onPress={() => router.push(`/te-requests?id=${r.request_id}` as any)} style={{ padding: 0, overflow: "hidden", flexDirection: "row", opacity: st.group === "done" ? 0.8 : 1 }}>
        <View style={{ width: 4, backgroundColor: tone }} />
        <View style={{ flex: 1, padding: space.md, gap: 6 }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <T v="h3" style={{ flex: 1 }} numberOfLines={1}>{prettyCategory(r.subcategory || r.category)}</T>
            <View style={{ paddingHorizontal: 10, paddingVertical: 4, borderRadius: radius.pill, backgroundColor: st.group === "action" ? colors.warningSoft : colors.surfaceTertiary }}>
              <T v="caption" weight="bold" color={tone} numberOfLines={1}>{st.label}</T>
            </View>
          </View>
          <T v="small" color={colors.muted} numberOfLines={2}>{friendlyDescription(r.description)}</T>
        </View>
      </Card>
    );
  };
  const label = (t: string, c: string) => <T v="caption" weight="bold" color={c} style={{ textTransform: "uppercase", letterSpacing: 0.8 }}>{t}</T>;

  return (
    <View style={{ gap: space.md }} testID="tez-desk">
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <Chip testID="tez-tab-requests" label={`Requests${(needs.length + active.length) ? ` (${needs.length + active.length})` : ""}`} selected={tab === "requests"} onPress={() => setTab("requests")} />
        <Chip testID="tez-tab-autopilot" label={`Autopilot${m?.enabled ? " · On" : ""}`} selected={tab === "autopilot"} onPress={() => setTab("autopilot")} />
      </View>

      {tab === "requests" ? (
        <View style={{ gap: space.sm }} testID="membership-active-requests">
          {reqs === null ? <Loading /> : !(needs.length + active.length + done.length) ? (
            <Card style={{ alignItems: "center", gap: 4, paddingVertical: space.xl }}>
              <Icon name="inbox" size={22} color={colors.muted} />
              <T weight="semibold">No requests yet</T>
              <T v="small" color={colors.muted} style={{ textAlign: "center" }}>When you ask Tez for something, it shows up here with its status.</T>
            </Card>
          ) : (<>
            {needs.length ? <>{label(`Needs you · ${needs.length}`, colors.warning)}{needs.map(row)}</> : null}
            {active.length ? <>{label(`In progress · ${active.length}`, colors.muted)}{active.map(row)}</> : null}
            {done.length ? <>{label("Recently finished", colors.muted)}{done.map(row)}</> : null}
          </>)}
          <Button small variant="ghost" title="All requests" onPress={() => router.push("/te-requests")} testID="membership-all-requests" style={{ alignSelf: "flex-start" }} />
        </View>
      ) : (
        <View style={{ gap: space.md }} testID="tez-autopilot-panel">
          {!ap ? <Loading /> : !ap.available ? <Card><T color={colors.muted}>Autopilot isn't available right now.</T></Card> : (
            <Card style={{ gap: space.md }}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
                <View style={{ flex: 1 }}>
                  <T v="h3">Book my visits for me</T>
                  <T v="small" color={colors.muted}>Tez books your plan's included visits on the days and times you choose, and tells you each time.</T>
                </View>
                <Switch testID="autopilot-switch" value={!!m.enabled} onValueChange={(v) => save({ enabled: v }, "enable")} trackColor={{ true: colors.brandPrimary }} disabled={busy === "enable"} />
              </View>
              {ap.switched_off_by_admin ? <T v="small" color={colors.warning}>Autopilot is paused by TezHelp for now.</T> : null}
              {m.enabled ? (<>
                <T v="label" color={colors.muted}>PREFERRED DAYS (NONE = ANY DAY)</T>
                <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                  {DAYS.map((d, i) => <Chip key={d} label={d} selected={(m.preferred_days || []).includes(i)} onPress={() => toggleDay(i)} testID={`autopilot-day-${i}`} />)}
                </View>
                <T v="label" color={colors.muted}>TIME OF DAY</T>
                <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                  {WINDOWS.map(([k, l]) => <Chip key={k} label={l} selected={m.preferred_window === k} onPress={() => save({ preferred_window: k }, "win")} />)}
                </View>
                <T v="label" color={colors.muted}>MOST VISITS TEZ MAY BOOK IN A WEEK</T>
                <View style={{ flexDirection: "row", gap: space.sm }}>
                  {[1, 2, 3, 4].map((n) => <Chip key={n} label={String(n)} selected={m.max_per_week === n} onPress={() => save({ max_per_week: n }, "max")} />)}
                </View>
                <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
                  <T style={{ flex: 1 }} weight="semibold">Pause for now</T>
                  <Switch testID="autopilot-pause" value={!!m.paused} onValueChange={(v) => save({ paused: v }, "pause")} trackColor={{ true: colors.warning }} />
                </View>
              </>) : null}
              <View style={{ padding: space.md, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary, gap: 2 }}>
                <T v="small" weight="bold">What Tez will never do on its own</T>
                <T v="small" color={colors.muted}>Spend your money, book anything your plan doesn't already cover, or change your plan. Those always wait for your tap.</T>
              </View>
              {(ap.activity || []).length ? (
                <View style={{ gap: space.xs }} testID="autopilot-activity">
                  <T v="label" color={colors.muted}>WHAT TEZ DID FOR YOU</T>
                  {ap.activity.slice(0, 3).map((a: any, i: number) => (
                    <View key={i}><T v="small">{a.summary}</T><T v="caption" color={colors.muted}>{fmtDateTime(a.at)}</T></View>
                  ))}
                </View>
              ) : null}
              <Button small variant="outline" title="Everything Tez remembers" onPress={() => router.push("/tez-autopilot" as any)} testID="autopilot-open-full" style={{ alignSelf: "flex-start" }} />
            </Card>
          )}
        </View>
      )}
    </View>
  );
}
