import React from "react";
import { View } from "react-native";

import { Button, T } from "@/src/ui";

export const ym = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
export const shiftMonth = (m: string, n: number) => { const [y, mo] = m.split("-").map(Number); return ym(new Date(y, mo - 1 + n, 1)); };
export const monthLabel = (m: string) => { const [y, mo] = m.split("-").map(Number); return new Date(y, mo - 1, 1).toLocaleDateString("en-IN", { month: "long", year: "numeric" }); };

export function MonthNav({ month, onChange }: { month: string; onChange: (m: string) => void }) {
  const now = ym(new Date());
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
      <Button small variant="light" icon="chevron-left" title="" onPress={() => onChange(shiftMonth(month, -1))} testID="month-prev" />
      <T v="h3" style={{ minWidth: 150, textAlign: "center" }}>{monthLabel(month)}</T>
      <Button small variant="light" icon="chevron-right" title="" onPress={() => onChange(shiftMonth(month, 1))} disabled={month >= now} testID="month-next" />
    </View>
  );
}
