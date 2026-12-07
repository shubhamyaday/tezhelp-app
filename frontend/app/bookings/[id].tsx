import React, { useCallback, useEffect, useState } from "react";
import { ScrollView, View } from "react-native";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate, fmtSlot, money } from "@/src/api";
import { useAuth } from "@/src/auth";
import { householdLine } from "@/src/components/Household";
import SlotPicker from "@/src/components/SlotPicker";
import { radius, space, useTheme } from "@/src/theme";
import { usePayment } from "@/src/usePayment";
import { Badge, Button, Card, ErrorView, FadeIn, Header, Loading, Mascot, Row, Sheet, T, toast } from "@/src/ui";
import { PriceBreakdown } from "../booking/[serviceId]";
import ReviewCard from "@/src/components/ReviewCard";
import { Avatar, PhotoStrip, PROGRESS_LABEL } from "@/src/components/Partner";

export default function BookingDetail() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { id, confirmed } = useLocalSearchParams<{ id: string; confirmed?: string }>();
  const { refresh } = useAuth();
  const { pay, element } = usePayment();
  const [b, setB] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [resched, setResched] = useState(false);
  const [nd, setNd] = useState<{ date?: string; slot?: string }>({});

  const load = useCallback(async () => {
    setError("");
    try { setB(await api(`/bookings/${id}`)); } catch (e: any) { setError(e.message); }
  }, [id]);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  // while the visit is live, the partner's arrival, the start code and extra-work requests show up by themselves
  useEffect(() => {
    if (!b || !["confirmed", "in_progress"].includes(b.status)) return;
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [b?.status, load]); // eslint-disable-line react-hooks/exhaustive-deps

  const approveExtra = async (xid: string) => {
    setBusy(true);
    try {
      const r = await api(`/bookings/${id}/extras/${xid}/approve`, { method: "POST" });
      const out = await pay(r.payment);
      if (out.status === "paid") toast("Paid. Your partner can go ahead.");
      else if (out.status === "failed") toast(out.reason, "error");
      await load();
    } catch (e: any) { toast(e.message, "error"); load(); } finally { setBusy(false); }
  };
  const declineExtra = async (xid: string) => {
    try { await api(`/bookings/${id}/extras/${xid}/decline`, { body: { reason: "" } }); toast("Declined"); load(); } catch (e: any) { toast(e.message, "error"); }
  };
  const newCode = async () => {
    try { await api(`/bookings/${id}/start-code/new`, { method: "POST" }); load(); } catch (e: any) { toast(e.message, "error"); }
  };

  const retryPay = async () => {
    setBusy(true);
    try {
      const r = await api(`/bookings/${id}/pay`, { method: "POST" });
      if (r.payment) {
        const out = await pay(r.payment);
        if (out.status === "paid") { toast("Payment verified. Booking confirmed."); refresh(); }
        else if (out.status === "failed") toast(out.reason, "error");
      }
      await load();
    } catch (e: any) {
      toast(e.message, "error");
      load();
    } finally { setBusy(false); }
  };

  const cancel = async () => {
    setBusy(true);
    try {
      await api(`/bookings/${id}/cancel`, { method: "POST" });
      toast("Booking cancelled");
      setCancelOpen(false);
      refresh();
      load();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  const reschedule = async () => {
    setBusy(true);
    try {
      await api(`/bookings/${id}/reschedule`, { body: nd });
      toast("Booking rescheduled");
      setResched(false);
      load();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  if (error) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title="Booking" /><ErrorView message={error} onRetry={load} /></View>;
  if (!b) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title="Booking" /><Loading /></View>;
  const h = b.household_snapshot;
  const justConfirmed = confirmed === "1" && b.status === "confirmed";
  // extra work the partner is waiting on comes first, so it can't be missed
  const waitingExtras = (b.extras || []).filter((x: any) => x.status === "pending_customer");
  const otherExtras = (b.extras || []).filter((x: any) => !["pending_customer", "cancelled"].includes(x.status));
  const extraCard = (x: any) => (
    <Card key={x.id} style={{ gap: space.sm, borderWidth: x.status === "pending_customer" ? 2 : 1, borderColor: x.status === "pending_customer" ? colors.brandPrimary : colors.border, backgroundColor: x.status === "pending_customer" ? colors.warningSoft : undefined }} testID={`booking-extra-${x.id}`}>
      <T v="h3">{x.status === "pending_customer" ? `${x.partner_name?.split(" ")[0] || "Your partner"} needs your OK` : "Extra work"}</T>
      <T v="small" color={colors.muted}>{x.status === "pending_customer" ? "Extra work suggested" : `${x.partner_name?.split(" ")[0]} suggested`}{x.note ? `: “${x.note}”` : "."}</T>
      {x.lines.map((l: any) => <Row key={l.name} label={`${l.name}${l.qty > 1 ? ` × ${l.qty}` : ""}`} value={money(l.amount_incl_gst ?? l.amount + (l.gst || 0))} />)}
      <Row label="Total (incl. GST)" value={money(x.total)} />
      {x.status === "pending_customer" ? (
        <>
          <T v="caption" color={colors.muted}>Nothing is charged unless you approve.</T>
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Button title={`Approve & pay ${money(x.total)}`} loading={busy} onPress={() => approveExtra(x.id)} style={{ flex: 2 }} testID={`extra-approve-${x.id}`} />
            <Button variant="outline" title="Decline" onPress={() => declineExtra(x.id)} style={{ flex: 1 }} testID={`extra-decline-${x.id}`} />
          </View>
        </>
      ) : <T v="small" color={x.status === "paid" ? colors.success : colors.muted}>{x.status === "paid" ? "Approved and paid" : x.status === "declined" ? "You declined this" : x.status === "rejected" ? "Not offered" : x.status}</T>}
    </Card>
  );

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={justConfirmed ? "Booking confirmed" : "Booking details"} back={!justConfirmed} right={justConfirmed ? <Button small variant="secondary" title="Done" onPress={() => router.replace("/(tabs)/home")} testID="booking-done-button" /> : undefined} />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        {waitingExtras.map(extraCard)}
        {justConfirmed ? (
          <FadeIn>
            <Card tone="brand" testID="booking-confirmation-banner" style={{ alignItems: "center", gap: space.sm, padding: space.xl, borderRadius: radius.xl }}>
              <Mascot pose="bookingConfirmed" size={170} />
              <T v="h1" color={colors.onBrand}>You're all set</T>
              <T color={colors.onBrand} style={{ textAlign: "center", opacity: 0.85 }}>We'll see you on {fmtDate(b.date)} at {fmtSlot(b.slot)}.</T>
            </Card>
          </FadeIn>
        ) : null}
        {!justConfirmed && (["in_progress", "completed"].includes(b.status) || (b.status === "confirmed" && b.date === new Date().toLocaleDateString("en-CA"))) ? (
          <Card tone="sage" testID="booking-status-illustration" style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
            <Mascot pose={b.status === "completed" ? "serviceCompleted" : b.status === "in_progress" ? "serviceProgress" : "onTheWay"} size={96} />
            <View style={{ flex: 1, gap: 2 }}>
              <T v="h3">{b.status === "completed" ? "Visit complete" : b.status === "in_progress" ? "Your home is being cared for" : b.progress === "arrived" ? "Your partner has arrived" : b.progress === "on_the_way" ? "Your partner is on the way" : "Your visit is today"}</T>
              <T v="small" color={colors.muted}>{b.status === "completed" ? "Thank you for choosing TezHelp." : b.status === "in_progress" ? "Our professional is working on it now." : `See you at ${fmtSlot(b.slot)}.`}</T>
            </View>
          </Card>
        ) : null}
        {b.assigned_name && b.status !== "cancelled" ? (
          <Card testID="booking-partner-card" style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
            <Avatar url={b.assigned_photo} />
            <View style={{ flex: 1 }}>
              <T v="h3">{b.assigned_name}</T>
              <T v="small" color={colors.muted}>Your TezHelp partner · {PROGRESS_LABEL[b.progress] || "Assigned"}</T>
            </View>
          </Card>
        ) : null}
        {b.start_code ? (
          <Card tone="brand" style={{ alignItems: "center", gap: space.sm }} testID="booking-start-code">
            <T color={colors.onBrand}>{b.assigned_name?.split(" ")[0] || "Your partner"} is at your door. Share this code to start.</T>
            <T v="display" color={colors.onBrand} style={{ letterSpacing: 8 }}>{b.start_code.locked ? "Locked" : b.start_code.code}</T>
            <T v="caption" color={colors.onBrand} style={{ opacity: 0.85 }}>Only give it once you've seen their TezHelp ID.</T>
            {b.start_code.locked ? <Button small variant="secondary" title="Make a new code" onPress={newCode} testID="booking-new-code" /> : null}
          </Card>
        ) : null}
        {otherExtras.map(extraCard)}
        <PhotoStrip photos={b.photos} testID="booking-photos" />
        {b.status === "completed" ? <ReviewCard bookingId={b.id} /> : null}
        {b.status === "pending_payment" ? (
          <Card tone="sage" testID="booking-pending-card" style={{ gap: space.sm }}>
            <T v="h3">Payment pending</T>
            <T v="small" color={colors.muted}>Your slot is held for 15 minutes. Complete the payment to confirm.</T>
            <Button testID="booking-retry-payment-button" title={`Pay ${money(b.total)}`} loading={busy} onPress={retryPay} />
          </Card>
        ) : null}
        <Card style={{ gap: space.sm }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
            <T v="h2">{b.service_name}</T>
            <Badge status={b.status} testID="booking-status-badge" />
          </View>
          <Row label="Booking ID" value={b.code} testID="booking-code" />
          <Row label="Date" value={fmtDate(b.date, { weekday: "long", day: "numeric", month: "long" })} />
          <Row label="Time" value={fmtSlot(b.slot)} />
          <Row label="Type" value={b.type === "membership" ? "Membership visit" : "One-time service"} />
          {b.assigned_name ? <Row label="Partner" value={b.assigned_name} /> : null}
          <Row label="Household" value={h?.name} />
          <T v="caption" color={colors.muted}>{h ? householdLine(h) : ""}</T>
        </Card>
        <Card>
          <PriceBreakdown q={b} />
          {b.amount_paid > 0 ? <Row label="Amount paid" value={money(b.amount_paid)} testID="booking-amount-paid" color={colors.success} /> : null}
          {b.refund_status ? <Row label="Refund" value={b.refund_status === "refunded" ? "Refunded" : "Requested"} /> : null}
        </Card>
        {b.policy?.can_reschedule ? <Button testID="booking-reschedule-button" variant="outline" icon="calendar-plus" title="Reschedule" onPress={() => setResched(true)} /> : null}
        {b.policy?.can_cancel || b.status === "pending_payment" ? <Button testID="booking-cancel-button" variant="danger" title="Cancel booking" onPress={() => setCancelOpen(true)} /> : null}
        {b.status === "confirmed" && !b.policy?.can_cancel ? <T v="caption" color={colors.muted}>Changes close {b.policy?.cancel_cutoff_hours} hours before the visit. Contact support for help.</T> : null}
      </ScrollView>
      <Sheet visible={cancelOpen} onClose={() => setCancelOpen(false)} title="Cancel this booking?" testID="cancel-booking-sheet">
        <T color={colors.muted}>{b.covered ? "Your membership visit will be returned to your balance." : b.amount_paid > 0 ? "A refund to your original payment method will be requested." : "Your slot will be released."}</T>
        <Button testID="cancel-booking-confirm-button" variant="danger" title="Yes, cancel" loading={busy} onPress={cancel} />
        <Button variant="ghost" title="Keep booking" onPress={() => setCancelOpen(false)} testID="cancel-booking-keep-button" />
      </Sheet>
      <Sheet visible={resched} onClose={() => setResched(false)} title="Pick a new time" testID="reschedule-sheet">
        <ScrollView>
          <SlotPicker serviceId={b.service_id} date={nd.date} slot={nd.slot} onChange={(d, s) => setNd({ date: d, slot: s })} />
        </ScrollView>
        <Button testID="reschedule-confirm-button" title="Confirm new time" disabled={!nd.slot} loading={busy} onPress={reschedule} />
      </Sheet>
      {element}
    </View>
  );
}
