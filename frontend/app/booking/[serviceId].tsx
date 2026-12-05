import React, { useEffect, useMemo, useRef, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { Redirect, useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";

import { api, fmtDate, fmtSlot, money, newKey, withGst } from "@/src/api";
import { useAuth } from "@/src/auth";
import { Household, HouseholdForm, HouseholdOption, householdLine } from "@/src/components/Household";
import PriceBreakup from "@/src/components/PriceBreakup";
import SlotPicker from "@/src/components/SlotPicker";
import { Stars } from "@/src/components/ReviewCard";
import { radius, space, useTheme } from "@/src/theme";
import { usePayment } from "@/src/usePayment";
import { Button, Card, ErrorView, Footer, Header, Icon, Loading, Mascot, Row, Sheet, T, toast } from "@/src/ui";

type Step = "where" | "when" | "options" | "review";
const LABEL: Record<Step, string> = { where: "Address", when: "Date & time", options: "Details", review: "Review" };
// Fewest steps: skip the address when there is only one, and the details when there is nothing to choose.
const flowOf = (svc: any, hhs: any[] | null): Step[] => [
  ...((hhs?.length ?? 0) === 1 ? [] : ["where" as Step]), "when",
  ...((svc?.addons?.length || (svc?.min_units || 1) < (svc?.max_units || 10)) ? ["options" as Step] : []), "review"];

export function PriceBreakdown({ q }: { q: any }) {
  const { colors } = useTheme();
  if (q.breakup) return <PriceBreakup b={q.breakup} />;                      // the itemised version; older bookings fall back to the plain one below
  return (
    <View style={{ gap: 2 }}>
      {q.lines.map((l: any, i: number) => (
        <Row key={i} label={`${l.name}${l.qty > 1 ? ` × ${l.qty}` : ""}`} value={l.covered ? "Covered" : money(l.amount_incl_gst ?? l.amount + (l.gst || 0))} color={l.covered ? colors.success : undefined} />
      ))}
      <View style={{ height: 1, backgroundColor: colors.divider, marginVertical: space.sm }} />
      <Row label={q.total > 0 ? "Total payable" : "Nothing to pay"} value={money(q.total)} bold testID="summary-total" />
      {q.gst > 0 ? <T v="caption" color={colors.muted} testID="summary-gst">Includes GST of {money(q.gst)}.</T> : null}
    </View>
  );
}

export default function BookingWizard() {
  const { colors } = useTheme();
  const router = useRouter();
  const { serviceId, series, date: pDate, slot: pSlot, units: pUnits } = useLocalSearchParams<{ serviceId: string; series?: string; date?: string; slot?: string; units?: string }>();
  const { user, ready, membership, isMember, refresh } = useAuth();
  const { pay, element } = usePayment();
  const [cur, setCur] = useState<Step | null>(null);
  const [service, setService] = useState<any>(null);
  const [households, setHouseholds] = useState<Household[] | null>(null);
  const [hid, setHid] = useState<string>("");
  const [addHousehold, setAddHousehold] = useState(false);
  const [date, setDate] = useState<string>();
  const [slot, setSlot] = useState<string>();
  const [qty, setQty] = useState<Record<string, number>>({});
  const [units, setUnits] = useState(1);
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
      if (pUnits && !series) setUnits(Math.max(Number(s.min_units) || 1, Math.min(Number(pUnits) || 1, Number(s.max_units) || 10)));   // a membership visit: start from the units the plan covers
      setHouseholds(h);
      const preferred = h.find((x: Household) => x.id === membership?.household_id) || h[0];
      if (preferred) setHid(preferred.id);
      if (series) {   // a proposed repeat visit: pre-fill everything the customer chose last time, then let them review
        const sr = await api(`/bookings/series/${series}`);
        setHid(sr.household_id); setUnits(sr.units);
        setQty(Object.fromEntries((sr.addons || []).map((a: any) => [a.id, a.qty])));
        if (pDate && pSlot) { setDate(pDate); setSlot(pSlot); setCur("options"); }
      }
    } catch (e: any) {
      setError(e.message);
    }
  };
  useEffect(() => { if (user) load(); }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const addons = useMemo(() => Object.entries(qty).filter(([, n]) => n > 0).map(([id, n]) => ({ id, qty: n })), [qty]);

  const flow = flowOf(service, households);
  const step: Step = cur && flow.includes(cur) ? cur : flow[0];
  const at = flow.indexOf(step);
  const go = (n: number) => { setError(""); setCur(flow[Math.max(0, Math.min(flow.length - 1, at + n))]); };
  const needsQuote = step === "options" || step === "review";
  useEffect(() => {
    if (!needsQuote || !hid) return;
    setQuote(null);
    api("/bookings/quote", { body: { service_id: serviceId, household_id: hid, addons, units, date, slot, use_membership: true, frequency: "once" } })
      .then(setQuote).catch((e) => setError(e.message));
  }, [needsQuote, hid, addons, units, date, slot]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!ready) return <Loading />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: `/booking/${serviceId}` } }} />;

  const canNext = step === "where" ? !!hid : step === "when" ? !!(date && slot) : !!quote;

  const confirm = async () => {
    setBusy(true);
    setError("");
    try {
      const r = await api("/bookings", { body: { service_id: serviceId, household_id: hid, addons, units, date, slot, use_membership: true, frequency: "once", series_id: series || undefined, idempotency_key: idem.current } });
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
        setCur("when");
      }
    } finally {
      setBusy(false);
    }
  };

  const covered = quote?.covered;
  const body = () => {
    if (error && !service) return <ErrorView message={error} onRetry={load} />;
    if (!service || !households) return <Loading />;
    if (step === "where") {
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
    if (step === "when") {
      const h0 = households.find((x) => x.id === hid);
      return (
        <View style={{ gap: space.md }}>
          <T v="h2">Pick a date & time</T>
          {h0 ? (
            <Pressable onPress={() => (households.length > 1 ? setCur("where") : setAddHousehold(true))} accessibilityRole="button" testID="booking-address-chip" style={{ flexDirection: "row", alignItems: "center", gap: space.sm, padding: space.sm, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary }}>
              <Icon name="map-pin" size={16} color={colors.brandPrimary} />
              <T v="small" style={{ flex: 1 }} numberOfLines={1}>{h0.name} · {householdLine(h0)}</T>
              <T v="caption" weight="bold" color={colors.brandPrimary}>{households.length > 1 ? "Change" : "Other address"}</T>
            </Pressable>
          ) : null}
          <SlotPicker serviceId={service.id} date={date} slot={slot} maxDate={membership?.plan_snapshot?.included_service_ids?.includes(service.id) ? membership.end_date : undefined} onChange={(d, s) => { setDate(d); setSlot(s); }} />
        </View>
      );
    }
    if (step === "options") {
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
              <T v="small" color={colors.muted}>{money(isMember && service.member_price ? withGst(service, "member_price") : withGst(service))} per {(service.unit_label || "unit").replace(/^per /, "")} incl. GST{isMember && service.member_price ? " · member price" : ""}</T>
            </View>
            <Pressable testID="units-minus" disabled={units <= (service.min_units || 1)} onPress={() => setUnits(units - 1)} style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center", opacity: units <= (service.min_units || 1) ? 0.4 : 1 }}>
              <Icon name="minus" size={16} color={colors.brandPrimary} />
            </Pressable>
            <T v="h2" testID="units-value">{units}</T>
            <Pressable testID="units-plus" disabled={units >= (service.max_units || 10)} onPress={() => setUnits(units + 1)} style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center", opacity: units >= (service.max_units || 10) ? 0.4 : 1 }}>
              <Icon name="plus" size={16} color={colors.onBrandPrimary} />
            </Pressable>
          </Card>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
            <View style={{ flex: 1, gap: 2 }}>
              <T v="h2">Add-ons</T>
              <T v="small" color={colors.muted}>Optional extras for this visit.</T>
            </View>
          </View>
          {!service.addons.length ? <T color={colors.muted}>No add-ons for this service right now.</T> : service.addons.map((a: any) => {
            const n = qty[a.id] || 0;
            return (
              <Card key={a.id} testID={`addon-card-${a.id}`} style={{ flexDirection: "row", alignItems: "center", gap: space.md, borderColor: n ? colors.brandPrimary : colors.border }}>
                <View style={{ flex: 1, gap: 2 }}>
                  <T v="h3">{a.name}</T>
                  {a.description ? <T v="small" color={colors.muted}>{a.description}</T> : null}
                  <T v="small" weight="bold" color={colors.brandPrimary}>{money(withGst(a))} incl. GST{a.duration_mins ? ` · ${a.duration_mins} mins` : ""}</T>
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
        </Card>
        {covered && quote.total === 0 ? (
          <Card tone="sage" testID="booking-covered-card" style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
            <Icon name="circle-check" size={24} color={colors.success} />
            <View style={{ flex: 1 }}>
              <T v="h3">Covered by your membership</T>
              <T v="small" color={colors.muted}>Nothing to pay for this visit.</T>
            </View>
          </Card>
        ) : <Card><PriceBreakdown q={quote} /></Card>}
        {quote.is_member && !(covered && quote.total === 0) ? (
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
      <Header title={service?.name || "Book"} subtitle={`Step ${at + 1} of ${flow.length} · ${LABEL[step]}`} />
      <View style={{ flexDirection: "row", gap: 6, paddingHorizontal: space.lg, paddingTop: space.md }}>
        {flow.map((s, i) => <View key={s} style={{ flex: 1, height: 4, borderRadius: radius.pill, backgroundColor: i <= at ? colors.brandPrimary : colors.border }} />)}
      </View>
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg }}>
        {body()}
        {error && service ? <T testID="booking-error" v="small" color={colors.error}>{error}</T> : null}
      </ScrollView>
      <Footer>
        {needsQuote && quote ? <Row label={quote.total > 0 ? "Total payable" : "Covered by membership"} value={money(quote.total)} bold /> : null}
        <View style={{ flexDirection: "row", gap: space.md }}>
          {at > 0 ? <Button testID="booking-back-button" variant="secondary" title="Back" onPress={() => go(-1)} style={{ flex: 1 }} /> : null}
          {step !== "review" ? (
            <Button testID="booking-next-button" title="Continue" disabled={!canNext} onPress={() => go(1)} style={{ flex: 2 }} />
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
