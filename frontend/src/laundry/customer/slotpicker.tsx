import React from "react";
import { Pressable, ScrollView, View } from "react-native";

import { useT } from "@/src/i18n";
import { OptionGrid } from "@/src/laundry/kit";
import { radius, space, useTheme } from "@/src/theme";
import { T } from "@/src/ui";

/** Pick a pickup day from a scrolling strip, then a time slot for that day. Slots the admin switched off are shown greyed out and cannot be picked. */
export function SlotPicker({ slots, value, onChange, note = true }: { slots: any[]; value: any; onChange: (s: any) => void; note?: boolean }) {
  const { colors } = useTheme();
  const { t } = useT();
  const render = () => {
          const byDate: Record<string, any[]> = {};
          for (const x of slots) (byDate[x.date] = byDate[x.date] || []).push(x);
          const dates = Object.keys(byDate).sort();
          if (!dates.length) return null;
          const day = value && byDate[value.date] ? value.date : dates[0];
          const word = (d: string, i: number) => { const g = Math.round((new Date(d + "T12:00:00").getTime() - new Date(dates[0] + "T12:00:00").getTime()) / 86400000); return g === 0 && byDate[d][0].label.startsWith("Today") ? t("Today") : byDate[d][0].label.startsWith("Tomorrow") ? t("Tomorrow") : new Date(d + "T12:00:00").toLocaleDateString("en-IN", { weekday: "short" }); };
          const list = byDate[day];
          return (
            <View style={{ gap: space.sm }}>
              <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm, paddingVertical: 2 }} testID="date-strip">
                {dates.map((d, i) => {
                  const on = d === day, dt = new Date(d + "T12:00:00");
                  return (
                    <Pressable key={d} testID={`date-${d}`} accessibilityRole="button" onPress={() => onChange(byDate[d].find((x) => value && x.start === value.start && x.available !== false) || byDate[d].find((x) => x.available !== false) || null)}
                      style={{ minWidth: 72, alignItems: "center", paddingVertical: 10, paddingHorizontal: 12, borderRadius: radius.lg, borderWidth: 1.5, borderColor: on ? colors.brandPrimary : colors.border, backgroundColor: on ? colors.brandPrimary : colors.surface }}>
                      <T v="caption" weight="bold" color={on ? "#fff" : colors.muted}>{word(d, i)}</T>
                      <T weight="extrabold" color={on ? "#fff" : undefined} style={{ fontSize: 20, lineHeight: 24 }}>{dt.getDate()}</T>
                      <T v="caption" color={on ? "#fff" : colors.muted}>{dt.toLocaleDateString("en-IN", { month: "short" })}</T>
                    </Pressable>
                  );
                })}
              </ScrollView>
              <View style={{ flexDirection: "row", alignItems: "baseline", gap: space.sm }}>
                <T weight="extrabold">{word(day, 0)}</T>
                <T v="caption" color={colors.muted}>{new Date(day + "T12:00:00").toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })}</T>
              </View>
              <OptionGrid cols={2} value={value ? value.date + value.start : null} onSelect={(k) => onChange(list.find((x) => x.date + x.start === k))}
                items={list.map((x) => { const h = parseInt(x.start, 10); return { key: x.date + x.start, disabled: x.available === false, label: `${x.start} – ${x.end}`, sub: x.available === false ? t("Not available") : h < 12 ? t("Morning") : h < 16 ? t("Afternoon") : t("Evening"), testID: `slot-${x.date}-${x.start}` }; })} />
              {dates.length > 2 ? <T v="caption" color={colors.muted}>{t("You can book up to 15 days ahead. A Pro is lined up closer to your pickup day.")}</T> : null}
            </View>
          );
        };
  return render();
}
