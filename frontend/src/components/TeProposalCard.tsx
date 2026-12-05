import React, { useState } from "react";
import { View } from "react-native";

import { api, fmtDate, fmtSlot, money } from "@/src/api";
import { TeBookingProposal } from "@/src/te/types";
import { softShadow } from "@/src/components/TezChatUI";
import { radius, space, useTheme } from "@/src/theme";
import { usePayment } from "@/src/usePayment";
import { Button, Icon, T, toast } from "@/src/ui";

const GOLD_DARK = "#8A6A12";

const DONE: Record<string, string> = { approved: "Done", awaiting_payment: "Waiting for your payment", declined: "Declined", cancelled: "Cancelled. Slot released", expired: "Expired" };

// What Tez prepared. Nothing happens until the customer taps Approve here; Tez itself cannot book, pay or change a plan.
export function TeProposalCard({ proposal, onChange, onEdit }: { proposal: TeBookingProposal; onChange?: (p: TeBookingProposal) => void; onEdit?: (text: string) => void }) {
  const { colors } = useTheme();
  const { pay, element } = usePayment();
  const [p, setP] = useState(proposal);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const s = p.summary;
  const isBooking = p.kind === "booking";
  const isChange = p.kind === "change";
  const covered = !!s.covered;
  const payNow = isChange ? false : isBooking ? p.amount_inr > 0 : (s.when === "now" && (s.due_today_inr || 0) > 0);
  const update = (x: TeBookingProposal) => { setP(x); onChange?.(x); };

  const approve = async () => {
    setBusy(true);
    try {
      const r = await api(`/te/proposals/${p.proposal_id}/approve`, { method: "POST" });
      update(r.proposal);
      if (r.payment) {
        const out = await pay(r.payment);
        if (out.status === "paid") {
          update({ ...r.proposal, status: "approved" });
          toast(isBooking ? "Paid. Your booking is confirmed" : "Paid. Your plan is updated");
        } else if (out.status === "failed") toast(out.reason || "Payment failed. You can try again from the card.", "error");
      } else toast(isChange ? (r.result?.message || "Done") : isBooking ? "Booked" : "Saved for your next renewal");
    } catch (e: any) { toast(e.message, "error"); try { update(await api(`/te/proposals/${p.proposal_id}`)); } catch { /* keep the card as it is */ } } finally { setBusy(false); }
  };
  const retryPay = async () => {
    setBusy(true);
    try {
      const r = isBooking ? await api(`/bookings/${p.booking_id}/pay`, { method: "POST" }) : await api("/home-plan/pay-pending");
      if (!r.payment) { toast("Nothing left to pay"); return; }
      const out = await pay(r.payment);
      if (out.status === "paid") update({ ...p, status: "approved" });
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const decline = async () => {
    setBusy(true);
    try { update(await api(`/te/proposals/${p.proposal_id}/decline`, { method: "POST" })); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  // Withdraws the proposal. If it was holding an unpaid slot, the server releases it for others.
  const cancel = async (thenEdit: boolean) => {
    setBusy(true);
    try {
      const was = p.summary.title;
      update(await api(`/te/proposals/${p.proposal_id}/cancel`, { method: "POST" }));
      setConfirm(false);
      if (thenEdit) onEdit?.(`I want to change the ${was} booking${s.date ? ` on ${s.date}` : ""}. I've cancelled that one, please help me set it up again with different details.`);
      else toast(awaiting ? "Cancelled. Your slot is free again and nothing was charged." : "Cancelled");
    } catch (e: any) { toast(e.message, "error"); try { update(await api(`/te/proposals/${p.proposal_id}`)); } catch { /* keep the card as it is */ } } finally { setBusy(false); }
  };

  const open = p.status === "pending";
  const awaiting = p.status === "awaiting_payment";
  const tone = open ? GOLD_DARK : awaiting ? colors.warning : p.status === "approved" ? colors.success : colors.muted;
  const stateLabel = open ? "Needs your approval" : awaiting ? "Waiting for your payment" : p.status === "approved" ? (isChange ? "Done" : payNow || p.amount_inr > 0 ? "Paid and confirmed" : "Confirmed") : DONE[p.status] || p.status;
  const stateIcon = open ? "hand" : awaiting ? "clock" : p.status === "approved" ? "circle-check" : "circle-x";
  const d = s.date ? new Date(s.date + "T12:00:00") : null;
  const lines = (s.lines || []).filter((l) => l && l.name);
  return (
    <View testID={`te-proposal-${p.proposal_id}`} style={[{ borderRadius: radius.lg, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: open || awaiting ? tone : colors.border, overflow: "hidden" }, softShadow]}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8, paddingHorizontal: space.lg, paddingVertical: 10, backgroundColor: open ? "#FBF3E0" : awaiting ? "#FBF3E0" : p.status === "approved" ? colors.brandTertiary : colors.surfaceTertiary }}>
        <Icon name={stateIcon as any} size={16} color={tone} />
        <T v="small" weight="bold" color={tone} style={{ flex: 1 }} numberOfLines={1}>{stateLabel}</T>
        {covered && isBooking ? (
          <View style={{ flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 8, paddingVertical: 3, borderRadius: radius.pill, backgroundColor: colors.brandTertiary }}>
            <Icon name="badge-check" size={12} color={colors.brandPrimary} /><T v="caption" weight="bold" color={colors.brandPrimary}>In your plan</T>
          </View>
        ) : null}
      </View>

      <View style={{ padding: space.lg, gap: space.md }}>
        {isChange ? (
          <View style={{ gap: space.sm }} testID={`te-change-${p.proposal_id}`}>
            <T v="h3">{s.title}</T>
            {lines.map((l, i) => (
              <View key={i} style={{ gap: 2, padding: space.sm, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary }}>
                <T v="caption" weight="bold" color={colors.muted} style={{ textTransform: "uppercase", letterSpacing: 0.5 }}>{l.name}</T>
                <T v="small" color={colors.muted} style={{ textDecorationLine: "line-through" }}>{l.before}</T>
                <T weight="semibold">{l.after}</T>
              </View>
            ))}
            {s.note ? <T v="caption" color={colors.muted}>{s.note}</T> : null}
          </View>
        ) : isBooking ? (
          <View style={{ flexDirection: "row", gap: space.md, alignItems: "center" }}>
            {d ? (
              <View style={{ width: 58, borderRadius: radius.md, backgroundColor: colors.brandTertiary, alignItems: "center", paddingVertical: 8 }}>
                <T v="caption" weight="bold" color={colors.brandPrimary} style={{ textTransform: "uppercase", letterSpacing: 0.6 }}>{d.toLocaleDateString("en-IN", { weekday: "short" })}</T>
                <T v="h2" color={colors.brandPrimary} style={{ lineHeight: 28 }}>{d.getDate()}</T>
                <T v="caption" weight="semibold" color={colors.brandPrimary} style={{ textTransform: "uppercase" }}>{d.toLocaleDateString("en-IN", { month: "short" })}</T>
              </View>
            ) : null}
            <View style={{ flex: 1, gap: 2 }}>
              <T v="h3" numberOfLines={2}>{s.title}</T>
              {s.slot ? <T color={colors.muted}>{fmtSlot(s.slot)}</T> : null}
              <T v="small" color={colors.muted}>{s.units} {String(s.unit_label || "unit").replace(/^per\s+/i, "")}{s.units === 1 ? "" : "s"}{s.home ? ` · ${s.home}` : ""}</T>
            </View>
          </View>
        ) : (
          <View style={{ gap: 4 }}>
            <T v="h3">Change your home plan</T>
            {lines.map((l, i) => <T key={i} v="small" color={colors.muted}>{l.name}</T>)}
          </View>
        )}

        {!isChange ? <View style={{ borderTopWidth: 1, borderTopColor: colors.border, borderStyle: "dashed" }} /> : null}

        {isChange ? null : isBooking ? (
          <View style={{ gap: 6 }}>
            {!covered ? lines.map((l, i) => (
              <View key={i} style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}>
                <T v="small" color={colors.muted} style={{ flex: 1 }}>{l.name}</T>
                <T v="small" color={colors.muted}>{money(l.amount_incl_gst ?? l.amount)}</T>
              </View>
            )) : null}
            <View style={{ flexDirection: "row", alignItems: "baseline", justifyContent: "space-between" }}>
              <T weight="semibold">{covered && p.amount_inr <= 0 ? "To pay" : "Total (incl. GST)"}</T>
              <T v="h2" color={covered && p.amount_inr <= 0 ? colors.success : colors.onSurface}>{covered && p.amount_inr <= 0 ? "₹0" : money(p.amount_inr)}</T>
            </View>
            {covered && p.amount_inr > 0 ? <T v="small" color={colors.muted}>Includes {money(p.amount_inr)} for units beyond your plan.</T> : null}
            {covered && s.coverage_note ? <T v="caption" color={colors.muted}>{s.coverage_note}</T> : null}
          </View>
        ) : (
          <View style={{ gap: 4 }}>
            <View style={{ flexDirection: "row", alignItems: "baseline", justifyContent: "space-between" }}>
              <T weight="semibold">Extra per cycle (incl. GST)</T>
              <T v="h2">{money(s.monthly_total_inr || 0)}</T>
            </View>
            {s.when === "now" && (s.due_today_inr || 0) > 0 ? <T v="small" color={colors.muted}>Due today: {money(s.due_today_inr || 0)}</T> : null}
            {s.note ? <T v="caption" color={colors.muted}>{s.note}</T> : null}
          </View>
        )}

        {open ? (
          <View style={{ gap: space.sm }}>
            <Button loading={busy} title={payNow ? `Approve & pay ${money(p.amount_inr)}` : isChange ? "Approve change" : "Approve"} onPress={approve} testID={`te-proposal-approve-${p.proposal_id}`} />
            <View style={{ flexDirection: "row", gap: space.sm }}>
              {isBooking && onEdit ? <Button small variant="outline" icon="pencil" title="Change details" disabled={busy} onPress={() => cancel(true)} style={{ flex: 1 }} testID={`te-proposal-edit-${p.proposal_id}`} /> : null}
              <Button small variant="ghost" title="Not now" disabled={busy} onPress={decline} style={{ flex: 1 }} testID={`te-proposal-decline-${p.proposal_id}`} />
            </View>
            {payNow ? <T v="caption" color={colors.muted} style={{ textAlign: "center" }}>You'll pay securely in the next step. Nothing is charged until then.</T> : null}
          </View>
        ) : awaiting ? (
          <View style={{ gap: space.sm }}>
            <Button loading={busy} title={`Pay ${money(p.amount_inr)} now`} onPress={retryPay} testID={`te-proposal-pay-${p.proposal_id}`} />
            <T v="caption" color={colors.muted} style={{ textAlign: "center" }}>Your slot is held for a short time while you pay.</T>
            {confirm ? (
              <View style={{ gap: space.sm, padding: space.md, borderRadius: radius.md, backgroundColor: colors.errorSoft }} testID={`te-proposal-cancel-confirm-${p.proposal_id}`}>
                <T v="small">Cancel this booking? Your slot is released for others and nothing is charged.</T>
                <View style={{ flexDirection: "row", gap: space.sm }}>
                  <Button small variant="danger" title="Yes, cancel" loading={busy} onPress={() => cancel(false)} style={{ flex: 1 }} testID={`te-proposal-cancel-yes-${p.proposal_id}`} />
                  <Button small variant="outline" title="Keep it" disabled={busy} onPress={() => setConfirm(false)} style={{ flex: 1 }} />
                </View>
              </View>
            ) : (
              <View style={{ flexDirection: "row", gap: space.sm }}>
                {isBooking && onEdit ? <Button small variant="outline" icon="pencil" title="Change details" disabled={busy} onPress={() => cancel(true)} style={{ flex: 1 }} testID={`te-proposal-edit-${p.proposal_id}`} /> : null}
                <Button small variant="ghost" title="Cancel booking" disabled={busy} onPress={() => setConfirm(true)} style={{ flex: 1 }} testID={`te-proposal-cancel-${p.proposal_id}`} />
              </View>
            )}
          </View>
        ) : null}
      </View>
      {element}
    </View>
  );
}
