import React, { useState } from "react";
import { View } from "react-native";

import { api, fmtDate, fmtSlot, money } from "@/src/api";
import { TeBookingProposal } from "@/src/te/types";
import { space, useTheme } from "@/src/theme";
import { usePayment } from "@/src/usePayment";
import { Badge, Button, Card, Icon, T, toast } from "@/src/ui";

const DONE: Record<string, string> = { approved: "Done", awaiting_payment: "Waiting for your payment", declined: "Declined", expired: "Expired" };

// What Tez prepared. Nothing happens until the customer taps Approve here; Tez itself cannot book, pay or change a plan.
export function TeProposalCard({ proposal, onChange }: { proposal: TeBookingProposal; onChange?: (p: TeBookingProposal) => void }) {
  const { colors } = useTheme();
  const { pay, element } = usePayment();
  const [p, setP] = useState(proposal);
  const [busy, setBusy] = useState(false);
  const s = p.summary;
  const isBooking = p.kind === "booking";
  const covered = !!s.covered;
  const payNow = isBooking ? p.amount_inr > 0 : (s.when === "now" && (s.due_today_inr || 0) > 0);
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
      } else toast(isBooking ? "Booked" : "Saved for your next renewal");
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

  const open = p.status === "pending";
  return (
    <Card style={{ gap: space.sm, borderWidth: 2, borderColor: open ? colors.brandPrimary : colors.border }} testID={`te-proposal-${p.proposal_id}`}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.sm }}>
        <T weight="bold" style={{ flex: 1 }}>{isBooking ? s.title : "Change your home plan"}</T>
        <Badge label={open ? "Needs your approval" : DONE[p.status] || p.status} status={p.status === "approved" ? "active" : undefined} />
      </View>
      {isBooking ? (
        <>
          <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
            <Icon name="calendar" size={16} color={colors.muted} />
            <T>{s.date ? fmtDate(s.date) : ""}{s.slot ? ` · ${fmtSlot(s.slot)}` : ""}</T>
          </View>
          <T v="small" color={colors.muted}>{s.units} {s.unit_label || "unit"}(s){s.home ? ` · ${s.home}` : ""}</T>
          <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
            <Icon name={covered ? "badge-check" : "indian-rupee"} size={16} color={covered ? colors.brandPrimary : colors.muted} />
            <T weight="semibold">{covered ? (p.amount_inr > 0 ? "Visit covered by your membership" : "Covered by your membership") : `${money(p.amount_inr)} to pay (incl. GST)`}</T>
          </View>
          {covered && p.amount_inr > 0 ? <T v="small">+ {money(p.amount_inr)} for units beyond your plan (incl. GST)</T> : null}
          {covered && s.coverage_note ? <T v="caption" color={colors.muted}>{s.coverage_note}</T> : null}
        </>
      ) : (
        <>
          {s.lines.map((l, i) => <T key={i} v="small">{l.name}</T>)}
          <T weight="semibold">{money(s.monthly_total_inr || 0)} extra per cycle (incl. GST)</T>
          <T v="caption" color={colors.muted}>{s.note}</T>
        </>
      )}
      {open ? (
        <View style={{ flexDirection: "row", gap: space.sm, marginTop: space.xs }}>
          <Button small variant="secondary" title="Not now" disabled={busy} onPress={decline} testID={`te-proposal-decline-${p.proposal_id}`} />
          <Button small style={{ flex: 1 }} loading={busy} title={payNow ? `Approve & pay ${money(p.amount_inr)}` : "Approve"} onPress={approve} testID={`te-proposal-approve-${p.proposal_id}`} />
        </View>
      ) : p.status === "awaiting_payment" ? (
        <Button small loading={busy} title="Pay now" onPress={retryPay} testID={`te-proposal-pay-${p.proposal_id}`} />
      ) : null}
      {element}
    </Card>
  );
}
