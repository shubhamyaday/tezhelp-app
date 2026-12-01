import React, { useState } from "react";
import { View } from "react-native";

import { api, fmtDate } from "@/src/api";
import { TeRequest, prettyCategory } from "@/src/te/types";
import { radius, space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Input, Sheet, T, toast } from "@/src/ui";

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
  return (
    <Card testID={`te-request-${r.request_id}`} style={{ gap: space.sm }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <T v="caption" color={colors.muted} style={{ flex: 1 }}>{r.request_id}</T>
        {r.urgency === "urgent" ? <Badge label="Urgent" status="cancelled" /> : null}
      </View>
      <Badge label={r.status_label} />
      <T v="h3">{prettyCategory(r.subcategory || r.category)}</T>
      <T color={colors.muted}>{r.description}</T>
      {r.preferred_time ? <T v="small" color={colors.muted}>Preferred time: {r.preferred_time}</T> : null}
      {r.exploratory ? (
        <View style={{ padding: space.md, borderRadius: radius.md, backgroundColor: colors.warningSoft }}>
          <T v="small">{r.what_happens_next}</T>
        </View>
      ) : <T v="small">{r.what_happens_next}</T>}
      {r.provider?.name ? <T v="small" weight="bold">Provider: {r.provider.name}</T> : null}
      {r.scheduled_for ? <T v="small" weight="bold">Scheduled: {r.scheduled_for}</T> : null}

      {awaiting && p ? (
        <View testID={`te-proposal-${r.request_id}`} style={{ padding: space.md, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary, gap: 4 }}>
          <T v="h3">Proposal · {p.amount_display}</T>
          {p.provider_name ? <T v="small">From {p.provider_name}</T> : null}
          {p.description ? <T v="small">{p.description}</T> : null}
          {p.valid_until ? <T v="caption" color={colors.muted}>Valid until {fmtDate(p.valid_until, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}</T> : null}
          <Button testID={`te-approve-${r.request_id}`} small title={`Review & approve ${p.amount_display}`} onPress={() => setSheet("approve")} style={{ marginTop: space.sm }} />
        </View>
      ) : null}

      {visible.length ? (
        <View style={{ gap: 2, marginTop: space.xs }}>
          {visible.map((e, i) => (
            <T key={`${e.at}-${i}`} v="caption" color={colors.muted}>• {e.summary}</T>
          ))}
        </View>
      ) : null}
      {(r.notes || []).slice(-3).map((n, i) => (
        <T key={`${n.at}-${i}`} v="small" color={colors.muted}>{n.author}: {n.text}</T>
      ))}

      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", marginTop: space.xs }}>
        {!NOT_CANCELLABLE.includes(r.status) ? <Button small variant="outline" title="Cancel request" onPress={() => setSheet("cancel")} testID={`te-cancel-${r.request_id}`} /> : null}
        {CAN_REPORT.includes(r.status) ? <Button small variant="outline" title="Report an issue" onPress={() => setSheet("issue")} testID={`te-issue-${r.request_id}`} /> : null}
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
    </Card>
  );
}
