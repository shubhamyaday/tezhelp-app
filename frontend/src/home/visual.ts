// Shared look for the home visuals: icons and colours per room type and appliance, so every screen shows the home the same way.
export const ROOM_ICON: Record<string, string> = { bedroom: "bed-double", living_room: "sofa", bathroom: "bath", kitchen: "cooking-pot", dining: "utensils", balcony: "trees", study: "briefcase", utility: "washing-machine", other: "house" };
export const ASSET_ICON: Record<string, string> = { air_conditioner: "air-vent", ro_purifier: "droplets", refrigerator: "refrigerator", washing_machine: "washing-machine", dishwasher: "waves", microwave: "microwave", chimney: "wind", water_heater: "flame", electrical: "zap", other_appliance: "plug", plumbing: "wrench", other: "box" };

// floor colour per room type (light), walls are derived from it
export const ROOM_TINT: Record<string, string> = { bathroom: "#BFE0EE", kitchen: "#F5DDB3", bedroom: "#DDD3EE", living_room: "#CFE5C8", dining: "#EBD9C0", balcony: "#C9ECDD", study: "#E4DEC4", utility: "#DADADA", other: "#E7E1D4" };

export function shade(hex: string, f: number): string {
  const n = parseInt(hex.replace("#", ""), 16);
  const c = (v: number) => Math.max(0, Math.min(255, Math.round(v * f)));
  return `#${[(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => c(v).toString(16).padStart(2, "0")).join("")}`;
}
