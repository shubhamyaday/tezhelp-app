import React, { useMemo, useState } from "react";
import { Pressable, View } from "react-native";

import { Asset, GRID, Room } from "@/src/home/types";
import { ASSET_ICON, ROOM_ICON, ROOM_TINT, shade } from "@/src/home/visual";
import { radius, space, useTheme } from "@/src/theme";
import { Chip, Icon, T } from "@/src/ui";

// A real isometric view of the home, built from ordinary Views so it works on web and phones without extra libraries.
// Each room is a floor tile with walls. The walls are the same outline stacked a few pixels higher, which reads as a solid wall.
// Labels and appliance icons are drawn upright on top, computed from the same projection, so they stay readable at every angle.
const TILT = 54.7356;                       // true isometric
const COS_T = Math.cos((TILT * Math.PI) / 180);
const LAYERS = 9;


function Plane({ W, S, y, z, deg, interactive, children }: { W: number; S: number; y: number; z: number; deg: number; interactive?: boolean; children: React.ReactNode }) {
  return (
    <View pointerEvents={interactive ? "box-none" : "none"} style={{ position: "absolute", left: (W - S) / 2, top: y - S / 2 - z, width: S, height: S, transform: [{ rotateX: `${TILT}deg` }, { rotateZ: `${deg}deg` }] }}>
      {children}
    </View>
  );
}

export type Mode = "all" | "care" | "bathroom" | "kitchen" | "assets";

type Props = {
  rooms: Room[]; assets?: Asset[]; floor?: number | "all"; rot?: number; selectedId?: string | null; onSelect?: (r: Room) => void;
  width: number; mode?: Mode; showLabels?: boolean;
};

const careOf = (assets: Asset[], roomId: string) => {
  const mine = assets.filter((a) => a.room_id === roomId);
  return mine.some((a) => a.maintenance_state === "overdue") ? "overdue" : mine.some((a) => a.maintenance_state === "soon") ? "soon" : "";
};

export function IsoHome({ rooms, assets = [], floor = "all", rot = 0, selectedId, onSelect, width, mode = "all", showLabels = true }: Props) {
  const { colors } = useTheme();
  const placed = rooms.filter((r) => r.pos);
  const floorsAll = Array.from(new Set(placed.map((r) => r.floor || 0))).sort((a, b) => a - b);
  const floors = floor === "all" ? (floorsAll.length ? floorsAll : [0]) : [floor];
  const S = Math.min(width * 0.9 / Math.SQRT2, 330);
  const cell = S / GRID;
  const planeH = S * Math.SQRT2 * COS_T;
  const wallH = cell * 1.25;
  const step = wallH / LAYERS;
  const lift = floors.length > 1 ? planeH * 0.98 + wallH * 1.3 : 0;
  const pad = 14;
  const sceneH = Math.ceil(planeH + wallH * 1.6 + (floors.length - 1) * lift + pad * 2 + 12);
  const theta = ((45 + 90 * rot) * Math.PI) / 180;
  const cosT = Math.cos(theta), sinT = Math.sin(theta);
  const thetaDeg = 45 + 90 * rot;

  // which wall faces the viewer: normals of top/right/bottom/left rotated by theta. Down on screen = facing us.
  const edge = (nx: number, ny: number) => ({ x: nx * cosT - ny * sinT, y: nx * sinT + ny * cosT });
  const faces = { top: edge(0, -1), right: edge(1, 0), bottom: edge(0, 1), left: edge(-1, 0) };

  const dimmed = (r: Room) =>
    (mode === "bathroom" && r.type !== "bathroom") || (mode === "kitchen" && r.type !== "kitchen") ||
    (mode === "assets" && !assets.some((a) => a.room_id === r.id)) || (mode === "care" && !careOf(assets, r.id));

  const rect = (r: Room) => ({ left: r.pos!.x * cell, top: r.pos!.y * cell, width: r.pos!.w * cell, height: r.pos!.h * cell });
  // top of floor f in scene space (floor 0 is at the bottom)
  const yCenter = (idx: number) => pad + wallH * 1.2 + planeH / 2 + (floors.length - 1 - idx) * lift;
  const project = (r: Room, idx: number, z: number) => {
    const lx = (r.pos!.x + r.pos!.w / 2) * cell - S / 2, ly = (r.pos!.y + r.pos!.h / 2) * cell - S / 2;
    const px = lx * cosT - ly * sinT, py = lx * sinT + ly * cosT;
    return { x: width / 2 + px, y: yCenter(idx) + py * COS_T - z };
  };

  const P = (idx: number, z: number) => ({ W: width, S, y: yCenter(idx), z, deg: thetaDeg });

  return (
    <View testID="iso-home" style={{ width, height: sceneH, alignSelf: "center" }}>
      {floors.map((f, idx) => {
        const here = placed.filter((r) => (r.floor || 0) === f);
        const sel = here.find((r) => r.id === selectedId);
        return (
          <React.Fragment key={f}>
            {/* ground and slab */}
            <Plane {...P(idx, -wallH * 0.5)}><View style={{ width: S, height: S, borderRadius: 10, backgroundColor: colors.surfaceTertiary, opacity: 0.9 }} /></Plane>
            {[-0.3, -0.15].map((zz, i) => (
              <Plane key={i} {...P(idx, wallH * zz)}>
                {here.map((r) => <View key={r.id} style={[{ position: "absolute", backgroundColor: "#8E877A" }, rect(r)]} />)}
              </Plane>
            ))}
            {/* floors */}
            <Plane {...P(idx, 0)}>
              {here.map((r) => (
                <View key={r.id} style={[{ position: "absolute", backgroundColor: ROOM_TINT[r.type] || ROOM_TINT.other, opacity: dimmed(r) ? 0.35 : 1, borderWidth: 0.5, borderColor: "rgba(255,255,255,0.7)" }, rect(r)]} />
              ))}
            </Plane>
            {/* walls: the outline stacked upwards, shaded by which way each wall faces */}
            {Array.from({ length: LAYERS }).map((_, i) => (
              <Plane key={i} {...P(idx, step * (i + 1))}>
                {here.map((r) => {
                  const t = ROOM_TINT[r.type] || ROOM_TINT.other;
                  const front = (n: { x: number; y: number }) => (n.y > 0.1 ? (n.x < 0 ? shade(t, 0.8) : shade(t, 0.62)) : shade(t, 0.9));
                  const bw = Math.max(2, cell * 0.13);
                  return (
                    <View key={r.id} style={[{ position: "absolute", borderTopWidth: bw, borderRightWidth: bw, borderBottomWidth: bw, borderLeftWidth: bw, opacity: dimmed(r) ? 0.3 : 1,
                      borderTopColor: front(faces.top), borderRightColor: front(faces.right), borderBottomColor: front(faces.bottom), borderLeftColor: front(faces.left) }, rect(r)]} />
                  );
                })}
              </Plane>
            ))}
            <Plane {...P(idx, wallH + step)}>
              {here.map((r) => <View key={r.id} style={[{ position: "absolute", borderWidth: Math.max(1.5, cell * 0.1), borderColor: "#FFFFFF", opacity: dimmed(r) ? 0.3 : 0.95 }, rect(r)]} />)}
            </Plane>
            {/* the selected room is raised and outlined in the brand colour */}
            {sel ? (
              <>
                <Plane {...P(idx, 0)}><View style={[{ position: "absolute", backgroundColor: colors.brandPrimary, opacity: 0.18 }, rect(sel)]} /></Plane>
                {[0, 1, 2, 3].map((i) => (
                  <Plane key={i} {...P(idx, wallH + step * (2 + i))}>
                    <View style={[{ position: "absolute", borderWidth: Math.max(2, cell * 0.14), borderColor: colors.brandPrimary }, rect(sel)]} />
                  </Plane>
                ))}
              </>
            ) : null}
            {/* tap targets */}
            <Plane {...P(idx, wallH * 0.6)} interactive>
              {here.map((r) => (
                <Pressable key={r.id} testID={`iso-room-${r.id}`} accessibilityRole="button" accessibilityLabel={`${r.name}, ${r.type.replace("_", " ")}`} onPress={() => onSelect?.(r)} style={[{ position: "absolute" }, rect(r)]} />
              ))}
            </Plane>
          </React.Fragment>
        );
      })}
      {/* upright labels and appliance icons */}
      {showLabels ? floors.map((f, idx) => placed.filter((r) => (r.floor || 0) === f).map((r) => {
        const c = project(r, idx, wallH * 0.3);
        const a = assets.filter((x) => x.room_id === r.id);
        const care = careOf(assets, r.id);
        const on = r.id === selectedId;
        const big = r.pos!.w * r.pos!.h >= 6;
        const dim = dimmed(r);
        return (
          <View key={r.id} pointerEvents="none" style={{ position: "absolute", left: c.x - 46, top: c.y - 16, width: 92, alignItems: "center", gap: 2, opacity: dim ? 0.4 : 1 }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 3, paddingHorizontal: 6, paddingVertical: 2, borderRadius: radius.pill, backgroundColor: on ? colors.brandPrimary : "rgba(255,255,255,0.92)", borderWidth: 1, borderColor: on ? colors.brandPrimary : "rgba(0,0,0,0.08)" }}>
              <Icon name={(ROOM_ICON[r.type] || "house") as any} size={11} color={on ? "#FFFFFF" : colors.brandPrimary} />
              {big || on ? <T v="caption" weight="bold" numberOfLines={1} color={on ? "#FFFFFF" : colors.onSurface} style={{ fontSize: 10, maxWidth: 62 }}>{r.name}</T> : null}
              {care ? <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: care === "overdue" ? colors.error : colors.warning }} /> : null}
            </View>
            {a.length ? (
              <View style={{ flexDirection: "row", gap: 2 }}>
                {a.slice(0, 4).map((x) => (
                  <View key={x.id} style={{ width: 17, height: 17, borderRadius: 9, backgroundColor: "#FFFFFF", alignItems: "center", justifyContent: "center", borderWidth: 1.5, borderColor: x.maintenance_state === "overdue" ? colors.error : x.maintenance_state === "soon" ? colors.warning : colors.brandPrimary }}>
                    <Icon name={(ASSET_ICON[x.category] || "box") as any} size={9} color={colors.onSurface} />
                  </View>
                ))}
                {a.length > 4 ? <View style={{ minWidth: 17, height: 17, borderRadius: 9, paddingHorizontal: 3, backgroundColor: colors.onSurface, alignItems: "center", justifyContent: "center" }}><T v="caption" weight="bold" color="#FFFFFF" style={{ fontSize: 9 }}>+{a.length - 4}</T></View> : null}
              </View>
            ) : null}
          </View>
        );
      })) : null}
    </View>
  );
}

const MODES: [Mode, string][] = [["all", "Overview"], ["care", "Care alerts"], ["bathroom", "Bathrooms"], ["kitchen", "Kitchen"], ["assets", "Appliances"]];

/** The house with its own controls: rotate, floor picker and what to highlight. */
export function HomeStage({ rooms, assets = [], selectedId, onSelect, width, modes = true, floorPicker = true, initialFloor = "all" }: {
  rooms: Room[]; assets?: Asset[]; selectedId?: string | null; onSelect?: (r: Room) => void; width: number; modes?: boolean; floorPicker?: boolean; initialFloor?: number | "all";
}) {
  const { colors } = useTheme();
  const [rot, setRot] = useState(0);
  const [floor, setFloor] = useState<number | "all">(initialFloor);
  const [mode, setMode] = useState<Mode>("all");
  const floors = useMemo(() => Array.from(new Set(rooms.filter((r) => r.pos).map((r) => r.floor || 0))).sort((a, b) => a - b), [rooms]);
  const shown = floors.length > 1 ? floor : floors[0] ?? 0;
  const rotBtn = (icon: string, d: number, label: string, id: string) => (
    <Pressable testID={id} accessibilityLabel={label} onPress={() => setRot((r) => (r + d + 4) % 4)} style={{ width: 36, height: 36, borderRadius: 18, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border, alignItems: "center", justifyContent: "center" }}>
      <Icon name={icon as any} size={17} color={colors.brandPrimary} />
    </Pressable>
  );
  return (
    <View style={{ gap: space.sm }} testID="home-stage">
      <View style={{ borderRadius: radius.lg, backgroundColor: colors.brandTertiary, overflow: "hidden", paddingVertical: space.xs }}>
        <IsoHome rooms={rooms} assets={assets} floor={shown} rot={rot} selectedId={selectedId} onSelect={onSelect} width={width} mode={mode} />
        <View style={{ position: "absolute", top: 8, right: 8, gap: 6 }}>{rotBtn("rotate-cw", 1, "Rotate the home right", "iso-rot-right")}{rotBtn("rotate-ccw", -1, "Rotate the home left", "iso-rot-left")}</View>
        <View style={{ position: "absolute", left: 10, bottom: 8, flexDirection: "row", gap: 10 }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 4 }}><View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: colors.warning }} /><T v="caption" color={colors.muted} style={{ fontSize: 10 }}>Due soon</T></View>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 4 }}><View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: colors.error }} /><T v="caption" color={colors.muted} style={{ fontSize: 10 }}>Overdue</T></View>
        </View>
      </View>
      {floorPicker && floors.length > 1 ? (
        <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
          <Chip label="All floors" selected={floor === "all"} onPress={() => setFloor("all")} testID="iso-floor-all" />
          {floors.map((f) => <Chip key={f} label={f === 0 ? "Ground" : `Floor ${f}`} selected={floor === f} onPress={() => setFloor(f)} testID={`iso-floor-${f}`} />)}
        </View>
      ) : null}
      {modes ? (
        <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
          {MODES.map(([k, l]) => <Chip key={k} label={l} selected={mode === k} onPress={() => setMode(k)} testID={`iso-mode-${k}`} />)}
        </View>
      ) : null}
    </View>
  );
}
