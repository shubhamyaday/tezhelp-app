import React, { useEffect, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";

import { api, fmtDate, fmtSlot } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Empty, ErrorView, Loading, T } from "@/src/ui";

type Day = { date: string; slots: { time: string; remaining: number }[] };

// Real availability from the backend; nothing is shown that the server did not return.
export default function SlotPicker({ serviceId, date, slot, maxDate, onChange }: { serviceId: string; date?: string; slot?: string; maxDate?: string; onChange: (d: string, s: string) => void }) {
  const { colors } = useTheme();
  const [days, setDays] = useState<Day[] | null>(null);
  const [error, setError] = useState("");
  const [active, setActive] = useState<string | undefined>(date);

  const load = async () => {
    setError("");
    try {
      const d = await api<Day[]>(`/catalog/availability/${serviceId}`, { auth: false });
      setDays(d);
      if (!active && d.length) setActive(d[0].date);
    } catch (e: any) {
      setError(e.message);
    }
  };
  useEffect(() => { load(); }, [serviceId]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <ErrorView message={error} onRetry={load} />;
  if (!days) return <Loading label="Checking available slots…" />;
  if (!days.length) return <Empty icon="calendar-check" title="No slots available" text="All slots are booked for the coming days. Please check back soon or contact support." />;
  const day = days.find((d) => d.date === active) || days[0];

  return (
    <View style={{ gap: space.lg }}>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        {days.map((d) => {
          const sel = d.date === day.date;
          const beyond = !!maxDate && d.date > maxDate;
          return (
            <Pressable key={d.date} testID={`date-option-${d.date}`} onPress={() => setActive(d.date)} style={{ width: 64, flexShrink: 0, paddingVertical: space.md, borderRadius: radius.md, alignItems: "center", borderWidth: 1.5, borderColor: sel ? colors.brandPrimary : colors.border, backgroundColor: sel ? colors.brandPrimary : colors.surfaceSecondary, opacity: beyond ? 0.55 : 1 }}>
              <T v="caption" color={sel ? colors.onBrandPrimary : colors.muted}>{fmtDate(d.date, { weekday: "short" })}</T>
              <T v="h2" color={sel ? colors.onBrandPrimary : colors.onSurface}>{fmtDate(d.date, { day: "numeric" })}</T>
              <T v="caption" color={sel ? colors.onBrandPrimary : colors.muted}>{fmtDate(d.date, { month: "short" })}</T>
            </Pressable>
          );
        })}
      </ScrollView>
      {maxDate && day.date > maxDate ? (
        <T v="small" color={colors.warning}>This date is after your membership ends ({fmtDate(maxDate)}), so the visit will be charged.</T>
      ) : null}
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
        {day.slots.map((s) => {
          const sel = date === day.date && slot === s.time;
          return (
            <Pressable key={s.time} testID={`slot-option-${s.time}`} onPress={() => onChange(day.date, s.time)} style={{ width: "31%", paddingVertical: space.md, borderRadius: radius.md, alignItems: "center", borderWidth: 1.5, borderColor: sel ? colors.brandPrimary : colors.border, backgroundColor: sel ? colors.brandTertiary : colors.surfaceSecondary }}>
              <T v="small" weight="bold" color={sel ? colors.brandPrimary : colors.onSurface}>{fmtSlot(s.time)}</T>
              <T v="caption" color={colors.muted}>{s.remaining <= 1 ? "Last slot" : "Available"}</T>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}
