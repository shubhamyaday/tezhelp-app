import React, { useEffect, useMemo, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { useRouter } from "expo-router";

import { api } from "@/src/api";
import { track } from "@/src/analytics";
import { useT } from "@/src/i18n";
import { addMoney } from "@/src/laundry/wallet";
import { OptionGrid, Row2, SERVICE, SPEED, Stepper, TAX_EXPLAINER, TaxRow, kgText, rupees, usePoll } from "@/src/laundry/kit";
import { radius, space, useTheme } from "@/src/theme";
import { AddressFields, Addr, addrOk, emptyAddr } from "@/src/laundry/address";
import { Button, Card, Chip, Empty, ErrorView, Icon, Input, Loading, T, toast } from "@/src/ui";

type Me = { pincode: string; flat: string; address: string; landmark: string; lat: number | null; serviceable: boolean; credits: number; referral_code: string };

/** Step 1: pincode. If a Pro works there, ask for the full address and an exact map pin. If not, offer the waitlist. */
function Setup({ onDone, name }: { onDone: () => void; name?: string }) {
  const { colors } = useTheme();
  const { t } = useT();
  const [addr, setAddr] = useState<Addr>(emptyAddr);
  const [pin, setPin] = useState("");
  const [state, setState] = useState<"ask" | "ok" | "no" | "joined">("ask");
  const [ref, setRef] = useState("");
  const [busy, setBusy] = useState(false);
  const check = async () => {
    setBusy(true);
    try {
      const r = await api(`/laundry/availability?pincode=${pin}&src=booking`, { auth: false });
      if (r.serviceable) { setAddr({ ...addr, pincode: pin }); setState("ok"); } else setState("no");
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const join = async () => {
    setBusy(true);
    try { await api("/laundry/waitlist", { body: { pincode: pin } }); setState("joined"); track("generate_lead", { pincode: pin }); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const save = async () => {
    setBusy(true);
    try { await api("/laundry/me", { method: "PUT", body: { ...addr, referral_code: ref || null } }); onDone(); } catch (e: any) {
      if (e.message === "NOT_SERVICEABLE") { setState("no"); } else toast(e.message, "error");
    } finally { setBusy(false); }
  };
  if (state === "no" || state === "joined") {
    return (
      <View style={{ gap: space.lg }}>
        <Icon name="map-pinned" size={40} color={colors.brandPrimary} />
        <T v="h1">{state === "joined" ? t("You are on the list") : t("We are not in {pin} yet", { pin })}</T>
        <T color={colors.muted}>{state === "joined" ? t("We will message you the moment a Laundry Pro starts in {pin}.", { pin }) : t("No Laundry Pro works in your pincode yet. Join the waitlist and we will tell you as soon as one does.")}</T>
        {state === "no" ? <Button testID="join-waitlist" title={t("Add me to the waitlist")} loading={busy} onPress={join} /> : null}
        <Button variant="outline" title={t("Try another pincode")} onPress={() => { setState("ask"); setPin(""); }} testID="try-another" />
      </View>
    );
  }
  if (state === "ok") {
    return (
      <View style={{ gap: space.lg }}>
        <View style={{ gap: 4 }}>
          <T v="h1">{t("Great, we serve {pin}", { pin })}</T>
          <T color={colors.muted}>{t("Add your full address and pin it on the map. Your Laundry Pro uses this to find you.")}</T>
        </View>
        <AddressFields value={addr} onChange={setAddr} lockPincode />
        <Input label={t("Referral code (if a friend gave you one)")} value={ref} onChangeText={(v) => setRef(v.toUpperCase())} autoCapitalize="characters" testID="setup-ref" />
        <Button title={t("Save address")} loading={busy} disabled={!addrOk(addr)} onPress={save} testID="setup-save" />
        <Button variant="ghost" title={t("Change pincode")} onPress={() => setState("ask")} />
      </View>
    );
  }
  return (
    <View style={{ gap: space.lg }}>
      <View style={{ gap: 4 }}>
        <T v="h1">{t("Where should we pick up?")}</T>
        <T color={colors.muted}>{t("Enter your pincode and we will check if a Laundry Pro works in your area.")}</T>
      </View>
      <Input label={t("Pincode")} value={pin} onChangeText={(v) => setPin(v.replace(/\D/g, "").slice(0, 6))} keyboardType="number-pad" placeholder="122002" testID="setup-pincode" />
      <Button title={t("Check my area")} loading={busy} disabled={!/^[1-9]\d{5}$/.test(pin)} onPress={check} testID="setup-check" />
    </View>
  );
}

function ServiceCard({ id, on, onPress, price, sub }: { id: string; on: boolean; onPress: () => void; price: number; sub: string }) {
  const { colors } = useTheme();
  return (
    <Card testID={`service-${id}`} onPress={onPress} style={{ flex: 1, minWidth: 150, gap: 6, borderColor: on ? colors.brandPrimary : colors.border, borderWidth: on ? 2 : 1, backgroundColor: on ? colors.brandTertiary : colors.surfaceSecondary }}>
      <Icon name={id === "wash_iron" ? "shirt" : "washing-machine"} size={28} color={colors.brandPrimary} />
      <T v="h3">{SERVICE[id]}</T>
      <T color={colors.muted}>{sub}</T>
      <T weight="extrabold" style={{ fontSize: 18 }}>{rupees(price)}<T color={colors.muted}> /kg</T></T>
    </Card>
  );
}

export function BookTab({ tick, onWallet }: { tick: number; onWallet?: () => void }) {
  const { colors } = useTheme();
  const { t } = useT();
  const router = useRouter();
  const [meKey, setMeKey] = useState(0);
  const [changing, setChanging] = useState(false);
  const me = usePoll<Me>("/laundry/me", [meKey, tick], 600);
  const prices = usePoll<any>("/laundry/prices", [], 600);
  const [service, setService] = useState("wash_fold");
  const [speed, setSpeed] = useState("next_day");
  const [kg, setKg] = useState(5);
  const [slot, setSlot] = useState<any>(null);
  const slots = usePoll<any[]>(`/laundry/slots?speed=${speed}`, [speed, tick], 60);
  const [quote, setQuote] = useState<any>(null);
  const [step, setStep] = useState<"pick" | "pay">("pick");
  const [notes, setNotes] = useState("");
  const [code, setCode] = useState("");          // what is typed in the box
  const [applied, setApplied] = useState("");     // the code the price is worked out with, only after Apply
  const [codeMsg, setCodeMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [checking, setChecking] = useState(false);
  const [offers, setOffers] = useState<any[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => { if (slots.data && !slots.data.find((s) => slot && s.available !== false && s.date === slot.date && s.start === slot.start)) setSlot(slots.data.find((s) => s.available !== false) || null); }, [slots.data]); // eslint-disable-line
  useEffect(() => {
    let off = false;
    api("/laundry/quote", { body: { service, speed, est_grams: Math.round(kg * 1000), code: applied } }).then((q) => { if (!off) { setQuote(q); setErr(""); } }).catch((e) => {
      if (off) return;
      if (applied) { setApplied(""); setCodeMsg({ ok: false, text: e.message }); return; }       // the order changed so the code no longer fits (for example the minimum): drop it, say why, price without it
      setQuote(null); setErr(e.message);
    });
    return () => { off = true; };
  }, [service, speed, kg, applied, me.data?.credits, step]);
  useEffect(() => {
    if (step !== "pay") return;
    let off = false;
    api("/laundry/coupons/available", { body: { service, speed, est_grams: Math.round(kg * 1000) } }).then((r) => { if (!off) setOffers(r || []); }).catch(() => { if (!off) setOffers([]); });
    return () => { off = true; };
  }, [service, speed, kg, step, applied]);
  const applyCode = async (given?: string) => {
    const c = (given ?? code).trim().toUpperCase();
    if (!c) return;
    setChecking(true); setCodeMsg(null);
    try {
      const q = await api("/laundry/quote", { body: { service, speed, est_grams: Math.round(kg * 1000), code: c } });
      setApplied(c); setCode(c); setQuote(q); setErr("");
      setCodeMsg({ ok: true, text: q.discount ? t("{code} applied. You save {amt}.", { code: c, amt: rupees(q.discount) }) : t("{code} applied.", { code: c }) });
      track("coupon_applied", { coupon: c });
    } catch (e: any) { setCodeMsg({ ok: false, text: e.message }); }
    setChecking(false);
  };
  const removeCode = () => { setApplied(""); setCode(""); setCodeMsg(null); };

  if (me.loading || prices.loading) return <Loading />;
  if (me.error && !me.data) return <ErrorView message={me.error} onRetry={me.reload} />;
  if (changing || !me.data?.pincode || me.data.lat == null) return <Setup onDone={() => { setChanging(false); setMeKey((k) => k + 1); }} />;
  if (!me.data.serviceable) return (
    <View style={{ gap: space.lg }}>
      <T v="h1">{t("No Laundry Pro in {pin} right now", { pin: me.data.pincode })}</T>
      <T color={colors.muted}>{t("Our Pro in your area is not available at the moment. Join the waitlist and we will tell you when one is.")}</T>
      <Button title={t("Add me to the waitlist")} onPress={async () => { try { await api("/laundry/waitlist", { body: { pincode: me.data!.pincode } }); toast(t("You are on the list")); } catch (e: any) { toast(e.message, "error"); } }} />
      <Button variant="outline" title={t("Change address")} onPress={() => setChanging(true)} />
    </View>
  );
  const pr = prices.data?.prices;

  const sameAsLast = async () => {
    const l = await api("/laundry/orders/last").catch(() => null);
    if (!l) return toast(t("No earlier order yet"), "error");
    setService(l.service); setSpeed(l.speed); setKg(Math.max(5, l.est_grams / 1000)); setNotes(l.care_notes || "");
  };
  const pay = async () => {
    if (!slot) return;
    setBusy(true);
    try {
      if (quote && quote.shortfall > 0) {                      // short of money: add exactly what is missing, then book
        const b = await addMoney(quote.shortfall, "order");
        if (b == null) return;
        await me.reload();
      }
      const o = await api("/laundry/orders", { body: { service, speed, est_grams: Math.round(kg * 1000), slot_date: slot.date, slot_start: slot.start, care_notes: notes, code: applied } });
      track("purchase", { transaction_id: o.id, value: Math.round((o.paid ?? o.quote?.payable ?? quote?.payable ?? 0) / 100), currency: "INR", items: [{ item_id: service, item_name: SERVICE[service], quantity: 1 }] });
      toast(t("Booked! Finding your Laundry Pro."));
      setStep("pick"); setCode(""); setNotes("");
      router.push(`/orders/${o.id}` as any);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  if (step === "pay") {
    return (
      <View style={{ gap: space.lg }}>
        <T v="h1">{t("Almost done")}</T>
        <Input label={t("Care notes (optional)")} value={notes} onChangeText={setNotes} multiline placeholder={t("Delicate shirt, no bleach...")} testID="care-notes" />
        <View style={{ gap: space.sm }}>
          <Input label={t("Coupon code")} value={code} onChangeText={(v) => { setCode(v.toUpperCase()); setCodeMsg(null); }} autoCapitalize="characters" editable={!applied} testID="coupon" placeholder="FIRSTWASH" />
          {applied ? (
            <Button small variant="light" title={t("Remove coupon")} onPress={removeCode} testID="coupon-remove" />
          ) : code.trim() ? (
            <Button small title={t("Apply")} loading={checking} onPress={() => applyCode()} testID="coupon-apply" />
          ) : null}
          {codeMsg ? <T v="small" color={codeMsg.ok ? colors.success : colors.error} testID={codeMsg.ok ? "coupon-ok" : "coupon-error"}>{codeMsg.text}</T> : null}
          {!applied && offers.length ? (
            <View style={{ gap: space.sm }} testID="coupon-offers">
              <T v="label" color={colors.muted}>{t("Offers for you")}</T>
              {offers.map((o) => (
                <Pressable key={o.code} testID={`offer-${o.code}`} accessibilityRole="button" disabled={!o.eligible || checking} onPress={() => applyCode(o.code)} style={{ opacity: o.eligible ? 1 : 0.6 }}>
                  <Card style={{ gap: 2, borderColor: o.eligible ? colors.success : colors.border, borderWidth: 1.5, borderStyle: "dashed" }}>
                    <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.sm }}>
                      <T weight="extrabold" style={{ letterSpacing: 1 }}>{o.code}</T>
                      {o.eligible ? <T weight="bold" color={colors.brandPrimary}>{t("Tap to apply")}</T> : null}
                    </View>
                    <T>{o.title}</T>
                    {o.eligible ? <T v="caption" color={colors.success}>{t("You save {amt} on this order", { amt: rupees(o.saving) })}</T> : <T v="caption" color={colors.muted}>{o.reason}</T>}
                  </Card>
                </Pressable>
              ))}
            </View>
          ) : null}
        </View>
        {err ? <T color={colors.error} testID="book-error">{err}</T> : null}
        {quote ? (
          <Card style={{ gap: space.sm }}>
            <Row2 k={`${SERVICE[service]} · ${SPEED[speed]}`} v="" />
            <Row2 k={`${kgText(quote.billable_grams)} × ${rupees(quote.rate)}`} v={rupees(quote.subtotal)} />
            <Row2 k={t("Pickup and delivery")} v={t("Free")} color={colors.success} />
            {quote.discount ? <Row2 k={`${t("Coupon")} ${quote.coupon}`} v={`− ${rupees(quote.discount)}`} color={colors.success} /> : null}
            {quote.fee ? <Row2 k={t("Trust & Safety Fee")} v={rupees(quote.fee)} /> : null}
            {quote.gst ? <TaxRow amount={rupees(quote.gst)} label={t("Est. govt. taxes")} title={t("About taxes")} body={t(TAX_EXPLAINER)} /> : null}
            <View style={{ height: 1, backgroundColor: colors.border }} />
            <Row2 k={t("Estimated total")} v={rupees(quote.payable)} bold />
            {quote.fee ? <T v="caption" color={colors.muted}>{t("The Trust & Safety Fee helps cover identity verification, safety screening, fraud prevention and order protection. It is refunded if you cancel.")}</T> : null}
            <Row2 k={t("Wallet balance")} v={rupees(quote.wallet)} />
            {quote.shortfall > 0 ? <Row2 k={t("To add now")} v={rupees(quote.shortfall)} bold /> : null}
            <T v="caption" color={colors.muted}>{t("We weigh your clothes and settle the real amount. If it is less, the difference goes back to your wallet. If it is more, we ask you to pay the extra before delivery.")}</T>
          </Card>
        ) : null}
        <Button testID="pay-button" title={quote && quote.shortfall > 0 ? `${t("Add")} ${rupees(Math.ceil(quote.shortfall / 100) * 100)} ${t("and book")}` : `${t("Book and pay")} ${quote ? rupees(quote.payable) : ""}`} loading={busy} onPress={pay} />
        <Button variant="ghost" title={t("Back")} onPress={() => setStep("pick")} />
      </View>
    );
  }

  return (
    <View style={{ gap: space.lg }}>
      <Card style={{ padding: 0, overflow: "hidden" }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.md, padding: space.md }}>
          <View style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center" }}><Icon name="map-pin" size={20} color={colors.brandPrimary} /></View>
          <View style={{ flex: 1 }}>
            <T v="caption" color={colors.muted}>{t("Pickup and delivery address")}</T>
            <T weight="bold" numberOfLines={2}>{me.data.flat}, {me.data.address}</T>
            <T v="caption" color={colors.muted}>{t("Pincode")} {me.data.pincode}</T>
          </View>
          <Pressable testID="change-address" accessibilityLabel={t("Change address")} onPress={() => setChanging(true)} style={{ width: 40, height: 40, borderRadius: 20, borderWidth: 1.5, borderColor: colors.border, alignItems: "center", justifyContent: "center" }}>
            <Icon name="pencil" size={18} color={colors.brandPrimary} />
          </Pressable>
        </View>
        <View style={{ height: 1, backgroundColor: colors.border }} />
        <Pressable testID="wallet-chip" onPress={onWallet} style={{ flexDirection: "row", alignItems: "center", gap: space.md, padding: space.md, backgroundColor: colors.brandTertiary }}>
          <Icon name="wallet" size={20} color={colors.success} />
          <T color={colors.muted} style={{ flex: 1 }}>{t("Wallet balance")}</T>
          <T weight="extrabold" color={colors.success} style={{ fontSize: 18 }}>{rupees(me.data.credits)}</T>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: space.md, height: 30, borderRadius: 15, backgroundColor: colors.brandPrimary }}>
            <Icon name="plus" size={14} color="#fff" /><T weight="bold" color="#fff" style={{ fontSize: 13 }}>{t("Add")}</T>
          </View>
        </Pressable>
      </Card>
      <Pressable testID="same-as-last" onPress={sameAsLast} style={{ minHeight: 48, flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <Icon name="rotate-ccw" size={18} color={colors.brandPrimary} /><T weight="bold" color={colors.brandPrimary}>{t("Same as last time")}</T>
      </Pressable>
      <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
        <ServiceCard id="wash_fold" on={service === "wash_fold"} onPress={() => setService("wash_fold")} price={pr?.wash_fold[speed].customer ?? 0} sub={t("Washed, dried, folded")} />
        <ServiceCard id="wash_iron" on={service === "wash_iron"} onPress={() => setService("wash_iron")} price={pr?.wash_iron[speed].customer ?? 0} sub={t("Washed, dried, ironed")} />
      </View>
      <View style={{ flexDirection: "row", backgroundColor: colors.brandTertiary, borderRadius: radius.md, padding: 4 }}>
        {(["next_day", "express"] as const).map((s) => (
          <Pressable key={s} testID={`speed-${s}`} onPress={() => setSpeed(s)} style={{ flex: 1, minHeight: 48, borderRadius: radius.md - 2, alignItems: "center", justifyContent: "center", backgroundColor: speed === s ? colors.surfaceSecondary : "transparent" }}>
            <T weight="bold" color={speed === s ? colors.brandPrimary : colors.muted}>{s === "next_day" ? t("Next-day") : t("Express")}</T>
            <T v="caption" color={colors.muted}>{s === "next_day" ? t("Back by 8 pm next day") : t("Back by 9 pm today")}</T>
          </Pressable>
        ))}
      </View>
      <View style={{ gap: space.sm }}>
        <T v="label" color={colors.onSurfaceTertiary}>{t("How much laundry? (dry weight)")}</T>
        <Card><Stepper value={kg} onChange={setKg} min={5} max={30} step={0.5} /></Card>
        <T v="caption" color={colors.muted}>{t("A rough guess is fine. We weigh it and charge the real weight. Minimum 5 kg.")}</T>
      </View>
      <View style={{ gap: space.sm }}>
        <T v="label" color={colors.onSurfaceTertiary}>{t("Pickup time")}</T>
        {slots.data && !slots.data.length ? <Card tone="sage"><T>{speed === "express" ? t("Express booking closed for today (11 am cut-off). Try next-day.") : t("No pickup slots left right now.")}</T></Card> : null}
        {(() => {
          const byDate: Record<string, any[]> = {};
          for (const x of slots.data || []) (byDate[x.date] = byDate[x.date] || []).push(x);
          const dates = Object.keys(byDate).sort();
          if (!dates.length) return null;
          const day = slot && byDate[slot.date] ? slot.date : dates[0];
          const word = (d: string, i: number) => { const g = Math.round((new Date(d + "T12:00:00").getTime() - new Date(dates[0] + "T12:00:00").getTime()) / 86400000); return g === 0 && byDate[d][0].label.startsWith("Today") ? t("Today") : byDate[d][0].label.startsWith("Tomorrow") ? t("Tomorrow") : new Date(d + "T12:00:00").toLocaleDateString("en-IN", { weekday: "short" }); };
          const list = byDate[day];
          return (
            <View style={{ gap: space.sm }}>
              <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm, paddingVertical: 2 }} testID="date-strip">
                {dates.map((d, i) => {
                  const on = d === day, dt = new Date(d + "T12:00:00");
                  return (
                    <Pressable key={d} testID={`date-${d}`} accessibilityRole="button" onPress={() => setSlot(byDate[d].find((x) => slot && x.start === slot.start && x.available !== false) || byDate[d].find((x) => x.available !== false) || null)}
                      style={{ minWidth: 72, alignItems: "center", paddingVertical: 10, paddingHorizontal: 12, borderRadius: radius.lg, borderWidth: 1.5, borderColor: on ? colors.brandPrimary : colors.border, backgroundColor: on ? colors.brandPrimary : colors.surface }}>
                      <T v="caption" weight="bold" color={on ? "#fff" : colors.muted}>{word(d, i)}</T>
                      <T weight="extrabold" color={on ? "#fff" : undefined} style={{ fontSize: 20, lineHeight: 24 }}>{dt.getDate()}</T>
                      <T v="caption" color={on ? "#fff" : colors.muted}>{dt.toLocaleDateString("en-IN", { month: "short" })}</T>
                    </Pressable>
                  );
                })}
              </ScrollView>
              <View style={{ flexDirection: "row", alignItems: "baseline", gap: space.sm }}>
                <T weight="extrabold">{word(day, 0)}</T>
                <T v="caption" color={colors.muted}>{new Date(day + "T12:00:00").toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" })}</T>
              </View>
              <OptionGrid cols={2} value={slot ? slot.date + slot.start : null} onSelect={(k) => setSlot(list.find((x) => x.date + x.start === k))}
                items={list.map((x) => { const h = parseInt(x.start, 10); return { key: x.date + x.start, disabled: x.available === false, label: `${x.start} – ${x.end}`, sub: x.available === false ? t("Not available") : h < 12 ? t("Morning") : h < 16 ? t("Afternoon") : t("Evening"), testID: `slot-${x.date}-${x.start}` }; })} />
              {dates.length > 2 ? <T v="caption" color={colors.muted}>{t("You can book up to 15 days ahead. A Pro is lined up closer to your pickup day.")}</T> : null}
            </View>
          );
        })()}
      </View>
      <Card tone="sage" style={{ gap: 6 }}>
        <Row2 k={t("Estimated price")} v={quote ? rupees(quote.payable) : "…"} bold />
        
        <T v="caption" color={colors.muted}>{t("No leather, shoes, carpets or dry-clean-only clothes.")}</T>
      </Card>
      {err ? <T color={colors.error}>{err}</T> : null}
      <Button testID="book-continue" title={t("Continue")} disabled={!slot || !quote} onPress={() => { track("begin_checkout", { value: Math.round((quote?.payable ?? 0) / 100), currency: "INR" }); setStep("pay"); }} />
    </View>
  );
}
