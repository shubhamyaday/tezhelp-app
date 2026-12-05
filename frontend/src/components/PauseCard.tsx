import React, { useCallback, useEffect, useState } from "react";
import { Pressable, View } from "react-native";

import { api, fmtDate } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Chip, Icon, T, toast } from "@/src/ui";

const CHOICES = [7, 15, 30];

/** Pause for up to 30 days; the paused days are added to the end date. Shows a Resume card while paused. */
export function PauseCard({ m, onChange }: { m: any; onChange: () => void }) {
  const { colors } = useTheme();
  const [info, setInfo] = useState<any>(null);
  const [days, setDays] = useState(7);
  const [confirm, setConfirm] = useState(false);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => { api("/memberships/pause").then(setInfo).catch(() => {}); }, []);
  useEffect(load, [load, m?.status]);

  const run = async (path: string, body?: any, ok?: string) => {
    setBusy(true);
    try { await api(path, { method: "POST", body }); toast(ok || "Done"); setConfirm(false); onChange(); load(); }
    catch (e: any) { toast(e.message || "Could not do that"); } finally { setBusy(false); }
  };

  if (m?.status === "paused" && m.pause) {
    return (
      <Card tone="sage" style={{ gap: space.sm }} testID="membership-paused-card">
        <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
          <Icon name="circle-pause" size={22} color={colors.brandPrimary} />
          <T v="h3" style={{ flex: 1 }}>Your membership is paused</T>
        </View>
        <T v="small" color={colors.muted}>Paused until {fmtDate(m.pause.until, { day: "numeric", month: "short" })}. It resumes by itself, and the days you paused are added to your validity (now ends {fmtDate(m.end_date, { day: "numeric", month: "short" })}).</T>
        <Button testID="membership-resume-button" title="Resume now" loading={busy} onPress={() => run("/memberships/resume", undefined, "Membership is active again")} />
      </Card>
    );
  }
  const a = info?.allowance;
  if (m?.status !== "active" || !a || !a.can_pause) return null;
  const options = CHOICES.filter((d) => d <= a.days_left).concat(a.days_left < 30 && !CHOICES.includes(a.days_left) ? [a.days_left] : []);
  const pick = options.includes(days) ? days : options[options.length - 1];
  return (
    <Card style={{ gap: space.sm }} testID="membership-pause-card">
      <Pressable onPress={() => { setOpen(!open); setConfirm(false); }} accessibilityRole="button" testID="pause-toggle" style={{ flexDirection: "row", gap: space.md, alignItems: "center" }}>
        <Icon name="circle-pause" size={20} color={colors.brandPrimary} />
        <View style={{ flex: 1 }}>
          <T weight="semibold">Going away? Pause membership</T>
          <T v="caption" color={colors.muted}>Up to 30 days, and your validity is extended.</T>
        </View>
        <Icon name={open ? "chevron-up" : "chevron-down"} size={20} color={colors.muted} />
      </Pressable>
      {open ? <>
      <T v="small" color={colors.muted}>You aren't charged while paused. {a.days_left} pause day{a.days_left === 1 ? "" : "s"} left this year.</T>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        {options.map((d) => <Chip key={d} label={`${d} days`} selected={pick === d} onPress={() => { setDays(d); setConfirm(false); }} testID={`pause-${d}`} />)}
      </View>
      {confirm ? (
        <View style={{ gap: space.sm }}>
          <T v="small">Pause for {pick} days from today? Visits can't be booked while paused{m?.autopay?.status === "active" ? ", and autopay is paused too" : ""}.</T>
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Button style={{ flex: 1 }} variant="ghost" title="Not now" onPress={() => setConfirm(false)} />
            <Button style={{ flex: 1 }} title="Yes, pause" loading={busy} testID="pause-confirm" onPress={() => run("/memberships/pause", { days: pick }, "Membership paused")} />
          </View>
        </View>
      ) : <Button variant="secondary" title="Pause membership" onPress={() => setConfirm(true)} testID="pause-start" />}
      </> : null}
    </Card>
  );
}
