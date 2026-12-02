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
  proposal_id: string; kind: "booking" | "plan_change"; status: string; amount_inr: number; expires_at: string; booking_id?: string | null;
  summary: { title: string; date?: string; slot?: string; units?: number; unit_label?: string; covered?: boolean; coverage_note?: string; total_inr?: number;
             home?: string; when?: string; monthly_total_inr?: number; due_today_inr?: number; note?: string; lines: { name: string; amount: number }[] };
};
export type TeLink = { label: string; href: string };
export type TeAction = { tool: string; ok: boolean; request_id?: string; error?: string };
export type TeChatResponse = {
  conversation_id: string; reply: string; requests: TeRequest[]; actions: TeAction[]; links: TeLink[]; options?: TeOption[]; proposals?: TeBookingProposal[]; message_id?: string | null; degraded: boolean;
};
export type TeTranscriptEntry = { role: "user" | "assistant"; text: string; at?: string };

export const newMessageId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
export const prettyCategory = (c?: string | null) => (c || "").replace(/_/g, " ").replace(/^\w/, (m) => m.toUpperCase());
