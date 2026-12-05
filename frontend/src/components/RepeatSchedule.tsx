import React, { useCallback, useEffect, useState } from "react";
import { Pressable, View } from "react-native";

import { api } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Icon, T, toast } from "@/src/ui";

const LETTERS = ["M", "T", "W", "T", "F", "S", "S"];
const FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const t12 = (t: string) => { const [h, m] = t.split(":").map(Number); return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h >= 12 ? "PM" : "AM"}`; };
const part = (t: string) => { const h = Number(t.split(":")[0]); return h < 12 ? "Morning" : h < 17 ? "Afternoon" : "Evening"; };

type Demo = { sched: any | null; times: string[]; open?: boolean };

/** Make a service automatic: pick a weekday and a time once, and we book each covered visit for the member, spaced by their plan. */
export function RepeatSchedule({ serviceId, planned, onChange, demo }: { serviceId: string; frequency?: string; planned: number; onChange: () => void; demo?: Demo }) {
  const { colors } = useTheme();
  const [sched, setSched] = useState<any>(demo?.sched ?? null);
  const [times, setTimes] = useState<string[]>(demo?.times ?? []);
  const [open, setOpen] = useState(!!demo?.open);
  const [day, setDay] = useState(demo?.sched?.weekday ?? 5);
  const [slot, setSlot] = useState(demo?.sched?.slot ?? "");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (demo) return;
    const [list, av] = await Promise.all([api("/membership/schedules").catch(() => []), api(`/catalog/availability/${serviceId}`).catch(() => [])]);
    const mine = (list as any[]).find((s) => s.service_id === serviceId) || null;
    setSched(mine);
    if (mine) { setDay(mine.weekday); setSlot(mine.slot); }
    setTimes(Array.from(new Set((av as any[]).flatMap((d) => d.slots.map((x: any) => x.time)))).sort() as string[]);
  }, [serviceId, demo]);
  useEffect(() => { load(); }, [load]);

  if (planned < 1) return null;   // no regular frequency to repeat
  const every = planned >= 4 ? "one visit a week" : planned >= 2 ? "one visit every two weeks" : "one visit a month";

  const save = async () => {
    if (!slot) return toast("Pick a time", "error");
    setBusy(true);
    try {
      const r = await api("/membership/schedules", { method: "POST", body: { service_id: serviceId, weekday: day, slot } });
      toast(r.booked ? `${r.text}. ${r.booked} visit${r.booked === 1 ? "" : "s"} booked` : `${r.text} saved`);
      setOpen(false); await load(); onChange();
    } catch (e: any) { toast(e.message || "Could not save", "error"); } finally { setBusy(false); }
  };
  const stop = async () => {
    setBusy(true);
    try { await api(`/membership/schedules/${serviceId}`, { method: "DELETE" }); toast("Automatic booking stopped"); await load(); onChange(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  const tile = (icon: string, tint: string, bg: string) => (
    <View style={{ width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center", backgroundColor: bg }}><Icon name={icon as any} size={20} color={tint} /></View>
  );

  if (sched && !open) {
    return (
      <View testID={`repeat-${serviceId}`} style={{ borderRadius: radius.lg, borderWidth: 1, borderColor: colors.success, backgroundColor: colors.brandTertiary, padding: space.md, gap: space.sm }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          {tile("repeat", "#FFFFFF", colors.success)}
          <View style={{ flex: 1 }}>
            <T v="caption" weight="bold" color={colors.success} style={{ letterSpacing: 0.8 }}>AUTOMATIC</T>
            <T v="h3">Every {FULL[sched.weekday]}, {t12(sched.slot)}</T>
          </View>
        </View>
        <T v="small" color={colors.muted}>We book each visit for you a little ahead of time. Your plan allows {every}, so they&apos;re always spaced out.</T>
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <Button small variant="outline" icon="pencil" title="Change" onPress={() => setOpen(true)} />
          <Button small variant="ghost" title="Stop" loading={busy} onPress={stop} testID={`repeat-stop-${serviceId}`} />
        </View>
      </View>
    );
  }

  if (!open) {
    return (
      <Pressable onPress={() => setOpen(true)} testID={`repeat-open-${serviceId}`} accessibilityRole="button"
        style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: space.md, padding: space.md, borderRadius: radius.lg, borderWidth: 1.5, borderStyle: "dashed", borderColor: colors.brandPrimary, backgroundColor: pressed ? colors.brandTertiary : "transparent" })}>
        {tile("repeat", colors.brandPrimary, colors.brandTertiary)}
        <View style={{ flex: 1 }}>
          <T weight="semibold">Make it automatic</T>
          <T v="small" color={colors.muted}>Pick a day and time once. We book every visit for you.</T>
        </View>
        <Icon name="chevron-right" size={20} color={colors.brandPrimary} />
      </Pressable>
    );
  }

  const groups = ["Morning", "Afternoon", "Evening"].map((g) => [g, times.filter((t) => part(t) === g)] as const).filter(([, l]) => l.length);
  return (
    <View testID={`repeat-form-${serviceId}`} style={{ borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface, padding: space.md, gap: space.md }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
        {tile("repeat", colors.brandPrimary, colors.brandTertiary)}
        <View style={{ flex: 1 }}>
          <T v="h3">Pick your day and time</T>
          <T v="caption" color={colors.muted}>Your plan allows {every}, so we book them one at a time.</T>
        </View>
      </View>

      <View style={{ gap: space.xs }}>
        <T v="label" color={colors.muted}>DAY</T>
        <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
          {LETTERS.map((l, i) => {
            const on = day === i;
            return (
              <Pressable key={i} onPress={() => setDay(i)} testID={`repeat-day-${i}`} accessibilityRole="button" accessibilityLabel={FULL[i]} accessibilityState={{ selected: on }}
                style={{ width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center", backgroundColor: on ? colors.brandPrimary : colors.surfaceTertiary }}>
                <T weight="bold" color={on ? colors.onBrand : colors.onSurface}>{l}</T>
              </Pressable>
            );
          })}
        </View>
      </View>

      <View style={{ gap: space.sm }}>
        <T v="label" color={colors.muted}>TIME</T>
        {groups.map(([g, list]) => (
          <View key={g} style={{ gap: 6 }}>
            <T v="caption" color={colors.muted}>{g}</T>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
              {list.map((t) => {
                const on = slot === t;
                return (
                  <Pressable key={t} onPress={() => setSlot(t)} testID={`repeat-time-${t}`} accessibilityRole="button" accessibilityState={{ selected: on }}
                    style={{ paddingHorizontal: 14, paddingVertical: 9, borderRadius: radius.pill, borderWidth: 1.5, borderColor: on ? colors.brandPrimary : colors.border, backgroundColor: on ? colors.brandTertiary : "transparent" }}>
                    <T weight={on ? "bold" : "medium"} color={on ? colors.brandPrimary : colors.onSurface}>{t12(t)}</T>
                  </Pressable>
                );
              })}
            </View>
          </View>
        ))}
      </View>

      <View style={{ padding: space.sm, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary, flexDirection: "row", gap: space.sm, alignItems: "center" }}>
        <Icon name="calendar-check" size={16} color={colors.brandPrimary} />
        <T v="small" style={{ flex: 1 }}>{slot ? <>Every <T v="small" weight="bold">{FULL[day]}</T> at <T v="small" weight="bold">{t12(slot)}</T></> : "Choose a time to continue"}</T>
      </View>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <Button style={{ flex: 1 }} variant="ghost" title="Cancel" onPress={() => setOpen(false)} />
        <Button style={{ flex: 2 }} title="Save schedule" disabled={!slot} loading={busy} onPress={save} testID="repeat-save" />
      </View>
    </View>
  );
}
