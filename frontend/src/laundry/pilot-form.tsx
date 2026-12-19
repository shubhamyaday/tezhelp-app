import React, { useEffect, useState } from "react";
import { Pressable, View } from "react-native";

import { api } from "@/src/api";
import { currentFix } from "@/src/utils/location";
import { SERVICE, SPEED, Row2, Stepper, kgText, rupees, usePoll } from "@/src/laundry/kit";
import { SlotPicker } from "@/src/laundry/customer/slotpicker";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Icon, Input, T, toast } from "@/src/ui";

/** The order form used for a pilot order: on the public /order page (no login) and in the admin when taking an order over WhatsApp. */
export function PilotForm({ onDone, admin }: { onDone: (r: any) => void; admin?: boolean }) {
  const { colors } = useTheme();
  const prices = usePoll<any>("/laundry/prices", [], 600);
  const [f, setF] = useState({ name: "", mobile: "", flat: "", address: "", landmark: "", pincode: "", care_notes: "" });
  const [service, setService] = useState("wash_fold");
  const [speed, setSpeed] = useState("next_day");
  const [kg, setKg] = useState(5);
  const [slot, setSlot] = useState<any>(null);
  const [quote, setQuote] = useState<any>(null);
  const [pin, setPin] = useState<{ lat: number; lng: number } | null>(null);
  const [locating, setLocating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const slots = usePoll<any[]>(`/laundry/slots?speed=${speed}`, [speed], 60);
  const rates = usePoll<any>("/laundry/pilot/rates", [], 600);
  const perKg = (sv: string, sp: string) => { const r = rates.data?.per_kg?.[sv]?.[sp]; return r == null ? "" : rupees(r); };
  const min = (prices.data?.min_order_grams?.[service]?.[speed] ?? 5000) / 1000;
  const set = (k: string) => (v: string) => setF({ ...f, [k]: v });
  useEffect(() => { if (kg < min) setKg(min); }, [min]); // eslint-disable-line
  useEffect(() => { if (slots.data && !slots.data.find((s) => slot && s.available !== false && s.date === slot.date && s.start === slot.start)) setSlot(slots.data.find((s) => s.available !== false) || null); }, [slots.data]); // eslint-disable-line
  useEffect(() => {
    let live = true;
    api("/laundry/pilot/quote", { method: "POST", body: { service, speed, est_grams: Math.round(kg * 1000) }, auth: false }).then((q) => live && (setQuote(q), setErr(""))).catch((e) => live && (setQuote(null), setErr(e.message)));
    return () => { live = false; };
  }, [service, speed, kg]);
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
      const body = { ...f, service, speed, est_grams: Math.round(kg * 1000), slot_date: slot.date, slot_start: slot.start, ...(pin || {}) };
      const r = await api(admin ? "/laundry/admin/pilot/orders" : "/laundry/pilot/order", { method: "POST", body, auth: !!admin });
      toast("Order placed"); onDone(r);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <View style={{ gap: space.md }} testID="pilot-form">
      <Input label="Name" value={f.name} onChangeText={set("name")} testID="pf-name" />
      <Input label="Mobile number (10 digits)" value={f.mobile} onChangeText={set("mobile")} keyboardType="phone-pad" maxLength={14} testID="pf-mobile" />
      <Input label="House / flat number" value={f.flat} onChangeText={set("flat")} testID="pf-flat" />
      <Input label="Area and city" value={f.address} onChangeText={set("address")} testID="pf-address" />
      <Input label="Landmark (optional)" value={f.landmark} onChangeText={set("landmark")} testID="pf-landmark" />
      <Button variant={pin ? "secondary" : "outline"} icon="map-pin" title={locating ? "Getting location..." : pin ? "Location added. Tap to refresh" : (admin ? "Use my current location (customer's location, if you are there)" : "Use my current location")} onPress={locate} testID="pf-locate" />
      <T v="caption" color={colors.muted}>{pin ? "Your Laundry Pro will open this location in Maps to find you." : "Optional. Helps your Laundry Pro find your door."}</T>
      <Input label="Pincode" value={f.pincode} onChangeText={set("pincode")} keyboardType="number-pad" maxLength={6} testID="pf-pincode" />
      <T weight="bold">Service</T>
      <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
        {([["wash_fold", "Washed, dried, folded", "washing-machine"], ["wash_iron", "Washed, dried, ironed", "shirt"]] as const).map(([k, sub, ic]) => (
          <Card key={k} testID={`pf-service-${k}`} onPress={() => setService(k)} style={{ flex: 1, minWidth: 150, gap: 6, borderColor: service === k ? colors.brandPrimary : colors.border, borderWidth: service === k ? 2 : 1, backgroundColor: service === k ? colors.brandTertiary : colors.surfaceSecondary }}>
            <Icon name={ic as any} size={28} color={colors.brandPrimary} />
            <T v="h3">{SERVICE[k]}</T>
            <T color={colors.muted}>{sub}</T>
            <T weight="extrabold" style={{ fontSize: 18 }}>{perKg(k, speed)}<T color={colors.muted}> /kg incl. GST</T></T>
          </Card>
        ))}
      </View>
      <View style={{ flexDirection: "row", backgroundColor: colors.brandTertiary, borderRadius: radius.md, padding: 4 }}>
        {(["next_day", "express"] as const).map((sp) => (
          <Pressable key={sp} testID={`pf-speed-${sp}`} onPress={() => setSpeed(sp)} style={{ flex: 1, minHeight: 56, borderRadius: radius.md - 2, alignItems: "center", justifyContent: "center", backgroundColor: speed === sp ? colors.surfaceSecondary : "transparent" }}>
            <T weight="bold" color={speed === sp ? colors.brandPrimary : colors.muted}>{sp === "next_day" ? "Next-day" : "Express"} · {perKg(service, sp)}/kg</T>
            <T v="caption" color={colors.muted}>{sp === "next_day" ? "Back by 8 pm next day" : "Back by 9 pm today"}</T>
          </Pressable>
        ))}
      </View>
      <T weight="bold">Approximate weight</T>
      <Stepper value={kg} onChange={setKg} min={min} max={60} step={1} />
      <T v="caption" color={colors.muted}>Minimum {kgText(min * 1000)}. We weigh your clothes at your door and bill the actual weight.</T>
      <T weight="bold">Pickup time</T>
      <SlotPicker slots={slots.data || []} value={slot} onChange={setSlot} />
      <Input label="Care notes (optional)" value={f.care_notes} onChangeText={set("care_notes")} testID="pf-notes" />
      {quote ? (
        <Card style={{ gap: space.sm }} testID="pf-quote">
          <Row2 k={`${SERVICE[service]} · ${SPEED[speed]}`} v="" />
          <Row2 k={`${kgText(quote.billable_grams)} × ${rupees(quote.rate)}`} v={rupees(quote.subtotal)} />
          <Row2 k="Pickup and delivery" v="Free" color={colors.success} />
          {quote.fee ? <Row2 k="Trust & Safety Fee" v={rupees(quote.fee)} /> : null}
          {quote.gst ? <Row2 k="Est. govt. taxes" v={rupees(quote.gst)} /> : null}
          <View style={{ height: 1, backgroundColor: colors.border }} />
          <Row2 k="Estimated total" v={rupees(quote.payable)} bold />
          {quote.fee ? <T v="caption" color={colors.muted}>The Trust & Safety Fee ({rupees(quote.fee)} per order) helps cover identity verification, safety screening, fraud prevention and order protection.</T> : null}
          <T v="caption" color={colors.muted}>We weigh your clothes at your door and bill the real weight. If it is more or less, the total changes with it.</T>
        </Card>
      ) : null}
      {err ? <T color={"#C0392B"} testID="pf-error">{err}</T> : null}
      <Button title={admin ? "Place order" : "Place my order"} onPress={submit} loading={busy} testID="pf-submit" />
    </View>
  );
}
