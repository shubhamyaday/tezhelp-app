import React, { useEffect, useRef, useState } from "react";
import { Pressable, View } from "react-native";

import { api } from "@/src/api";
import { attribution, track } from "@/src/analytics";
import { currentFix } from "@/src/utils/location";
import { PIECE_GRAMS, SERVICE, SPEED, Row2, isPiece, kgText, qtyText, rupees, speedsOf, usePoll } from "@/src/laundry/kit";
import { WeighNote } from "@/src/laundry/weigh-note";
import { SlotPicker } from "@/src/laundry/customer/slotpicker";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Icon, Input, T, toast } from "@/src/ui";

/** The order form used for a pilot order: on the public /order page (no login) and in the admin when taking an order over WhatsApp. */
export function PilotForm({ onDone, admin, initialCode, account }: { onDone: (r: any) => void; admin?: boolean; initialCode?: string; account?: { name?: string; mobile?: string; flat?: string; address?: string; landmark?: string; pincode?: string } }) {
  const { colors } = useTheme();
  const prices = usePoll<any>("/laundry/prices", [], 600);
  const [f, setF] = useState({ name: account?.name || "", mobile: (account?.mobile || "").replace(/^\+91/, ""), flat: account?.flat || "", address: account?.address || "", landmark: account?.landmark || "", pincode: account?.pincode || "", care_notes: "" });
  const [services, setServices] = useState<string[]>(["wash_fold"]);     // one or more; no weight is asked, the Pro weighs at the door
  const [speed, setSpeed] = useState("next_day");
  const service = services[0];
  const ironing = services.every((x) => isPiece(x));
  const speedList = ["next_day", "express", "tez"].filter((sp) => services.every((x) => speedsOf(x).includes(sp)));
  const [slot, setSlot] = useState<any>(null);
  const [quote, setQuote] = useState<any>(null);
  const [pin, setPin] = useState<{ lat: number; lng: number } | null>(null);
  const [locating, setLocating] = useState(false);
  const [code, setCode] = useState("");
  const [applied, setApplied] = useState("");
  const [codeErr, setCodeErr] = useState("");
  const [offers, setOffers] = useState<any[]>([]);
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState(1);
  const [err, setErr] = useState("");
  const slots = usePoll<any[]>(`/laundry/slots?speed=${speed}`, [speed], 60);
  const rates = usePoll<any>("/laundry/pilot/rates", [], 600);
  const price = (sv: string, sp: string) => { const r = isPiece(sv) ? rates.data?.per_piece?.[sp] : rates.data?.per_kg?.[sv]?.[sp === "tez" ? "next_day" : sp]; return r == null ? "" : rupees(r); };
  const unit = (sv: string) => (isPiece(sv) ? "/piece" : "/kg");
  const minText = (sv: string) => { const g = prices.data?.min_order_grams?.[sv]?.[speed]; return qtyText(sv, g ?? (isPiece(sv) ? 15 * PIECE_GRAMS : 5000)); };
  const choose = (sv: string) => {
    begin();
    const next = services.includes(sv) ? services.filter((x) => x !== sv) : [...services, sv];
    if (!next.length) return;
    setServices(next);
    if (!["next_day", "express", "tez"].filter((sp) => next.every((x) => speedsOf(x).includes(sp))).includes(speed)) setSpeed("next_day");
  };
  const started = useRef(false);
  const begin = () => {                                           // once, on the first thing the visitor changes
    if (started.current || admin) return;
    started.current = true;
    track("begin_checkout", { value: Math.round((quote?.payable || 0) / 100), currency: "INR" });
  };
  const set = (k: string) => (v: string) => { if (v) begin(); setF({ ...f, [k]: v }); };
  useEffect(() => { if (slots.data && !slots.data.find((s) => slot && s.available !== false && s.date === slot.date && s.start === slot.start)) setSlot(slots.data.find((s) => s.available !== false) || null); }, [slots.data]); // eslint-disable-line
  const mobile = f.mobile.replace(/\D/g, "").slice(-10);
  const body = { services, speed, code: applied, mobile: mobile.length === 10 ? mobile : "" };
  useEffect(() => {
    let live = true;
    api("/laundry/pilot/quote", { method: "POST", body, auth: false }).then((q) => {
      if (!live) return;
      setQuote(q); setErr("");
      if (q.coupon_error) { setCodeErr(q.coupon_error); setApplied(""); } else if (applied) setCodeErr("");
    }).catch((e) => live && (setQuote(null), setErr(e.message)));
    return () => { live = false; };
  }, [services.join(), speed, applied, mobile]); // eslint-disable-line
  useEffect(() => {
    let live = true;
    api("/laundry/pilot/coupons", { method: "POST", body: { ...body, code: "" }, auth: false }).then((r) => live && setOffers(r)).catch(() => live && setOffers([]));
    return () => { live = false; };
  }, [services.join(), speed, mobile]); // eslint-disable-line
  const best = applied ? null : offers.find((o) => o.eligible);       // the offer that saves the most, shown beside the total before anyone taps it
  const [preview, setPreview] = useState<any>(null);
  useEffect(() => {
    let live = true;
    if (!best) { setPreview(null); return; }
    api("/laundry/pilot/quote", { method: "POST", body: { ...body, code: best.code }, auth: false }).then((q) => live && setPreview(q.coupon ? q : null)).catch(() => live && setPreview(null));
    return () => { live = false; };
  }, [best?.code, services.join(), speed, mobile]); // eslint-disable-line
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
      const body = { ...f, services, speed, slot_date: slot.date, slot_start: slot.start, code: applied, attribution: admin ? {} : attribution(), ...(pin || {}) };
      const r = await api(admin ? "/laundry/admin/pilot/orders" : "/laundry/pilot/order", { method: "POST", body, auth: !!admin || !!account });
      toast("Order placed");
      if (!admin) track("purchase", { transaction_id: r.id, value: Math.round(r.payable / 100), currency: "INR", new_customer: !!r.new_customer, ...(quote?.coupon ? { coupon: quote.coupon } : {}), items: services.map((sv) => ({ item_id: sv, item_name: SERVICE[sv], quantity: 1 })) });   // once, only for orders customers place themselves
      onDone(r);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <View style={{ gap: space.md }} testID="pilot-form">
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }} testID="pf-steps">
        {[["1", "Service and time"], ["2", "Address and confirm"]].map(([n, label]) => {
          const on = step === Number(n), done = step > Number(n);
          return (
            <Pressable key={n} disabled={!done} onPress={() => setStep(Number(n))} style={{ flex: 1, gap: 6 }}>
              <View style={{ height: 5, borderRadius: 3, backgroundColor: on || done ? colors.brandPrimary : colors.border }} />
              <T v="caption" weight={on ? "bold" : "regular"} color={on ? colors.brandPrimary : colors.muted}>{`${n}. ${label}`}</T>
            </Pressable>
          );
        })}
      </View>
      {step === 1 ? (
        <>
      <T v="h3">What should we do?</T>
      <View style={{ gap: space.sm }} testID="pf-services">
        {([["wash_fold", "Washed, dried, folded", "washing-machine"], ["wash_iron", "Washed, dried, ironed", "shirt"], ["iron_piece", "Your clean clothes, ironed. Paid by the piece", "shirt"]] as const).map(([k, sub, ic]) => {
          const on = services.includes(k);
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
        {speedList.map((sp) => (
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
      <WeighNote testID="pf-weigh-note" services={services} minText={minText} />
      <T v="h3">When should we pick up?</T>
      <SlotPicker slots={slots.data || []} value={slot} onChange={setSlot} />
      {quote ? <Row2 k="Minimum bill (before weighing)" v={rupees(quote.payable)} bold /> : null}
      {err ? <T color={"#C0392B"} testID="pf-error">{err}</T> : null}
      <Button title="Continue" testID="pf-next" disabled={!slot || !quote} onPress={() => { begin(); setErr(""); setStep(2); }} />
        </>
      ) : (
        <>
      <T v="h3">Where should we pick up?</T>
      <Input label="Name" value={f.name} onChangeText={set("name")} testID="pf-name" />
      <Input label="Mobile number (10 digits)" value={f.mobile} onChangeText={set("mobile")} keyboardType="phone-pad" maxLength={14} testID="pf-mobile" />
      <Input label="House / flat number" value={f.flat} onChangeText={set("flat")} testID="pf-flat" />
      <Input label="Area and city" value={f.address} onChangeText={set("address")} testID="pf-address" />
      <Input label="Landmark (optional)" value={f.landmark} onChangeText={set("landmark")} testID="pf-landmark" />
      <Input label="Pincode" value={f.pincode} onChangeText={set("pincode")} keyboardType="number-pad" maxLength={6} testID="pf-pincode" />
      <Button variant={pin ? "secondary" : "outline"} icon="map-pin" title={locating ? "Getting location..." : pin ? "Location added. Tap to refresh" : (admin ? "Use my current location (customer's location, if you are there)" : "Use my current location")} onPress={locate} testID="pf-locate" />
      <T v="caption" color={colors.muted}>{pin ? "Your Laundry Pro will open this location in Maps to find you." : "Optional. Helps your Laundry Pro find your door."}</T>
      <Input label="Care notes (optional)" value={f.care_notes} onChangeText={set("care_notes")} testID="pf-notes" />
      {quote ? (
        <Card style={{ gap: space.sm }} testID="pf-quote">
          <Row2 k={`${services.map((sv) => SERVICE[sv]).join(" + ")} · ${SPEED[speed]}`} v="" />
          {(quote.lines || []).filter((l: any) => l.subtotal).map((l: any) => <Row2 key={l.service} k={`${SERVICE[l.service]}: minimum ${qtyText(l.service, l.billable_grams)} × ${rupees(l.rate)}`} v={rupees(l.subtotal)} />)}
          <Row2 k="Pickup and delivery" v="Free" color={colors.success} />
          {quote.discount ? <Row2 k={`Coupon ${quote.coupon}`} v={`− ${rupees(quote.discount)}`} color={colors.success} /> : null}
          {quote.fee ? <Row2 k="Trust & Safety Fee" v={rupees(quote.fee)} /> : null}
          {quote.gst ? <Row2 k="Est. govt. taxes" v={rupees(quote.gst)} /> : null}
          <View style={{ height: 1, backgroundColor: colors.border }} />
          <Row2 k="Minimum bill (before weighing)" v={rupees(quote.payable)} bold />
          {best && preview && preview.payable < quote.payable ? (
            <Pressable onPress={() => apply(best.code)} testID="pf-with-offer" style={{ alignSelf: "flex-end", backgroundColor: colors.brandTertiary, borderRadius: radius.md, paddingHorizontal: 12, paddingVertical: 8 }}>
              <T weight="extrabold" color={colors.brandPrimary}>{rupees(preview.payable)} with {best.code}</T>
              <T v="caption" color={colors.muted}>Tap to apply and save {rupees(quote.payable - preview.payable)}</T>
            </Pressable>
          ) : null}
          {quote.fee ? <T v="caption" color={colors.muted}>The Trust & Safety Fee ({rupees(quote.fee)} per order) helps cover identity verification, safety screening, fraud prevention and order protection.</T> : null}
          <T v="caption" color={colors.muted}>We weigh at your door and bill the real weight, never less than the minimum load. The total changes with it.</T>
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
      {err ? <T color={"#C0392B"} testID="pf-error">{err}</T> : null}
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <Button variant="outline" title="Back" onPress={() => { setErr(""); setStep(1); }} testID="pf-back" style={{ flex: 1 }} />
        <Button title={admin ? "Place order" : "Place my order"} onPress={submit} loading={busy} testID="pf-submit" style={{ flex: 2 }} />
      </View>
        </>
      )}
    </View>
  );
}
