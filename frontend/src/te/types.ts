// Shapes returned by the Tez backend (backend/te). Everything shown to customers comes from these; nothing is derived client-side.
export type TeProposal = {
  proposal_id: string; provider_name?: string | null; amount_inr: number; amount_display: string;
  description?: string | null; valid_until?: string | null; scheduled_for?: string | null; status: string;
};
export type TeTimelineEvent = { at: string; status: string; actor: string; summary: string; visible?: boolean };
export type TeRequest = {
  request_id: string; home_id: string; category: string; subcategory?: string | null; description: string;
  urgency: "normal" | "urgent" | string; preferred_time?: string | null; status: string; status_label: string;
  what_happens_next: string; exploratory: boolean; handled_by?: string | null; handed_to_operations: boolean;
  provider?: { name: string } | null; scheduled_for?: string | null; proposal?: TeProposal | null; approved: boolean;
  payment_confirmed: boolean; timeline: TeTimelineEvent[]; notes: { at: string; author: string; text: string }[];
  created_at: string; updated_at: string;
};
export type TeOption = {
  option_id: string; provider_name: string; service: string; price_text?: string | null; price_unit?: string | null;
  area_served?: string | null; source_url: string; source_title?: string | null; source_domain?: string | null;
  request_id?: string | null; shortlisted: boolean; is_quote: false; verified_by_tezhelp: false;
};
export type TeBookingProposal = {
  proposal_id: string; kind: "booking" | "plan_change" | "change"; status: string; amount_inr: number; expires_at: string; booking_id?: string | null;
  summary: { title: string; date?: string; slot?: string; units?: number; unit_label?: string; covered?: boolean; coverage_note?: string; total_inr?: number;
             home?: string; when?: string; monthly_total_inr?: number; due_today_inr?: number; note?: string; lines: { name: string; amount?: number; amount_incl_gst?: number; before?: string; after?: string }[]; op?: string };
};
export type TeLink = { label: string; href: string };
export type TeAction = { tool: string; ok: boolean; request_id?: string; error?: string };
export type TeChatResponse = {
  conversation_id: string; reply: string; requests: TeRequest[]; actions: TeAction[]; links: TeLink[]; options?: TeOption[]; proposals?: TeBookingProposal[]; message_id?: string | null; degraded: boolean;
};
export type TeTranscriptEntry = { role: "user" | "assistant"; text: string; at?: string };

export const newMessageId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
const ACRONYMS = new Set(["ac", "tv", "ro", "ups", "cctv", "led", "wifi", "ev", "gst", "id"]);
export const prettyCategory = (c?: string | null) =>
  (c || "").replace(/_/g, " ").trim().split(/\s+/).filter(Boolean)
    .map((w, i) => (ACRONYMS.has(w.toLowerCase()) ? w.toUpperCase() : i === 0 ? w.charAt(0).toUpperCase() + w.slice(1).toLowerCase() : w.toLowerCase())).join(" ");

/** Short chip text and group for the My requests list. The full sentence stays in `status_label` on the detail view. */
export type RequestGroup = "action" | "active" | "done";
export const REQUEST_STATUS: Record<string, { label: string; group: RequestGroup; tone: "warning" | "info" | "success" | "muted" | "danger" }> = {
  submitted: { label: "Sent to team", group: "active", tone: "info" },
  under_review: { label: "Being reviewed", group: "active", tone: "info" },
  clarification_required: { label: "Needs your reply", group: "action", tone: "warning" },
  sourcing: { label: "Finding a provider", group: "active", tone: "info" },
  quote_pending: { label: "Getting quotes", group: "active", tone: "info" },
  proposal_ready: { label: "Proposal ready", group: "action", tone: "warning" },
  awaiting_customer_approval: { label: "Approve to go ahead", group: "action", tone: "warning" },
  approved: { label: "Approved", group: "active", tone: "success" },
  payment_pending: { label: "Payment due", group: "action", tone: "warning" },
  confirmed: { label: "Confirmed", group: "active", tone: "success" },
  scheduled: { label: "Scheduled", group: "active", tone: "success" },
  in_progress: { label: "In progress", group: "active", tone: "success" },
  completed: { label: "Completed", group: "done", tone: "success" },
  issue_reported: { label: "Issue reported", group: "active", tone: "danger" },
  resolution_in_progress: { label: "Fixing the issue", group: "active", tone: "warning" },
  resolved: { label: "Resolved", group: "done", tone: "success" },
  cancelled: { label: "Cancelled", group: "done", tone: "muted" },
  unable_to_fulfill: { label: "Couldn't be arranged", group: "done", tone: "muted" },
  closed: { label: "Closed", group: "done", tone: "muted" },
};
export const requestStatus = (s: string, fallback?: string) => REQUEST_STATUS[s] || { label: fallback || s, group: "active" as RequestGroup, tone: "info" as const };

/** Tez writes the description for the team in the third person ("Customer wants..."). Show it to the customer in plain words. */
export const friendlyDescription = (d?: string | null) => {
  const t = (d || "").trim()
    .replace(/^the customer('s)?\s+/i, (_m, p) => (p ? "Your " : "You "))
    .replace(/^customer('s)?\s+/i, (_m, p) => (p ? "Your " : "You "))
    .replace(/^You (wants|needs|asked|would like|is asking)/i, (_m, v) => ({ wants: "You want", needs: "You need", asked: "You asked", "would like": "You would like", "is asking": "You are asking" } as any)[v.toLowerCase()] || "You want")
    .replace(/^You wants a person to /i, "You want someone to ");
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : "";
};
