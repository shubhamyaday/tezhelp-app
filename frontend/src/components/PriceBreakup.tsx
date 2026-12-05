import React from "react";
import { View } from "react-native";

import { money } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Icon, Row, T } from "@/src/ui";

/**
 * The full price breakup shown before anyone pays: every item at its normal price, each discount by name, GST by rate, and the total.
 * It draws what the server calculated (`breakup`), so it always matches the amount charged.
 */
export default function PriceBreakup({ b, title = "Price details", totalLabel = "Total payable", zeroLabel = "Nothing to pay", children }:
  { b: any; title?: string | null; totalLabel?: string; zeroLabel?: string; children?: React.ReactNode }) {
  const { colors } = useTheme();
  const hasDiscount = (b.discounts || []).length > 0;
  const line = <View style={{ height: 1, backgroundColor: colors.divider, marginVertical: space.sm }} />;
  return (
    <View style={{ gap: 2 }} testID="price-breakup">
      {title ? <T v="h3" style={{ marginBottom: space.xs }}>{title}</T> : null}
      {b.items.map((i: any, n: number) => (
        <View key={n}>
          <Row label={i.name} value={money(i.amount_incl ?? i.amount)} />
          {i.detail ? <T v="caption" color={colors.muted} style={{ marginTop: -2, marginBottom: 2 }}>{i.detail}</T> : null}
        </View>
      ))}
      {hasDiscount ? (
        <>
          {line}
          <Row label="Price before discounts" value={money(b.list_total_incl ?? b.list_total)} testID="breakup-list-total" />
          {b.discounts.map((d: any, n: number) => (
            <View key={n} testID={`breakup-discount-${n}`}>
              <Row label={d.label} value={`− ${money(d.amount_incl ?? d.amount)}`} color={colors.success} />
              {d.note ? <T v="caption" color={colors.muted} style={{ marginTop: -2, marginBottom: 2 }}>{d.note}</T> : null}
            </View>
          ))}
        </>
      ) : null}
      {line}
      <Row label={b.total > 0 ? totalLabel : zeroLabel} value={money(b.total)} bold testID="summary-total" />
      {(b.gst || []).length && b.total > 0 ? <T v="caption" color={colors.muted} testID="summary-gst">All prices include GST ({money(b.gst_total)}{b.gst.length === 1 ? ` @ ${b.gst[0].rate}%` : ""}).</T> : null}
      {b.discount_total > 0 ? (
        <View testID="breakup-savings" style={{ flexDirection: "row", alignItems: "center", gap: space.sm, backgroundColor: colors.brandTertiary, borderRadius: radius.md, padding: space.sm, marginTop: space.xs }}>
          <Icon name="badge-percent" size={16} color={colors.success} />
          <T v="small" weight="semibold" color={colors.success} style={{ flex: 1 }}>You save {money(b.discount_total_incl ?? b.discount_total)}</T>
        </View>
      ) : null}
      {(b.notes || []).map((t: string, n: number) => <T key={n} v="caption" color={colors.muted} style={{ marginTop: space.xs }}>{t}</T>)}
      {children}
    </View>
  );
}
