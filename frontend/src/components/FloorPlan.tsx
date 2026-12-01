import React, { useState } from "react";
import { Pressable, View } from "react-native";

import { Asset, GRID, Room } from "@/src/home/types";
import { radius, useTheme } from "@/src/theme";
import { T } from "@/src/ui";

const TINT: Record<string, string> = { bathroom: "#CFE6F0", kitchen: "#F6E3C4", bedroom: "#E4DDF0", living_room: "#DCEBD6", dining: "#EFE2D0", balcony: "#D8EEE4", study: "#E7E3D3", utility: "#E2E2E2", other: "#ECE7DE" };

/** Interactive floor plan on a 12x12 grid. Tap a room to select it. Highlights keep the home legible at a glance:
 *  bathrooms and the kitchen are outlined, and a dot marks rooms that have assets needing care. */
export function FloorPlan({ rooms, assets = [], floor, selectedId, onSelect, size, highlight }: {
  rooms: Room[]; assets?: Asset[]; floor: number; selectedId?: string | null; onSelect?: (r: Room) => void; size: number; highlight?: "bathroom" | "kitchen" | "assets" | null;
}) {
  const { colors } = useTheme();
  const cell = size / GRID;
  const [tick] = useState(0);
  void tick;
  const here = rooms.filter((r) => (r.floor || 0) === floor && r.pos);
  const due = new Set(assets.filter((a) => a.room_id && (a.maintenance_state === "overdue" || a.maintenance_state === "soon")).map((a) => a.room_id));
  const hasAssets = new Set(assets.filter((a) => a.room_id).map((a) => a.room_id));
  return (
    <View testID="floor-plan" style={{ width: size, height: size, borderRadius: radius.md, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border, overflow: "hidden" }}>
      {Array.from({ length: GRID - 1 }).map((_, i) => (
        <React.Fragment key={i}>
          <View style={{ position: "absolute", left: (i + 1) * cell, top: 0, bottom: 0, width: 1, backgroundColor: colors.divider, opacity: 0.5 }} />
          <View style={{ position: "absolute", top: (i + 1) * cell, left: 0, right: 0, height: 1, backgroundColor: colors.divider, opacity: 0.5 }} />
        </React.Fragment>
      ))}
      {here.map((r) => {
        const p = r.pos!;
        const sel = r.id === selectedId;
        const dim = (highlight === "bathroom" && r.type !== "bathroom") || (highlight === "kitchen" && r.type !== "kitchen") || (highlight === "assets" && !hasAssets.has(r.id));
        return (
          <Pressable key={r.id} testID={`floor-room-${r.id}`} accessibilityLabel={`${r.name}, ${r.type.replace("_", " ")}`} onPress={() => onSelect?.(r)}
            style={{ position: "absolute", left: p.x * cell + 1, top: p.y * cell + 1, width: p.w * cell - 2, height: p.h * cell - 2, borderRadius: 8,
              backgroundColor: TINT[r.type] || TINT.other, opacity: dim ? 0.35 : 1, borderWidth: sel ? 3 : r.type === "bathroom" || r.type === "kitchen" ? 2 : 1,
              borderColor: sel ? colors.brandPrimary : r.type === "bathroom" ? "#4C93B5" : r.type === "kitchen" ? "#C98B2C" : colors.border,
              alignItems: "center", justifyContent: "center", padding: 2 }}>
            <T v="caption" numberOfLines={2} style={{ textAlign: "center" }} color={colors.onSurface}>{r.name}</T>
            {due.has(r.id) ? <View style={{ position: "absolute", top: 4, right: 4, width: 10, height: 10, borderRadius: 5, backgroundColor: colors.warning }} /> : null}
          </Pressable>
        );
      })}
    </View>
  );
}

/** First free rectangle of the given size on a floor, scanning left-to-right, top-to-bottom. null = the floor is full. */
export function findSpot(rooms: Room[], floor: number, w: number, h: number) {
  const busy = rooms.filter((r) => (r.floor || 0) === floor && r.pos).map((r) => r.pos!);
  for (let y = 0; y + h <= GRID; y++) for (let x = 0; x + w <= GRID; x++) {
    if (!busy.some((b) => x < b.x + b.w && b.x < x + w && y < b.y + b.h && b.y < y + h)) return { x, y, w, h };
  }
  return null;
}
