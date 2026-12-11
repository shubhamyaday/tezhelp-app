import React, { useEffect, useMemo, useState } from "react";
import { Pressable, View } from "react-native";
import { useRouter } from "expo-router";

import { api } from "@/src/api";
import { useT } from "@/src/i18n";
import { Row2, SERVICE, SPEED, Stepper, kgText, rupees, usePoll } from "@/src/laundry/kit";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Chip, Empty, ErrorView, Icon, Input, Loading, T, toast } from "@/src/ui";

type Me = { complex_id: string; tower: string; flat: string; complex?: { name: string; towers: string[] } | null; credits: number; referral_code: string };

/** Society, tower, flat: three fields, asked once. */
function Setup({ onDone }: { onDone: () => void }) {
  const { colors } = useTheme();
  const { t } = useT();
  const { data: list } = usePoll<any[]>("/laundry/complexes", [], 600);
  const [cid, setCid] = useState("");
  const [tower, setTower] = useState("");
  const [flat, setFlat] = useState("");
  const [ref, setRef] = useState("");
  const [busy, setBusy] = useState(false);
  const [missing, setMissing] = useState(false);
  const [name, setName] = useState("");
  const [mob, setMob] = useState("");
  const comp = list?.find((c) => c.id === cid);
  if (!list) return <Loading />;
  const save = async () => {
    setBusy(true);
    try { await api("/laundry/me", { method: "PUT", body: { complex_id: cid, tower, flat, referral_code: ref || null } }); onDone(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const join = async () => {
    setBusy(true);
    try { await api("/laundry/waitlist", { body: { mobile: mob, complex_name: name }, auth: false }); toast(t("Thanks! We will tell you when we reach your society.")); setMissing(false); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  if (missing) {
    return (
      <View style={{ gap: space.lg }}>
        <T v="h1">{t("We are not in your society yet")}</T>
        <T color={colors.muted}>{t("Tell us where you live. We open new societies where neighbours ask.")}</T>
        <Input label={t("Society name")} value={name} onChangeText={setName} testID="wait-name" />
        <Input label={t("Your mobile number")} value={mob} onChangeText={setMob} keyboardType="phone-pad" testID="wait-mobile" />
        <Button title={t("Join the waitlist")} loading={busy} disabled={name.trim().length < 2 || mob.replace(/\D/g, "").length < 10} onPress={join} testID="wait-submit" />
        <Button variant="ghost" title={t("Back")} onPress={() => setMissing(false)} />
      </View>
    );
  }
  return (
    <View style={{ gap: space.lg }}>
      <View style={{ gap: 4 }}>
        <T v="h1">{t("Where should we pick up?")}</T>
        <T color={colors.muted}>{t("Pickup and delivery are free inside your society.")}</T>
      </View>
      <View style={{ gap: space.sm }}>
        <T v="label" color={colors.onSurfaceTertiary}>{t("Your society")}</T>
        {list.map((c) => (
          <Card key={c.id} testID={`society-${c.id}`} onPress={() => { setCid(c.id); setTower(""); }} style={{ borderColor: cid === c.id ? colors.brandPrimary : colors.border, borderWidth: cid === c.id ? 2 : 1, flexDirection: "row", alignItems: "center", gap: space.md }}>
            <Icon name="building-2" size={22} color={colors.brandPrimary} />
            <T weight="bold" style={{ flex: 1 }}>{c.name}</T>
            {cid === c.id ? <Icon name="check" size={20} color={colors.brandPrimary} /> : null}
          </Card>
        ))}
        <Pressable onPress={() => setMissing(true)} style={{ minHeight: 48, justifyContent: "center" }} testID="society-missing"><T weight="bold" color={colors.brandPrimary}>{t("My society is not listed")}</T></Pressable>
      </View>
      {comp && comp.towers.length ? (
        <View style={{ gap: space.sm }}>
          <T v="label" color={colors.onSurfaceTertiary}>{t("Tower")}</T>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{comp.towers.map((x: string) => <Chip key={x} label={x} selected={tower === x} onPress={() => setTower(x)} />)}</View>
        </View>
      ) : null}
      {comp ? <Input label={t("Flat number")} value={flat} onChangeText={setFlat} testID="setup-flat" placeholder="1204" /> : null}
      {comp ? <Input label={t("Referral code (if a friend gave you one)")} value={ref} onChangeText={(v) => setRef(v.toUpperCase())} autoCapitalize="characters" testID="setup-ref" /> : null}
      <Button title={t("Continue")} loading={busy} disabled={!cid || !flat.trim() || (!!comp?.towers.length && !tower)} onPress={save} testID="setup-save" />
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

export function BookTab({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const { t } = useT();
  const router = useRouter();
  const [meKey, setMeKey] = useState(0);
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
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => { if (slots.data && !slots.data.find((s) => slot && s.date === slot.date && s.start === slot.start)) setSlot(slots.data[0] || null); }, [slots.data]); // eslint-disable-line
  useEffect(() => {
    let off = false;
    api("/laundry/quote", { body: { service, speed, est_grams: Math.round(kg * 1000), code } }).then((q) => { if (!off) { setQuote(q); setErr(""); } }).catch((e) => { if (!off) { setQuote(null); setErr(e.message); } });
    return () => { off = true; };
  }, [service, speed, kg, code, me.data?.credits]);

  if (me.loading || prices.loading) return <Loading />;
  if (me.error && !me.data) return <ErrorView message={me.error} onRetry={me.reload} />;
  if (!me.data?.complex_id) return <Setup onDone={() => setMeKey((k) => k + 1)} />;
  const pr = prices.data?.prices;

  const sameAsLast = async () => {
    const l = await api("/laundry/orders/last").catch(() => null);
    if (!l) return toast(t("No earlier order yet"), "error");
    setService(l.service); setSpeed(l.speed); setKg(l.est_grams / 1000); setNotes(l.care_notes || "");
  };
  const pay = async () => {
    if (!slot) return;
    setBusy(true);
    try {
      const o = await api("/laundry/orders", { body: { service, speed, est_grams: Math.round(kg * 1000), slot_date: slot.date, slot_start: slot.start, care_notes: notes, code } });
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
        <Input label={t("Coupon code")} value={code} onChangeText={(v) => setCode(v.toUpperCase())} autoCapitalize="characters" testID="coupon" placeholder="FIRSTWASH" />
        {err ? <T color={colors.error} testID="book-error">{err}</T> : null}
        {quote ? (
          <Card style={{ gap: space.sm }}>
            <Row2 k={`${SERVICE[service]} · ${SPEED[speed]}`} v="" />
            <Row2 k={`${kgText(quote.billable_grams)} × ${rupees(quote.rate)}`} v={rupees(quote.subtotal)} />
            <Row2 k={t("Pickup and delivery")} v={t("Free")} color={colors.success} />
            {quote.discount ? <Row2 k={`${t("Coupon")} ${quote.coupon}`} v={`− ${rupees(quote.discount)}`} color={colors.success} /> : null}
            {quote.credits_used ? <Row2 k={t("TezHelp credits")} v={`− ${rupees(quote.credits_used)}`} color={colors.success} /> : null}
            <View style={{ height: 1, backgroundColor: colors.border }} />
            <Row2 k={t("Estimate")} v={rupees(quote.payable)} bold />
            <T v="caption" color={colors.muted}>{t("We hold {amount} now and charge only the real weight after we weigh your clothes.", { amount: rupees(quote.hold) })}</T>
          </Card>
        ) : null}
        <Button testID="pay-button" title={`${t("Confirm and pay")} ${quote ? rupees(quote.hold) : ""} ${t("hold")}`} loading={busy} onPress={pay} />
        <Button variant="ghost" title={t("Back")} onPress={() => setStep("pick")} />
      </View>
    );
  }

  return (
    <View style={{ gap: space.lg }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <Icon name="map-pin" size={18} color={colors.brandPrimary} />
        <T weight="semibold" style={{ flex: 1 }}>{me.data.complex?.name} · {me.data.tower ? `${me.data.tower}, ` : ""}{me.data.flat}</T>
        {me.data.credits ? <T weight="bold" color={colors.success}>{rupees(me.data.credits)} {t("credit")}</T> : null}
      </View>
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
        <Card><Stepper value={kg} onChange={setKg} min={4} max={30} step={0.5} /></Card>
        <T v="caption" color={colors.muted}>{t("A rough guess is fine. We weigh it and charge the real weight. Minimum 4 kg.")}</T>
      </View>
      <View style={{ gap: space.sm }}>
        <T v="label" color={colors.onSurfaceTertiary}>{t("Pickup time")}</T>
        {slots.data && !slots.data.length ? <Card tone="sage"><T>{speed === "express" ? t("Express booking closed for today (11 am cut-off). Try next-day.") : t("No pickup slots left right now.")}</T></Card> : null}
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
          {(slots.data || []).map((s) => <Chip key={s.date + s.start} testID={`slot-${s.date}-${s.start}`} label={s.label} selected={!!slot && slot.date === s.date && slot.start === s.start} onPress={() => setSlot(s)} />)}
        </View>
      </View>
      <Card tone="sage" style={{ gap: 6 }}>
        <Row2 k={t("Estimated price")} v={quote ? rupees(quote.payable) : "…"} bold />
        <T v="caption" color={colors.muted}>{t("No leather, shoes, carpets or dry-clean-only clothes.")}</T>
      </Card>
      {err ? <T color={colors.error}>{err}</T> : null}
      <Button testID="book-continue" title={t("Continue")} disabled={!slot || !quote} onPress={() => setStep("pay")} />
    </View>
  );
}
