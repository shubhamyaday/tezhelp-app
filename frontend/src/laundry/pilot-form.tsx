import React, { useEffect, useRef, useState } from "react";
import { Pressable, View } from "react-native";

import { api } from "@/src/api";
import { attribution, track } from "@/src/analytics";
import { currentFix } from "@/src/utils/location";
import { PIECE_GRAMS, SERVICE, SPEED, Row2, Stepper, isPiece, kgText, qtyText, rupees, speedsOf, usePoll } from "@/src/laundry/kit";
import { SlotPicker } from "@/src/laundry/customer/slotpicker";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Icon, Input, T, toast } from "@/src/ui";

/** The order form used for a pilot order: on the public /order page (no login) and in the admin when taking an order over WhatsApp. */
export function PilotForm({ onDone, admin, initialCode }: { onDone: (r: any) => void; admin?: boolean; initialCode?: string }) {
  const { colors } = useTheme();
  const prices = usePoll<any>("/laundry/prices", [], 600);
  const [f, setF] = useState({ name: "", mobile: "", flat: "", address: "", landmark: "", pincode: "", care_notes: "" });
  const [service, setService] = useState("wash_fold");
  const [speed, setSpeed] = useState("next_day");
  const [kg, setKg] = useState(5);
  const [pcs, setPcs] = useState(15);
  const ironing = isPiece(service);
  const grams = ironing ? pcs * PIECE_GRAMS : Math.round(kg * 1000);
  const [slot, setSlot] = useState<any>(null);
  const [quote, setQuote] = useState<any>(null);
  const [pin, setPin] = useState<{ lat: number; lng: number } | null>(null);
  const [locating, setLocating] = useState(false);
  const [code, setCode] = useState("");
  const [applied, setApplied] = useState("");
  const [codeErr, setCodeErr] = useState("");
  const [offers, setOffers] = useState<any[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const slots = usePoll<any[]>(`/laundry/slots?speed=${speed}`, [speed], 60);
  const rates = usePoll<any>("/laundry/pilot/rates", [], 600);
  const price = (sv: string, sp: string) => { const r = isPiece(sv) ? rates.data?.per_piece?.[sp] : rates.data?.per_kg?.[sv]?.[sp === "tez" ? "next_day" : sp]; return r == null ? "" : rupees(r); };
  const unit = (sv: string) => (isPiece(sv) ? "/piece" : "/kg");
  const minGrams = prices.data?.min_order_grams?.[service]?.[speed];
  const min = ironing ? (minGrams ?? 15 * PIECE_GRAMS) / PIECE_GRAMS : (minGrams ?? 5000) / 1000;
  const maxPcs = prices.data?.max_pieces?.[speed] ?? 60;
  const choose = (sv: string) => { begin(); setService(sv); if (!speedsOf(sv).includes(speed)) setSpeed("next_day"); };
  const started = useRef(false);
  const begin = () => {                                           // once, on the first thing the visitor changes
    if (started.current || admin) return;
    started.current = true;
    track("begin_checkout", { value: Math.round((quote?.payable || 0) / 100), currency: "INR" });
  };
  const set = (k: string) => (v: string) => { if (v) begin(); setF({ ...f, [k]: v }); };
  useEffect(() => { if (ironing) setPcs((n) => Math.min(maxPcs, Math.max(min, n))); else if (kg < min) setKg(min); }, [min, maxPcs, ironing]); // eslint-disable-line
  useEffect(() => { if (slots.data && !slots.data.find((s) => slot && s.available !== false && s.date === slot.date && s.start === slot.start)) setSlot(slots.data.find((s) => s.available !== false) || null); }, [slots.data]); // eslint-disable-line
  const mobile = f.mobile.replace(/\D/g, "").slice(-10);
  const body = { service, speed, est_grams: grams, code: applied, mobile: mobile.length === 10 ? mobile : "" };
  useEffect(() => {
    let live = true;
    api("/laundry/pilot/quote", { method: "POST", body, auth: false }).then((q) => {
      if (!live) return;
      setQuote(q); setErr("");
      if (q.coupon_error) { setCodeErr(q.coupon_error); setApplied(""); } else if (applied) setCodeErr("");
    }).catch((e) => live && (setQuote(null), setErr(e.message)));
    return () => { live = false; };
  }, [service, speed, grams, applied, mobile]); // eslint-disable-line
  useEffect(() => {
    let live = true;
    api("/laundry/pilot/coupons", { method: "POST", body: { ...body, code: "" }, auth: false }).then((r) => live && setOffers(r)).catch(() => live && setOffers([]));
    return () => { live = false; };
  }, [service, speed, grams, mobile]); // eslint-disable-line
  const best = applied ? null : offers.find((o) => o.eligible);       // the offer that saves the most, shown beside the total before anyone taps it
  const [preview, setPreview] = useState<any>(null);
  useEffect(() => {
    let live = true;
    if (!best) { setPreview(null); return; }
    api("/laundry/pilot/quote", { method: "POST", body: { ...body, code: best.code }, auth: false }).then((q) => live && setPreview(q.coupon ? q : null)).catch(() => live && setPreview(null));
    return () => { live = false; };
  }, [best?.code, service, speed, grams, mobile]); // eslint-disable-line
  const apply = (c: string) => { const v = c.trim().toUpperCase(); setCode(v); setCodeErr(""); setApplied(v); };
  useEffect(() => { if (initialCode && /^[A-Za-z0-9]{2,12}$/.test(initialCode)) apply(initialCode); }, [initialCode]); // eslint-disable-line   // /order?code=TH07 fills the box and shows the discount
  const locate = async () => {
    setLocating(true);
    const fix = await currentFix(12000);
    setLocating(false);
    if (fix) { setPin({ lat: fix.lat, lng: fix.lng }); setErr(""); } else setErr("We could not get your location. Allow location access in your browser or phone, or type your address.");
  };
  const submit = async () => {
    if (!slot) return setErr("Pick a pickup time");
    setBusy(true); setErr("");
    try {
      const body = { ...f, service, speed, est_grams: grams, slot_date: slot.date, slot_start: slot.start, code: applied, attribution: admin ? {} : attribution(), ...(pin || {}) };
      const r = await api(admin ? "/laundry/admin/pilot/orders" : "/laundry/pilot/order", { method: "POST", body, auth: !!admin });
      toast("Order placed");
      if (!admin) track("purchase", { transaction_id: r.id, value: Math.round(r.payable / 100), currency: "INR", new_customer: !!r.new_customer, ...(quote?.coupon ? { coupon: quote.coupon } : {}), items: [{ item_id: service, item_name: SERVICE[service], quantity: 1 }] });   // once, only for orders customers place themselves
      onDone(r);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <View style={{ gap: space.md }} testID="pilot-form">
      <T v="h3">1. Choose your service</T>
      <View style={{ gap: space.sm }} testID="pf-services">
        {([["wash_fold", "Washed, dried, folded", "washing-machine"], ["wash_iron", "Washed, dried, ironed", "shirt"], ["iron_piece", "Your clean clothes, ironed. Paid by the piece", "shirt"]] as const).map(([k, sub, ic]) => {
          const on = service === k;
          return (
            <Pressable key={k} testID={`pf-service-${k}`} onPress={() => choose(k)}
              style={{ flexDirection: "row", alignItems: "center", gap: space.md, paddingVertical: 10, paddingHorizontal: space.md, borderRadius: radius.md, borderWidth: on ? 2 : 1, borderColor: on ? colors.brandPrimary : colors.border, backgroundColor: on ? colors.brandTertiary : colors.surfaceSecondary }}>
              <View style={{ width: 36, height: 36, borderRadius: 18, alignItems: "center", justifyContent: "center", backgroundColor: on ? colors.brandPrimary : colors.brandTertiary }}>
                <Icon name={ic as any} size={20} color={on ? "#fff" : colors.brandPrimary} />
              </View>
              <View style={{ flex: 1 }}>
                <T weight="bold">{SERVICE[k]}</T>
                <T v="caption" color={colors.muted}>{sub}</T>
              </View>
              <View style={{ alignItems: "flex-end" }}>
                <T weight="extrabold" style={{ fontSize: 17 }} color={on ? colors.brandPrimary : undefined}>{price(k, speed)}<T v="caption" color={colors.muted}> {unit(k)}</T></T>
                <T v="caption" color={colors.muted}>incl. GST</T>
              </View>
            </Pressable>
          );
        })}
      </View>
      <View style={{ flexDirection: "row", backgroundColor: colors.brandTertiary, borderRadius: radius.md, padding: 4 }}>
        {speedsOf(service).map((sp) => (
          <Pressable key={sp} testID={`pf-speed-${sp}`} onPress={() => { begin(); setSpeed(sp); }} style={{ flex: 1, minHeight: 56, paddingVertical: 6, paddingHorizontal: 2, borderRadius: radius.md - 2, alignItems: "center", justifyContent: "center", backgroundColor: speed === sp ? colors.surfaceSecondary : "transparent" }}>
            {ironing ? (
              <>
                <T weight="bold" color={speed === sp ? colors.brandPrimary : colors.muted}>{sp === "next_day" ? "Next-day" : sp === "tez" ? "Tez" : "Express"}</T>
                <T weight="extrabold" color={speed === sp ? colors.brandPrimary : colors.muted}>{price(service, sp)}</T>
                <T v="caption" color={colors.muted} style={{ textAlign: "center" }}>{sp === "next_day" ? "by 8 pm next day" : sp === "tez" ? "in 120 minutes" : "by 9 pm same day"}</T>
              </>
            ) : (
              <>
                <T weight="bold" color={speed === sp ? colors.brandPrimary : colors.muted}>{sp === "next_day" ? "Next-day" : "Express"} · {price(service, sp)}/kg</T>
                <T v="caption" color={colors.muted}>{sp === "next_day" ? "Back by 8 pm next day" : "Back by 9 pm same day"}</T>
              </>
            )}
          </Pressable>
        ))}
      </View>
      {ironing ? (
        <>
          <T weight="bold">How many clothes?</T>
          <Stepper value={pcs} onChange={(v: number) => { begin(); setPcs(v); }} min={min} max={maxPcs} step={1} unit={pcs === 1 ? "piece" : "pieces"} />
          <T v="caption" color={colors.muted} testID="pf-iron-note">Minimum {min} pieces{speed === "tez" ? `, up to ${maxPcs}. Your clothes are back within 120 minutes of pickup` : ""}. We count them with you at your door. For everyday clothes like shirts, T-shirts, trousers and kurtas. We do not take sarees, suits, silk or heavy work yet.</T>
        </>
      ) : (
        <>
          <T weight="bold">Approximate weight</T>
          <Stepper value={kg} onChange={(v: number) => { begin(); setKg(v); }} min={min} max={60} step={1} />
          <T v="caption" color={colors.muted}>Minimum {kgText(min * 1000)}. We weigh your clothes at your door and bill the actual weight.</T>
        </>
      )}
      {quote ? (
        <Card style={{ gap: space.sm }} testID="pf-quote">
          <Row2 k={`${SERVICE[service]} · ${SPEED[speed]}`} v="" />
          <Row2 k={`${qtyText(quote.service, quote.billable_grams)} × ${rupees(quote.rate)}`} v={rupees(quote.subtotal)} />
          <Row2 k="Pickup and delivery" v="Free" color={colors.success} />
          {quote.discount ? <Row2 k={`Coupon ${quote.coupon}`} v={`− ${rupees(quote.discount)}`} color={colors.success} /> : null}
          {quote.fee ? <Row2 k="Trust & Safety Fee" v={rupees(quote.fee)} /> : null}
          {quote.gst ? <Row2 k="Est. govt. taxes" v={rupees(quote.gst)} /> : null}
          <View style={{ height: 1, backgroundColor: colors.border }} />
          <Row2 k="Estimated total" v={rupees(quote.payable)} bold />
          {best && preview && preview.payable < quote.payable ? (
            <Pressable onPress={() => apply(best.code)} testID="pf-with-offer" style={{ alignSelf: "flex-end", backgroundColor: colors.brandTertiary, borderRadius: radius.md, paddingHorizontal: 12, paddingVertical: 8 }}>
              <T weight="extrabold" color={colors.brandPrimary}>{rupees(preview.payable)} with {best.code}</T>
              <T v="caption" color={colors.muted}>Tap to apply and save {rupees(quote.payable - preview.payable)}</T>
            </Pressable>
          ) : null}
          {quote.fee ? <T v="caption" color={colors.muted}>The Trust & Safety Fee ({rupees(quote.fee)} per order) helps cover identity verification, safety screening, fraud prevention and order protection.</T> : null}
          <T v="caption" color={colors.muted}>{ironing ? "We count your clothes at your door. If there are more or fewer, the total changes with it." : "We weigh your clothes at your door and bill the real weight. If it is more or less, the total changes with it."}</T>
        </Card>
      ) : null}
      <T weight="bold">Coupon code</T>
      <View style={{ flexDirection: "row", gap: space.sm, alignItems: "flex-end" }}>
        <View style={{ flex: 1 }}><Input label={admin ? "Referred by / coupon code" : "Have a code?"} value={code} onChangeText={(v) => { setCode(v.toUpperCase()); if (applied) setApplied(""); }} autoCapitalize="characters" testID="pf-code" /></View>
        {applied ? <Button variant="outline" title="Remove" onPress={() => { setApplied(""); setCode(""); setCodeErr(""); }} testID="pf-code-remove" /> : <Button title="Apply" onPress={() => code.trim() && apply(code)} testID="pf-code-apply" />}
      </View>
      {codeErr ? <T color="#C0392B" testID="pf-code-error">{codeErr}</T> : null}
      {quote?.coupon && applied ? <T weight="bold" color={colors.success} testID="pf-code-ok">{quote.coupon} applied. You save {rupees(quote.discount)}.</T> : null}
      {offers.filter((o) => o.code !== applied).slice(0, 3).map((o) => (
        <Card key={o.code} onPress={o.eligible ? () => apply(o.code) : undefined} testID={`pf-offer-${o.code}`} style={{ gap: 2, opacity: o.eligible ? 1 : 0.65, borderStyle: "dashed", borderWidth: 1.5, borderColor: colors.brandPrimary }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.sm }}>
            <T weight="extrabold" color={colors.brandPrimary}>{o.code}</T>
            {o.eligible ? <T weight="bold" color={colors.brandPrimary}>Tap to apply · save {rupees(o.saving)}</T> : null}
          </View>
          <T>{o.title}</T>
          {o.note ? <T v="caption" color={colors.muted}>{o.note}</T> : null}
          {!o.eligible ? <T v="caption" color={colors.muted}>{o.reason}</T> : null}
        </Card>
      ))}
      <T v="h3">2. Pickup time</T>
      <T weight="bold">Pickup time</T>
      <SlotPicker slots={slots.data || []} value={slot} onChange={setSlot} />
      <T v="h3">3. Your details</T>
      <Input label="Name" value={f.name} onChangeText={set("name")} testID="pf-name" />
      <Input label="Mobile number (10 digits)" value={f.mobile} onChangeText={set("mobile")} keyboardType="phone-pad" maxLength={14} testID="pf-mobile" />
      <Input label="House / flat number" value={f.flat} onChangeText={set("flat")} testID="pf-flat" />
      <Input label="Area and city" value={f.address} onChangeText={set("address")} testID="pf-address" />
      <Input label="Landmark (optional)" value={f.landmark} onChangeText={set("landmark")} testID="pf-landmark" />
      <Input label="Pincode" value={f.pincode} onChangeText={set("pincode")} keyboardType="number-pad" maxLength={6} testID="pf-pincode" />
      <Button variant={pin ? "secondary" : "outline"} icon="map-pin" title={locating ? "Getting location..." : pin ? "Location added. Tap to refresh" : (admin ? "Use my current location (customer's location, if you are there)" : "Use my current location")} onPress={locate} testID="pf-locate" />
      <T v="caption" color={colors.muted}>{pin ? "Your Laundry Pro will open this location in Maps to find you." : "Optional. Helps your Laundry Pro find your door."}</T>
      <Input label="Care notes (optional)" value={f.care_notes} onChangeText={set("care_notes")} testID="pf-notes" />
      {err ? <T color={"#C0392B"} testID="pf-error">{err}</T> : null}
      <Button title={admin ? "Place order" : "Place my order"} onPress={submit} loading={busy} testID="pf-submit" />
    </View>
  );
}
