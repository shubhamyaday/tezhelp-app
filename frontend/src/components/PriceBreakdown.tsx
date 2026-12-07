import React from "react";
import { View } from "react-native";

import { money } from "@/src/api";
import PriceBreakup from "@/src/components/PriceBreakup";
import { space, useTheme } from "@/src/theme";
import { Row, T } from "@/src/ui";

export function PriceBreakdown({ q }: { q: any }) {
  const { colors } = useTheme();
  if (q.breakup) return <PriceBreakup b={q.breakup} />;                      // the itemised version; older bookings fall back to the plain one below
  return (
    <View style={{ gap: 2 }}>
      {q.lines.map((l: any, i: number) => (
        <Row key={i} label={`${l.name}${l.qty > 1 ? ` × ${l.qty}` : ""}`} value={l.covered ? "Covered" : money(l.amount_incl_gst ?? l.amount + (l.gst || 0))} color={l.covered ? colors.success : undefined} />
      ))}
      <View style={{ height: 1, backgroundColor: colors.divider, marginVertical: space.sm }} />
      <Row label={q.total > 0 ? "Total payable" : "Nothing to pay"} value={money(q.total)} bold testID="summary-total" />
      {q.gst > 0 ? <T v="caption" color={colors.muted} testID="summary-gst">Includes GST of {money(q.gst)}.</T> : null}
    </View>
  );
}

