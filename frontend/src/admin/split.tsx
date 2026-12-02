import React from "react";
import { Pressable, View, useWindowDimensions } from "react-native";

import { radius, space, useTheme } from "@/src/theme";
import { Icon, T } from "@/src/ui";

export type Col<R> = { key: string; label: string; flex?: number; render: (r: R) => React.ReactNode; align?: "right" };

/** Desktop table: a header row and one pressable row per record. The selected row is tinted. */
export function Table<R extends { id: string }>({ cols, rows, selectedId, onSelect, edge }: { cols: Col<R>[]; rows: R[]; selectedId?: string | null; onSelect: (r: R) => void; edge?: (r: R) => boolean }) {
  const { colors } = useTheme();
  return (
    <View style={{ borderWidth: 1, borderColor: colors.border, borderRadius: radius.lg, backgroundColor: colors.surfaceSecondary, overflow: "hidden" }}>
      <View style={{ flexDirection: "row", paddingVertical: 10, paddingHorizontal: space.lg, backgroundColor: colors.surfaceTertiary, gap: space.md }}>
        {cols.map((c) => <T key={c.key} v="caption" color={colors.muted} style={{ flex: c.flex ?? 1, textAlign: c.align }}>{c.label.toUpperCase()}</T>)}
      </View>
      {rows.map((r, i) => {
        const on = selectedId === r.id;
        return (
          <Pressable key={r.id} testID={`row-${r.id}`} onPress={() => onSelect(r)} style={({ hovered }: any) => ({ flexDirection: "row", alignItems: "center", gap: space.md, paddingVertical: 12, paddingHorizontal: space.lg, borderTopWidth: i ? 1 : 0, borderTopColor: colors.divider, borderLeftWidth: 4, borderLeftColor: edge?.(r) ? colors.brandPrimary : "transparent", backgroundColor: on ? colors.brandTertiary : hovered ? colors.surface : "transparent" })}>
            {cols.map((c) => <View key={c.key} style={{ flex: c.flex ?? 1, alignItems: c.align === "right" ? "flex-end" : "flex-start" }}>{c.render(r)}</View>)}
          </Pressable>
        );
      })}
    </View>
  );
}

/** List on the left, a sticky detail panel on the right once something is selected. */
export function Split({ list, detail, onClose, title }: { list: React.ReactNode; detail: React.ReactNode; onClose: () => void; title?: string }) {
  const { colors } = useTheme();
  const { height } = useWindowDimensions();
  return (
    <View style={{ flexDirection: "row", gap: space.lg, alignItems: "flex-start" }}>
      <View style={{ flex: 1, minWidth: 0 }}>{list}</View>
      {detail ? (
        <View style={{ width: 460, height: height - 100, ...({ position: "sticky", top: 0 } as any), borderWidth: 1, borderColor: colors.border, borderRadius: radius.lg, backgroundColor: colors.surface, overflow: "hidden" }}>
          <View style={{ flexDirection: "row", alignItems: "center", padding: space.md, borderBottomWidth: 1, borderBottomColor: colors.divider }}>
            <T v="h3" style={{ flex: 1 }} numberOfLines={1}>{title}</T>
            <Pressable testID="split-close" accessibilityLabel="Close details" onPress={onClose} style={{ padding: 6 }}><Icon name="x" size={18} color={colors.muted} /></Pressable>
          </View>
          <View style={{ flex: 1 }}>{detail}</View>
        </View>
      ) : null}
    </View>
  );
}
