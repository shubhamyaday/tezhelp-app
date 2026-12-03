import React, { useState } from "react";
import { View } from "react-native";

import { api, fmtDate, fmtDateTime } from "@/src/api";
import { softShadow } from "@/src/components/TezChatUI";
import { TeRequest, friendlyDescription, prettyCategory, requestStatus } from "@/src/te/types";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Icon, Input, Sheet, T, toast } from "@/src/ui";

// Statuses where the customer may still cancel / may report a problem. The backend enforces the real rules; this only hides pointless buttons.
const NOT_CANCELLABLE = ["completed", "cancelled", "closed", "unable_to_fulfill", "resolved", "in_progress", "issue_reported", "resolution_in_progress"];
const CAN_REPORT = ["completed", "resolved"];

export function TeRequestCard({ request, onChange }: { request: TeRequest; onChange?: (r: TeRequest) => void }) {
  const { colors } = useTheme();
  const [local, setR] = useState<TeRequest | null>(null);
  const r = local && local.updated_at >= request.updated_at ? local : request;   // newest of what the parent has and what an action just returned
  const [sheet, setSheet] = useState<"" | "approve" | "cancel" | "issue">("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  const p = r.proposal;
  const awaiting = r.status === "awaiting_customer_approval" && !!p;
  const refresh = async (path: string, body?: any) => {
    setBusy(true);
    try {
      const res = await api(path, { method: "POST", body: body || {} });
      // Approve returns the updated request view; the others return it too. Fall back to a re-fetch if the shape is different.
      const next: TeRequest = res?.request_id ? res : (res?.request ?? (await api(`/te/requests/${r.request_id}`)).request);
      setR(next);
      onChange?.(next);
      setSheet("");
      setText("");
      return true;
    } catch (e: any) {
      toast(e.message, "error");
      return false;
    } finally {
      setBusy(false);
    }
  };

  const visible = (r.timeline || []).slice(-4);
  const st = requestStatus(r.status, r.status_label);
  const tone = st.tone === "muted" ? colors.muted : st.tone === "danger" ? colors.error : (colors as any)[st.tone];
  const cat = (r.category || "").toLowerCase();
  const icon = /plumb|leak|tap|geyser|water/.test(cat) ? "droplets" : /electr|wir|light|fan/.test(cat) ? "plug-zap" : /paint/.test(cat) ? "paintbrush" : /clean|bath|kitchen|sofa|pest/.test(cat) ? "sparkles" : /ac|cool|appliance|fridge|wash|tv/.test(cat) ? "wind" : "wrench";
  const done = ["completed", "resolved", "closed"].includes(r.status);
  const canCancel = !NOT_CANCELLABLE.includes(r.status);
  return (
    <View testID={`te-request-${r.request_id}`} style={[{ borderRadius: radius.lg, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: awaiting ? tone : colors.border, overflow: "hidden" }, softShadow]}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8, paddingHorizontal: space.lg, paddingVertical: 10, backgroundColor: colors.surfaceTertiary }}>
        <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: tone }} />
        <T v="small" weight="bold" color={tone} style={{ flex: 1 }} numberOfLines={1}>{st.label}</T>
        {r.urgency === "urgent" ? <View style={{ paddingHorizontal: 8, paddingVertical: 3, borderRadius: radius.pill, backgroundColor: colors.errorSoft }}><T v="caption" weight="bold" color={colors.error}>Urgent</T></View> : null}
        <T v="caption" color={colors.muted}>#{r.request_id.replace("REQ-", "")}</T>
      </View>

      <View style={{ padding: space.lg, gap: space.md }}>
        <View style={{ flexDirection: "row", gap: space.md, alignItems: "center" }}>
          <View style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center" }}>
            <Icon name={icon as any} size={21} color={colors.brandPrimary} />
          </View>
          <View style={{ flex: 1, gap: 2 }}>
            <T v="h3" numberOfLines={2}>{prettyCategory(r.subcategory || r.category)}</T>
            <T v="small" color={colors.muted}>{fmtDate(r.created_at)}{r.preferred_time ? ` · Preferred: ${r.preferred_time}` : ""}</T>
          </View>
        </View>

        <T color={colors.onSurface} style={{ lineHeight: 22 }}>{friendlyDescription(r.description)}</T>

        <View style={{ flexDirection: "row", gap: 10, padding: space.md, borderRadius: radius.md, backgroundColor: r.exploratory ? colors.warningSoft : colors.brandTertiary }}>
          <Icon name={done ? "circle-check" : r.exploratory ? "info" : "arrow-right"} size={16} color={r.exploratory ? colors.warning : colors.brandPrimary} style={{ marginTop: 3 }} />
          <View style={{ flex: 1, gap: 2 }}>
            <T v="caption" weight="bold" color={colors.muted} style={{ textTransform: "uppercase", letterSpacing: 0.6 }}>{done ? "Done" : "What happens next"}</T>
            <T v="small">{r.what_happens_next}</T>
          </View>
        </View>

        {r.provider?.name || r.scheduled_for ? (
          <View style={{ gap: 8 }}>
            {r.provider?.name ? <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}><Icon name="user-check" size={16} color={colors.brandPrimary} /><T weight="semibold">{r.provider.name}</T></View> : null}
            {r.scheduled_for ? <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}><Icon name="calendar-check" size={16} color={colors.brandPrimary} /><T weight="semibold">{r.scheduled_for}</T></View> : null}
          </View>
        ) : null}

        {awaiting && p ? (
          <View testID={`te-proposal-${r.request_id}`} style={{ padding: space.md, borderRadius: radius.md, borderWidth: 1.5, borderColor: colors.brandPrimary, backgroundColor: colors.surface, gap: 6 }}>
            <View style={{ flexDirection: "row", alignItems: "baseline", justifyContent: "space-between" }}>
              <T weight="bold">Proposal{p.provider_name ? ` from ${p.provider_name}` : ""}</T>
              <T v="h2">{p.amount_display}</T>
            </View>
            {p.description ? <T v="small" color={colors.muted}>{p.description}</T> : null}
            {p.valid_until ? <T v="caption" color={colors.muted}>Valid until {fmtDateTime(p.valid_until)}</T> : null}
            <Button testID={`te-approve-${r.request_id}`} title={`Review & approve ${p.amount_display}`} onPress={() => setSheet("approve")} style={{ marginTop: space.xs }} />
          </View>
        ) : null}

        {visible.length ? (
          <View style={{ gap: 0, paddingTop: space.xs }}>
            <T v="caption" weight="bold" color={colors.muted} style={{ textTransform: "uppercase", letterSpacing: 0.6, marginBottom: 6 }}>Progress</T>
            {visible.map((e, i) => {
              const last = i === visible.length - 1;
              return (
                <View key={`${e.at}-${i}`} style={{ flexDirection: "row", gap: 10 }}>
                  <View style={{ alignItems: "center", width: 12 }}>
                    <View style={{ width: 10, height: 10, borderRadius: 5, marginTop: 5, backgroundColor: last ? colors.brandPrimary : colors.borderStrong }} />
                    {!last ? <View style={{ flex: 1, width: 2, backgroundColor: colors.border }} /> : null}
                  </View>
                  <View style={{ flex: 1, paddingBottom: last ? 0 : 10 }}>
                    <T v="small" weight={last ? "semibold" : "regular"} color={last ? colors.onSurface : colors.muted}>{e.summary}</T>
                    <T v="caption" color={colors.muted} style={{ fontSize: 11 }}>{fmtDateTime(e.at)}</T>
                  </View>
                </View>
              );
            })}
          </View>
        ) : null}

        {(r.notes || []).slice(-3).map((n, i) => (
          <View key={`${n.at}-${i}`} style={{ padding: space.sm, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary }}>
            <T v="caption" weight="bold" color={colors.muted}>{n.author}</T>
            <T v="small">{n.text}</T>
          </View>
        ))}

        {canCancel || CAN_REPORT.includes(r.status) ? (
          <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
            {canCancel ? <Button small variant="outline" title="Cancel request" onPress={() => setSheet("cancel")} testID={`te-cancel-${r.request_id}`} /> : null}
            {CAN_REPORT.includes(r.status) ? <Button small variant="outline" title="Report an issue" onPress={() => setSheet("issue")} testID={`te-issue-${r.request_id}`} /> : null}
          </View>
        ) : null}
      </View>

      <Sheet visible={sheet === "approve"} onClose={() => setSheet("")} title="Approve this proposal?" testID="te-approve-sheet">
        {p ? (
          <View style={{ gap: space.md }}>
            <T>Provider: <T weight="bold">{p.provider_name || "TezHelp team"}</T></T>
            <T>Amount: <T weight="bold">{p.amount_display}</T></T>
            <T v="small" color={colors.muted}>Approving lets the team confirm this arrangement. It is not a payment. Payment is arranged separately, and nothing is booked until the team confirms.</T>
            <Button loading={busy} title={`Approve ${p.amount_display}`} testID="te-approve-confirm"
              onPress={() => refresh(`/te/requests/${r.request_id}/approve`, { proposal_id: p.proposal_id, confirmed_amount_inr: p.amount_inr })} />
            <Button variant="ghost" title="Not now" onPress={() => setSheet("")} />
          </View>
        ) : null}
      </Sheet>
      <Sheet visible={sheet === "cancel"} onClose={() => setSheet("")} title="Cancel this request?" testID="te-cancel-sheet">
        <View style={{ gap: space.md }}>
          <Input label="Reason (optional)" value={text} onChangeText={setText} maxLength={300} testID="te-cancel-reason" />
          <Button variant="danger" loading={busy} title="Yes, cancel" testID="te-cancel-confirm"
            onPress={async () => { if (await refresh(`/te/requests/${r.request_id}/cancel`, text.trim() ? { reason: text.trim() } : {})) toast("Request cancelled"); }} />
          <Button variant="ghost" title="Keep it" onPress={() => setSheet("")} />
        </View>
      </Sheet>
      <Sheet visible={sheet === "issue"} onClose={() => setSheet("")} title="Report an issue" testID="te-issue-sheet">
        <View style={{ gap: space.md }}>
          <Input label="What went wrong?" value={text} onChangeText={setText} multiline maxLength={600} testID="te-issue-text" />
          <Button loading={busy} disabled={text.trim().length < 5} title="Send to the team" testID="te-issue-confirm"
            onPress={async () => { if (await refresh(`/te/requests/${r.request_id}/report-issue`, { description: text.trim() })) toast("Reported. The team will look into it."); }} />
        </View>
      </Sheet>
    </View>
  );
}
