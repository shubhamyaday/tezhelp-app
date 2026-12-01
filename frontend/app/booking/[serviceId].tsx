import React, { useEffect, useMemo, useRef, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { Redirect, useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";

import { api, fmtDate, fmtSlot, money, newKey } from "@/src/api";
import { useAuth } from "@/src/auth";
import { Household, HouseholdForm, HouseholdOption, householdLine } from "@/src/components/Household";
import SlotPicker from "@/src/components/SlotPicker";
import { Stars } from "@/src/components/ReviewCard";
import { radius, space, useTheme } from "@/src/theme";
import { usePayment } from "@/src/usePayment";
import { Button, Card, ErrorView, Footer, Header, Icon, Loading, Mascot, Row, Sheet, T, toast } from "@/src/ui";

const STEPS = ["Household", "Date & time", "Units & add-ons", "Summary"];

export function PriceBreakdown({ q }: { q: any }) {
  const { colors } = useTheme();
  return (
    <View style={{ gap: 2 }}>
      {q.lines.map((l: any, i: number) => (
        <Row key={i} label={`${l.name}${l.qty > 1 ? ` × ${l.qty}` : ""}`} value={l.covered ? "Covered" : money(l.amount)} color={l.covered ? colors.success : undefined} />
      ))}
      <View style={{ height: 1, backgroundColor: colors.divider, marginVertical: space.sm }} />
      <Row label="Subtotal" value={money(q.subtotal)} />
      <Row label="GST" value={money(q.gst)} testID="summary-gst" />
      <Row label={q.total > 0 ? "Total payable" : "Nothing to pay"} value={money(q.total)} bold testID="summary-total" />
    </View>
  );
}

export default function BookingWizard() {
  const { colors } = useTheme();
  const router = useRouter();
  const { serviceId, series, date: pDate, slot: pSlot } = useLocalSearchParams<{ serviceId: string; series?: string; date?: string; slot?: string }>();
  const { user, ready, membership, isMember, refresh } = useAuth();
  const { pay, element } = usePayment();
  const [step, setStep] = useState(0);
  const [service, setService] = useState<any>(null);
  const [households, setHouseholds] = useState<Household[] | null>(null);
  const [hid, setHid] = useState<string>("");
  const [addHousehold, setAddHousehold] = useState(false);
  const [date, setDate] = useState<string>();
  const [slot, setSlot] = useState<string>();
  const [qty, setQty] = useState<Record<string, number>>({});
  const [units, setUnits] = useState(1);
  const [freq, setFreq] = useState<"once" | "weekly" | "biweekly">("once");
  const [quote, setQuote] = useState<any>(null);
  const [reviews, setReviews] = useState<any[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const idem = useRef(newKey());

  const load = async () => {
    setError("");
    try {
      const [s, h, r] = await Promise.all([api(`/catalog/services/${serviceId}`), api("/households"), api(`/catalog/services/${serviceId}/reviews`, { auth: false }).catch(() => [])]);
      setReviews(r);
      setService(s);
      setHouseholds(h);
      const preferred = h.find((x: Household) => x.id === membership?.household_id) || h[0];
      if (preferred) setHid(preferred.id);
      if (series) {   // a proposed repeat visit: pre-fill everything the customer chose last time, then let them review
        const sr = await api(`/bookings/series/${series}`);
        setHid(sr.household_id); setUnits(sr.units);
        setQty(Object.fromEntries((sr.addons || []).map((a: any) => [a.id, a.qty])));
        if (pDate && pSlot) { setDate(pDate); setSlot(pSlot); setStep(2); }
      }
    } catch (e: any) {
      setError(e.message);
    }
  };
  useEffect(() => { if (user) load(); }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const addons = useMemo(() => Object.entries(qty).filter(([, n]) => n > 0).map(([id, n]) => ({ id, qty: n })), [qty]);

  useEffect(() => {
    if (step < 2 || !hid) return;
    setQuote(null);
    api("/bookings/quote", { body: { service_id: serviceId, household_id: hid, addons, units, date, slot, use_membership: true, frequency: series ? "once" : freq } })
      .then(setQuote).catch((e) => setError(e.message));
  }, [step, hid, addons, units, date, slot, freq]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!ready) return <Loading />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: `/booking/${serviceId}` } }} />;

  const canNext = step === 0 ? !!hid : step === 1 ? !!(date && slot) : step === 2 ? !!quote : !!quote;

  const confirm = async () => {
    setBusy(true);
    setError("");
    try {
      const r = await api("/bookings", { body: { service_id: serviceId, household_id: hid, addons, units, date, slot, use_membership: true, frequency: series ? "once" : freq, series_id: series || undefined, idempotency_key: idem.current } });
      let payment = r.payment;
      while (payment) {
        const out = await pay(payment);
        if (out.status === "paid") break;
        setBusy(false);
        if (out.status === "failed") toast(out.reason || "Payment failed. You can retry.", "error");
        // Booking stays on hold for 15 minutes; user can retry from the summary.
        router.replace({ pathname: "/bookings/[id]", params: { id: r.booking.id } });
        return;
      }
      refresh();
      router.replace({ pathname: "/bookings/[id]", params: { id: r.booking.id, confirmed: "1" } });
    } catch (e: any) {
      setError(e.message);
      if (e.status === 409 || e.status === 410) {
        idem.current = newKey();
        setStep(1);
      }
    } finally {
      setBusy(false);
    }
  };

  const covered = quote?.covered;
  const body = () => {
    if (error && !service) return <ErrorView message={error} onRetry={load} />;
    if (!service || !households) return <Loading />;
    if (step === 0) {
      return (
        <View style={{ gap: space.md }}>
          <T v="h2">Where should we come?</T>
          {households.map((h) => <HouseholdOption key={h.id} h={h} selected={hid === h.id} onPress={() => setHid(h.id)} />)}
          <Button testID="booking-add-household-button" variant="outline" icon="plus" title="Add a household" onPress={() => setAddHousehold(true)} />
          {reviews.length ? (
            <View style={{ gap: space.sm, marginTop: space.lg }} testID="booking-reviews">
              <T v="h3">What customers say</T>
              {reviews.slice(0, 3).map((r) => (
                <Card key={r.id} style={{ gap: 4 }}>
                  <Stars value={r.rating} size={14} />
                  {r.comment ? <T v="small">{r.comment}</T> : null}
                  <T v="caption" color={colors.muted}>{r.customer_name}</T>
                </Card>
              ))}
            </View>
          ) : null}
        </View>
      );
    }
    if (step === 1) {
      return (
        <View style={{ gap: space.md }}>
          <T v="h2">Pick a date & time</T>
          <SlotPicker serviceId={service.id} date={date} slot={slot} maxDate={membership?.plan_snapshot?.included_service_ids?.includes(service.id) ? membership.end_date : undefined} onChange={(d, s) => { setDate(d); setSlot(s); }} />
        </View>
      );
    }
    if (step === 2) {
      return (
        <View style={{ gap: space.md }}>
          {quote && membership?.plan_snapshot?.included_service_ids?.length ? (
            <Card tone="sage" testID="booking-entitlement-card" style={{ gap: 4 }}>
              <T v="label" color={colors.brandPrimary}>MEMBERSHIP</T>
              <T v="h3">{covered ? `${service.name} is covered` : "Not covered for this visit"}</T>
              <T v="small" color={colors.muted}>{quote.membership_note}{quote.visits_remaining != null ? ` · ${quote.visits_remaining} visit(s) remaining` : ""}</T>
            </Card>
          ) : null}
          <Card testID="booking-units-card" style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
            <View style={{ flex: 1, gap: 2 }}>
              <T v="h3">How many {service.unit_label ? `${service.unit_label}(s)` : "units"}?</T>
              <T v="small" color={colors.muted}>{money(isMember && service.member_price ? service.member_price : service.price)} per {(service.unit_label || "unit").replace(/^per /, "")} + {service.gst_rate}% GST{isMember && service.member_price ? " · member price" : ""}</T>
            </View>
            <Pressable testID="units-minus" disabled={units <= (service.min_units || 1)} onPress={() => setUnits(units - 1)} style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center", opacity: units <= (service.min_units || 1) ? 0.4 : 1 }}>
              <Icon name="minus" size={16} color={colors.brandPrimary} />
            </Pressable>
            <T v="h2" testID="units-value">{units}</T>
            <Pressable testID="units-plus" disabled={units >= (service.max_units || 10)} onPress={() => setUnits(units + 1)} style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center", opacity: units >= (service.max_units || 10) ? 0.4 : 1 }}>
              <Icon name="plus" size={16} color={colors.onBrandPrimary} />
            </Pressable>
          </Card>
          {!series && service.allow_repeat !== false ? (
            <Card style={{ gap: space.sm }} testID="booking-frequency-card">
              <T v="h3">How often?</T>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                {([["once", "Just once", ""], ["biweekly", "Every 2 weeks", "2 visits a month"], ["weekly", "Every week", "4 visits a month"]] as const).map(([k, l, sub]) => (
                  <Pressable key={k} testID={`freq-${k}`} onPress={() => setFreq(k)} accessibilityRole="radio" accessibilityState={{ selected: freq === k }}
                    style={{ flexGrow: 1, minWidth: 100, padding: space.md, borderRadius: radius.md, borderWidth: freq === k ? 2 : 1, borderColor: freq === k ? colors.brandPrimary : colors.border, backgroundColor: freq === k ? colors.brandTertiary : colors.surface }}>
                    <T v="h3" color={freq === k ? colors.brandPrimary : colors.onSurface}>{l}</T>
                    {sub ? <T v="caption" color={colors.muted}>{sub}</T> : null}
                  </Pressable>
                ))}
              </View>
              {freq !== "once" ? <T v="small" color={colors.muted} testID="freq-note">{quote?.recurring?.note || "We'll suggest each next visit a few days ahead for you to confirm. You pay per visit and can stop anytime."}</T> : null}
            </Card>
          ) : null}
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
            <View style={{ flex: 1, gap: 2 }}>
              <T v="h2">Add-ons</T>
              <T v="small" color={colors.muted}>Optional extras for this visit.</T>
            </View>
            <Mascot pose="addons" size={96} />
          </View>
          {!service.addons.length ? <T color={colors.muted}>No add-ons for this service right now.</T> : service.addons.map((a: any) => {
            const n = qty[a.id] || 0;
            return (
              <Card key={a.id} testID={`addon-card-${a.id}`} style={{ flexDirection: "row", alignItems: "center", gap: space.md, borderColor: n ? colors.brandPrimary : colors.border }}>
                <View style={{ flex: 1, gap: 2 }}>
                  <T v="h3">{a.name}</T>
                  {a.description ? <T v="small" color={colors.muted}>{a.description}</T> : null}
                  <T v="small" weight="bold" color={colors.brandPrimary}>{money(a.price)} + {a.gst_rate}% GST{a.duration_mins ? ` · ${a.duration_mins} mins` : ""}</T>
                </View>
                {n === 0 ? (
                  <Button small variant="secondary" title="Add" testID={`addon-add-${a.id}`} onPress={() => setQty((p) => ({ ...p, [a.id]: 1 }))} />
                ) : (
                  <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
                    <Pressable testID={`addon-minus-${a.id}`} onPress={() => setQty((p) => ({ ...p, [a.id]: n - 1 }))} style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
                      <Icon name="minus" size={16} color={colors.brandPrimary} />
                    </Pressable>
                    <T v="h3" testID={`addon-qty-${a.id}`}>{n}</T>
                    <Pressable testID={`addon-plus-${a.id}`} disabled={n >= (a.max_qty || 1)} onPress={() => setQty((p) => ({ ...p, [a.id]: n + 1 }))} style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center", opacity: n >= (a.max_qty || 1) ? 0.4 : 1 }}>
                      <Icon name="plus" size={16} color={colors.onBrandPrimary} />
                    </Pressable>
                  </View>
                )}
              </Card>
            );
          })}
        </View>
      );
    }
    if (!quote) return <Loading label="Calculating price…" />;
    const h = households.find((x) => x.id === hid)!;
    return (
      <View style={{ gap: space.md }}>
        <T v="h2">Review your booking</T>
        <Card style={{ gap: space.sm }} testID="booking-summary-card">
          <Row label="Service" value={service.name} />
          <Row label="Household" value={h.name} />
          <T v="caption" color={colors.muted}>{householdLine(h)}</T>
          <Row label="Date" value={fmtDate(date)} testID="summary-date" />
          <Row label="Time" value={fmtSlot(slot)} testID="summary-slot" />
          {freq !== "once" && !series ? <Row label="Repeats" value={freq === "weekly" ? "Every week" : "Every 2 weeks"} testID="summary-repeat" /> : null}
          {covered ? <Row label="Membership" value="Covered visit" color={colors.success} /> : null}
        </Card>
        <Card><PriceBreakdown q={quote} /></Card>
        {quote.is_member ? (
          <View testID="booking-member-applied" style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
            <Icon name="badge-check" size={16} color={colors.success} />
            <T v="small" color={colors.success}>Member price applied · no platform fee</T>
          </View>
        ) : quote.member_savings > 0 ? (
          <Card tone="sage" testID="booking-member-nudge" style={{ gap: space.sm }}>
            <T v="h3">Save with TezHelp Membership</T>
            <T v="small" color={colors.muted}>Members would pay {money(quote.member_total)} for this booking — no platform fee and member prices. Membership is billed separately.</T>
            <Button small variant="outline" title="Become a Member" onPress={() => router.push("/membership/join")} testID="booking-become-member-button" />
          </Card>
        ) : null}
        {service.instructions ? <T v="caption" color={colors.muted}>{service.instructions}</T> : null}
      </View>
    );
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={service?.name || "Book"} subtitle={`Step ${step + 1} of 4 · ${STEPS[step]}`} />
      <View style={{ flexDirection: "row", gap: 6, paddingHorizontal: space.lg, paddingTop: space.md }}>
        {STEPS.map((s, i) => <View key={s} style={{ flex: 1, height: 4, borderRadius: radius.pill, backgroundColor: i <= step ? colors.brandPrimary : colors.border }} />)}
      </View>
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg }}>
        {body()}
        {error && service ? <T testID="booking-error" v="small" color={colors.error}>{error}</T> : null}
      </ScrollView>
      <Footer>
        {step >= 2 && quote ? <Row label={quote.total > 0 ? "Total payable" : "Covered by membership"} value={money(quote.total)} bold /> : null}
        <View style={{ flexDirection: "row", gap: space.md }}>
          {step > 0 ? <Button testID="booking-back-button" variant="secondary" title="Back" onPress={() => { setError(""); setStep(step - 1); }} style={{ flex: 1 }} /> : null}
          {step < 3 ? (
            <Button testID="booking-next-button" title="Continue" disabled={!canNext} onPress={() => { setError(""); setStep(step + 1); }} style={{ flex: 2 }} />
          ) : (
            <Button testID="booking-confirm-button" title={quote?.total > 0 ? `Pay ${money(quote.total)}` : "Confirm booking"} loading={busy} disabled={!quote} onPress={confirm} style={{ flex: 2 }} />
          )}
        </View>
      </Footer>
      <Sheet visible={addHousehold} onClose={() => setAddHousehold(false)} title="Add household" testID="add-household-sheet">
        <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled">
          <HouseholdForm onSaved={(h) => { setHouseholds((p) => [...(p || []), h]); setHid(h.id); setAddHousehold(false); }} />
        </KeyboardAwareScrollView>
      </Sheet>
      {element}
    </View>
  );
}
