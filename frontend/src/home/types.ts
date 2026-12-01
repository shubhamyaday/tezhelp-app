// Shapes returned by /api/home/* (backend/home_engine). The server is the source of truth for scores, readiness and dates.
export type Pos = { x: number; y: number; w: number; h: number };
export type Room = { id: string; name: string; type: string; floor: number; size_sqft?: number | null; notes?: string; pos?: Pos | null };
export type Asset = {
  id: string; category: string; label?: string; brand?: string; model?: string; room_id?: string | null; last_service_on?: string | null;
  installed_on?: string | null; warranty_until?: string | null; next_service_on?: string | null; maintenance_state: "ok" | "soon" | "overdue" | "unknown";
  interval_days?: number | null; history?: { on: string; note: string }[];
};
export const GRID = 12;
export const ROOM_TYPES: [string, string][] = [["bedroom", "Bedroom"], ["living_room", "Living room"], ["bathroom", "Bathroom"], ["kitchen", "Kitchen"],
  ["dining", "Dining"], ["balcony", "Balcony"], ["study", "Study"], ["utility", "Utility"], ["other", "Other"]];
export const ASSET_TYPES: [string, string][] = [["air_conditioner", "Air conditioner"], ["ro_purifier", "RO / water purifier"], ["refrigerator", "Refrigerator"],
  ["washing_machine", "Washing machine"], ["dishwasher", "Dishwasher"], ["microwave", "Microwave"], ["chimney", "Chimney"], ["water_heater", "Water heater"],
  ["electrical", "Electrical"], ["other_appliance", "Other appliance"], ["plumbing", "Plumbing"], ["other", "Other"]];
export const LIFECYCLE_LABEL: Record<string, string> = {
  onboarding_pending: "Setup pending", home_profile_pending: "Profile in progress", inspection_pending: "Inspection to schedule",
  inspection_scheduled: "Inspection scheduled", operational: "Ready for service", suspended: "Suspended", cancelled: "Cancelled", expired: "Expired",
};
export const labelOf = (list: [string, string][], key?: string | null) => list.find(([k]) => k === key)?.[1] || (key || "").replace(/_/g, " ");
