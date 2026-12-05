import React, { useCallback, useEffect, useState } from "react";
import { View } from "react-native";

import { api } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Chip, Icon, T, toast } from "@/src/ui";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const FULL = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const t12 = (t: string) => { const [h, m] = t.split(":").map(Number); return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h >= 12 ? "PM" : "AM"}`; };

/** "Every Saturday at 2:00 PM": the member picks a day and time once, and we book their covered visits, spaced by their plan frequency. */
export function RepeatSchedule({ serviceId, frequency, planned, onChange }: { serviceId: string; frequency: string; planned: number; onChange: () => void }) {
  const { colors } = useTheme();
  const [sched, setSched] = useState<any>(null);
  const [times, setTimes] = useState<string[]>([]);
  const [open, setOpen] = useState(false);
  const [day, setDay] = useState(5);
  const [slot, setSlot] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const [list, av] = await Promise.all([api("/membership/schedules").catch(() => []), api(`/catalog/availability/${serviceId}`).catch(() => [])]);
    const mine = (list as any[]).find((s) => s.service_id === serviceId) || null;
    setSched(mine);
    if (mine) { setDay(mine.weekday); setSlot(mine.slot); }
    setTimes(Array.from(new Set((av as any[]).flatMap((d) => d.slots.map((x: any) => x.time)))).sort() as string[]);
  }, [serviceId]);
  useEffect(() => { load(); }, [load]);

  if (planned < 1) return null;   // no regular frequency to repeat
  const gap = planned >= 4 ? "one visit a week" : planned >= 2 ? "one visit every two weeks" : "one visit a month";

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
    try { await api(`/membership/schedules/${serviceId}`, { method: "DELETE" }); toast("Repeat schedule stopped"); await load(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  if (sched && !open) {
    return (
      <View style={{ gap: space.sm, padding: space.md, borderRadius: 12, backgroundColor: colors.surfaceTertiary }} testID={`repeat-${serviceId}`}>
        <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
          <Icon name="repeat" size={18} color={colors.brandPrimary} />
          <T weight="semibold" style={{ flex: 1 }}>Every {FULL[sched.weekday]} at {t12(sched.slot)}</T>
        </View>
        <T v="caption" color={colors.muted}>We book these for you a little ahead of time. {frequency}: {gap}, so visits are always spaced out.</T>
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <Button small variant="outline" title="Change" onPress={() => setOpen(true)} />
          <Button small variant="ghost" title="Stop repeating" loading={busy} onPress={stop} testID={`repeat-stop-${serviceId}`} />
        </View>
      </View>
    );
  }
  if (!open) return <Button variant="secondary" icon="repeat" title="Repeat on a fixed day and time" onPress={() => setOpen(true)} testID={`repeat-open-${serviceId}`} />;
  return (
    <Card style={{ gap: space.md }} testID={`repeat-form-${serviceId}`}>
      <T weight="semibold">Choose your day and time</T>
      <T v="caption" color={colors.muted}>Your plan allows {gap}, so we book one at a time on your day, not all at once.</T>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
        {DAYS.map((d, i) => <Chip key={d} label={d} selected={day === i} onPress={() => setDay(i)} testID={`repeat-day-${i}`} />)}
      </View>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
        {times.map((t) => <Chip key={t} label={t12(t)} selected={slot === t} onPress={() => setSlot(t)} testID={`repeat-time-${t}`} />)}
      </View>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <Button style={{ flex: 1 }} variant="ghost" title="Cancel" onPress={() => setOpen(false)} />
        <Button style={{ flex: 1 }} title="Save schedule" loading={busy} onPress={save} testID="repeat-save" />
      </View>
    </Card>
  );
}
