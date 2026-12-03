import React, { useEffect, useState } from "react";
import { View } from "react-native";

import { api } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Button, Chip, T } from "@/src/ui";

const TIMES = ["09:00", "11:00", "14:00", "16:00", "18:00"];
const pad = (n: number) => String(n).padStart(2, "0");
const days = () => Array.from({ length: 8 }, (_, i) => {
  const d = new Date(Date.now() + i * 86400000);
  return { date: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`, label: i === 0 ? "Today" : i === 1 ? "Tomorrow" : d.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" }) };
});

/** Pick a day and a start time. The visit is a 2-hour arrival window from that time. */
export default function SchedulePicker({ onPick, busy, label = "Propose this time", testID = "schedule", slotsPath }: { onPick: (date: string, time: string) => void; busy?: boolean; label?: string; testID?: string; slotsPath?: string }) {
  const { colors } = useTheme();
  const [date, setDate] = useState("");
  const [time, setTime] = useState("");
  // With slotsPath the choices are the provider's own open slots (their calendar, minus jobs and blocked time); otherwise any day and the usual times.
  const [open, setOpen] = useState<{ date: string; times: string[] }[] | null>(null);
  const [restricted, setRestricted] = useState(false);
  useEffect(() => {
    if (!slotsPath) return;
    api(slotsPath).then((r) => { setRestricted(!!r.restricted); setOpen(r.days || []); }).catch(() => setOpen(null));
  }, [slotsPath]);
  if (slotsPath && restricted) {
    const chosen = (open || []).find((d) => d.date === date);
    return (
      <View style={{ gap: space.sm }} testID={testID}>
        {!open?.length ? <T color={colors.warning}>Your provider has no open times in the next two weeks. Message them to ask.</T> : (<>
          <T v="label" color={colors.muted}>DAYS YOUR PROVIDER IS FREE</T>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
            {open.map((d) => <Chip key={d.date} label={new Date(d.date + "T12:00:00").toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" })} selected={date === d.date} onPress={() => { setDate(d.date); setTime(""); }} testID={`${testID}-day-${d.date}`} />)}
          </View>
          {chosen ? (<>
            <T v="label" color={colors.muted}>ARRIVAL FROM</T>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
              {chosen.times.map((t) => <Chip key={t} label={t} selected={time === t} onPress={() => setTime(t)} testID={`${testID}-time-${t}`} />)}
            </View>
          </>) : null}
          <Button small title={label} disabled={!date || !time} loading={busy} onPress={() => onPick(date, time)} testID={`${testID}-send`} />
        </>)}
      </View>
    );
  }
  return (
    <View style={{ gap: space.sm }} testID={testID}>
      <T v="label" color={colors.muted}>DAY</T>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
        {days().map((d) => <Chip key={d.date} label={d.label} selected={date === d.date} onPress={() => setDate(d.date)} testID={`${testID}-day-${d.date}`} />)}
      </View>
      <T v="label" color={colors.muted}>ARRIVAL FROM (2-HOUR WINDOW)</T>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
        {TIMES.map((t) => <Chip key={t} label={t} selected={time === t} onPress={() => setTime(t)} testID={`${testID}-time-${t}`} />)}
      </View>
      <Button small title={label} disabled={!date || !time} loading={busy} onPress={() => onPick(date, time)} testID={`${testID}-send`} />
    </View>
  );
}
