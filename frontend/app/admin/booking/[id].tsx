import React, { useCallback, useState } from "react";
import { ScrollView, View } from "react-native";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { PhotoStrip, PROGRESS_LABEL } from "@/src/components/Partner";
import { api, fmtDate, fmtSlot, money } from "@/src/api";
import { householdLine } from "@/src/components/Household";
import SlotPicker from "@/src/components/SlotPicker";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, ErrorView, Header, Input, Loading, Row, Sheet, T, toast, Chip } from "@/src/ui";
import { PriceBreakdown } from "@/src/components/PriceBreakdown";

export default function AdminBooking() {
  const { id } = useLocalSearchParams<{ id: string }>();
  return <BookingDetail id={id} />;
}

/** The booking page body. `embedded` drops the screen header so it can sit in the desktop side panel. */
export function BookingDetail({ id, embedded }: { id: string; embedded?: boolean }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const [b, setB] = useState<any>(null);
  const [error, setError] = useState("");
  const [assign, setAssign] = useState("");
  const [partners, setPartners] = useState<any[]>([]);
  const [note, setNote] = useState("");
  const [resched, setResched] = useState(false);
  const [nd, setNd] = useState<{ date?: string; slot?: string }>({});
  const [busy, setBusy] = useState("");
  const [extras, setExtras] = useState<any[]>([]);

  const load = useCallback(async () => {
    setError("");
    try {
      const x = await api(`/admin/bookings/${id}`); setB(x); setAssign(x.assigned_to || ""); setNote(x.admin_note || "");
      setPartners(await api(`/admin/bookings/${id}/partners`).catch(() => []));
      setExtras(await api(`/admin/bookings/${id}/extras`).catch(() => []));
    } catch (e: any) { setError(e.message); }
  }, [id]);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const decide = async (xid: string, approve: boolean) => {
    setBusy(`x${xid}`);
    try { await api(`/admin/booking-extras/${xid}/decision`, { body: { approve } }); toast(approve ? "Sent to the customer" : "Rejected"); load(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const XL: Record<string, string> = { pending_admin: "Needs your OK", pending_customer: "Waiting for the customer", paid: "Approved and paid", declined: "Customer declined", rejected: "Rejected by admin", cancelled: "Cancelled by partner" };

  const update = async (body: any, key: string) => {
    setBusy(key);
    try { await api(`/admin/bookings/${id}`, { method: "PATCH", body }); toast("Booking updated"); setResched(false); load(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const refund = async () => {
    setBusy("refund");
    try { await api(`/admin/bookings/${id}/refund`, { method: "POST" }); toast("Refund processed"); load(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };

  if (error) return <View style={{ flex: 1, backgroundColor: colors.surface }}>{embedded ? null : <Header title="Booking" />}<ErrorView message={error} onRetry={load} /></View>;
  if (!b) return <View style={{ flex: 1, backgroundColor: colors.surface }}>{embedded ? null : <Header title="Booking" />}<Loading /></View>;
  const active = ["confirmed", "in_progress"].includes(b.status);

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      {embedded ? null : <Header title={b.code} subtitle={b.service_name} />}
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        <Card style={{ gap: space.sm }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T v="h3">{fmtDate(b.date)} · {fmtSlot(b.slot)}</T><Badge status={b.status} testID="admin-booking-status" /></View>
          <Row label="Customer" value={b.customer_name} />
          <Row label="Mobile" value={b.customer_mobile} />
          <Row label="Type" value={b.type === "membership" ? "Membership visit" : "One-time"} />
          <Row label="Household" value={b.household_snapshot?.name} />
          <T v="caption" color={colors.muted}>{householdLine(b.household_snapshot || {})}</T>
          {b.household_snapshot?.access_instructions ? <T v="small">Access: {b.household_snapshot.access_instructions}</T> : null}
          <Button small variant="ghost" title="View customer" onPress={() => router.push(`/admin/customer/${b.user_id}`)} style={{ alignSelf: "flex-start" }} />
        </Card>
        <Card><PriceBreakdown q={b} /></Card>
        <Card style={{ gap: 2 }}>
          <T v="h3">Payment</T>
          <Row label="Status" value={b.payment_status} />
          <Row label="Paid" value={money(b.amount_paid)} />
          {b.payment ? <Row label="Razorpay" value={b.payment.razorpay_payment_id || b.payment.razorpay_order_id || "—"} /> : null}
          {b.refund_status ? <Row label="Refund" value={b.refund_status} color={colors.warning} /> : null}
          {b.refund_status === "requested" ? <Button small title="Process refund" loading={busy === "refund"} onPress={refund} testID="admin-booking-refund-button" style={{ marginTop: space.sm }} /> : null}
        </Card>
        {b.needs_admin ? (
          <Card style={{ gap: space.sm, borderColor: colors.warning }} testID="admin-booking-flag">
            <T v="h3">Needs attention</T>
            <T v="small">{b.needs_admin_reason || "Flagged for review"}</T>
            <Button small variant="secondary" title="Clear flag" loading={busy === "flag"} onPress={async () => { setBusy("flag"); try { await api(`/admin/bookings/${id}/clear-flag`, { method: "POST" }); load(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); } }} style={{ alignSelf: "flex-start" }} />
          </Card>
        ) : null}
        {extras.length ? (
          <Card style={{ gap: space.md }} testID="admin-booking-extras">
            <T v="h3">Extra work on site</T>
            {extras.map((x) => (
              <View key={x.id} style={{ gap: 4, paddingBottom: space.sm, borderBottomWidth: 1, borderBottomColor: colors.border }}>
                {x.lines.map((l: any) => <Row key={l.name} label={`${l.name}${l.qty > 1 ? ` × ${l.qty}` : ""}`} value={money(l.amount)} />)}
                <Row label="Total with GST" value={money(x.total)} />
                {x.note ? <T v="caption" color={colors.muted}>Partner note: {x.note}</T> : null}
                <Badge label={XL[x.status] || x.status} status={x.status === "pending_admin" ? "paused" : x.status === "paid" ? "completed" : undefined} />
                {x.status === "pending_admin" ? (
                  <View style={{ flexDirection: "row", gap: space.sm }}>
                    <Button small title="Approve for customer" loading={busy === `x${x.id}`} onPress={() => decide(x.id, true)} testID={`admin-extra-approve-${x.id}`} />
                    <Button small variant="danger" title="Reject" onPress={() => decide(x.id, false)} testID={`admin-extra-reject-${x.id}`} />
                  </View>
                ) : null}
              </View>
            ))}
          </Card>
        ) : null}
        <Card style={{ gap: space.md }}>
          <T v="h3">Operations</T>
          <T v="label" color={colors.muted}>SERVICE PARTNER{b.progress ? ` · ${PROGRESS_LABEL[b.progress] || b.progress}` : ""}{b.partner_ack?.status === "pending" ? " · AWAITING ACCEPTANCE" : b.partner_ack?.status === "accepted" ? " · ACCEPTED" : ""}</T>
          {(() => {
            const c = b.partner_pay || b.partner_cost_plan;
            if (!c?.amount) return b.assigned_to ? <T v="caption" color={colors.muted} testID="admin-booking-partner-cost">No partner pay for this booking (no rate is set for this service).</T> : null;
            const m = (n: number) => `₹${Number(n).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
            const how = c.source === "service" ? [c.per_visit > 0 ? `${m(c.per_visit)} per visit` : "", c.per_unit > 0 ? `${c.units} × ${m(c.per_unit)}` : ""].filter(Boolean).join(" + ")
              : c.source === "incentive" ? `${c.units} × ${m(c.per_unit)} incentive (on top of salary)` : c.source === "category" ? "category rate" : "default rate per job";
            return <Row label={b.partner_pay ? "Partner pay (earned)" : "Partner pay (planned)"} value={`${m(c.amount)} · ${how}`} testID="admin-booking-partner-cost" />;
          })()}
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }} testID="admin-booking-partners">
            {b.status !== "confirmed" ? <T v="caption" color={colors.muted}>{b.assigned_name ? `Assigned to ${b.assigned_name}. ` : ""}Partner can be changed only before the visit starts.</T> : null}
            {b.status === "confirmed" ? <Chip label="Unassigned" selected={!assign} onPress={() => setAssign("")} testID="admin-booking-partner-none" /> : null}
            {b.status !== "confirmed" ? null : partners.map((p) => <Chip key={p.id} label={`${p.name}${p.free || p.id === b.assigned_to ? "" : " (busy)"}`} selected={assign === p.id} onPress={() => setAssign(p.id)} testID={`admin-booking-partner-${p.id}`} />)}
          </View>
          {!partners.length ? <T v="caption" color={colors.muted}>No active partners yet — add them in Admin → Partners.</T> : null}
          <PhotoStrip photos={b.photos} testID="admin-booking-photos" />
          <Input label="Internal note" value={note} onChangeText={setNote} multiline />
          <Button small variant="secondary" title={b.status === "confirmed" ? "Save partner & note" : "Save note"} loading={busy === "assign"} onPress={() => update(b.status === "confirmed" ? { assigned_to: assign, admin_note: note } : { admin_note: note }, "assign")} testID="admin-booking-assign-save" />
          {b.status === "confirmed" && assign && (assign !== b.assigned_to || b.partner_ack?.status === "pending") ? (
            <View style={{ gap: 4 }}>
              <Button small title={assign === b.assigned_to ? "Mark accepted for partner" : "Assign & mark accepted"} loading={busy === "accept"}
                onPress={() => update({ assigned_to: assign, admin_note: note, accept_for_partner: true }, "accept")} testID="admin-booking-assign-accept" />
              <T v="caption" color={colors.muted}>Use this when you have already agreed it with the partner. They are told it is confirmed and the customer sees their partner straight away.</T>
            </View>
          ) : null}
          {active ? (
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
              {b.status === "confirmed" ? <Button small variant="secondary" title="Start visit" loading={busy === "in_progress"} onPress={() => update({ status: "in_progress" }, "in_progress")} testID="admin-booking-start" /> : null}
              <Button small title="Mark completed" loading={busy === "completed"} onPress={() => update({ status: "completed" }, "completed")} testID="admin-booking-complete" />
              <Button small variant="outline" title="Reschedule" onPress={() => setResched(true)} testID="admin-booking-reschedule" />
              <Button small variant="danger" title="Cancel" loading={busy === "cancelled"} onPress={() => update({ status: "cancelled" }, "cancelled")} testID="admin-booking-cancel" />
            </View>
          ) : b.status === "pending_payment" ? (
            <Button small variant="danger" title="Cancel unpaid booking" onPress={() => update({ status: "cancelled" }, "cancelled")} testID="admin-booking-cancel" />
          ) : null}
        </Card>
        <Card style={{ gap: 4 }}>
          <T v="h3">History</T>
          {(b.history || []).map((h: any, i: number) => <T key={i} v="caption" color={colors.muted}>{new Date(h.at).toLocaleString("en-IN")} — {h.event}</T>)}
        </Card>
      </ScrollView>
      <Sheet visible={resched} onClose={() => setResched(false)} title="Reschedule visit" testID="admin-reschedule-sheet">
        <ScrollView><SlotPicker serviceId={b.service_id} date={nd.date} slot={nd.slot} onChange={(d, s) => setNd({ date: d, slot: s })} /></ScrollView>
        <Button title="Confirm new time" disabled={!nd.slot} loading={busy === "resched"} onPress={() => update(nd, "resched")} testID="admin-reschedule-confirm" />
      </Sheet>
    </View>
  );
}
