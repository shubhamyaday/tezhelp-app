import React, { useState } from "react";
import { Image, Linking, Pressable, View } from "react-native";
import { useRouter } from "expo-router";

import { api, fileUrl } from "@/src/api";
import { useT } from "@/src/i18n";
import { Row2, TAX_EXPLAINER, TaxRow, SERVICE, SPEED, StatusPill, STATUS_LABEL, istClock, istTime, isPiece, qtyText, rupees, usePoll } from "@/src/laundry/kit";
import { ChatButton } from "@/src/laundry/chat";
import { OptionGrid } from "@/src/laundry/kit";
import { SlotPicker } from "@/src/laundry/customer/slotpicker";
import { addMoney } from "@/src/laundry/wallet";
import { downloadAuthed } from "@/src/admin/download";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Chip, Empty, ErrorView, Icon, Input, Loading, Sheet, T, toast } from "@/src/ui";

export function OrdersTab({ tick, onBook }: { tick: number; onBook: () => void }) {
  const { colors } = useTheme();
  const { t } = useT();
  const router = useRouter();
  const { data, error, reload } = usePoll<any[]>("/laundry/orders", [tick], 10);
  if (!data && !error) return <Loading />;
  if (error && !data) return <ErrorView message={error} onRetry={reload} />;
  if (!data!.length) return <Empty icon="shirt" title={t("No orders yet")} text={t("Book your first wash. Pickup and delivery are free on every order.")} action={<Button title={t("Book a wash")} onPress={onBook} />} />;
  return (
    <View style={{ gap: space.md }}>
      <T v="h1">{t("Your orders")}</T>
      {data!.map((o) => (
        <Card key={o.id} testID={`order-${o.no}`} onPress={() => router.push(`/orders/${o.id}` as any)} style={{ gap: 6 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
            <T weight="bold">{o.no}</T><StatusPill status={o.status} />
          </View>
          <T color={colors.muted}>{(o.services?.length ? o.services : [o.service]).map((x: string) => SERVICE[x]).join(" + ")} · {SPEED[o.speed]} · {o.final_grams ? qtyText(o.service, o.final_grams) : `~${qtyText(o.service, o.est_grams)}`}</T>
          <T v="caption" color={colors.muted}>{o.slot?.label} · {istTime(o.created_at)}</T>
        </Card>
      ))}
    </View>
  );
}

/** Move the pickup to another open slot. */
function ReschedSheet({ visible, o, slot, setSlot, onClose, onConfirm, busy }: { visible: boolean; o: any; slot: any; setSlot: (s: any) => void; onClose: () => void; onConfirm: () => void; busy: boolean }) {
  const { colors } = useTheme();
  const { t } = useT();
  const slots = usePoll<any[]>(`/laundry/slots?speed=${o.speed}`, [visible, o.speed], 60);
  const cur = o.slot;
  const list = (slots.data || []).filter((s) => !(cur && s.date === cur.date && s.start === cur.start));
  return (
    <Sheet visible={visible} onClose={onClose} title={t("Change pickup time")} testID="resched-sheet">
      <T color={colors.muted}>{t("Now: {when}", { when: cur?.label || "" })}</T>
      <SlotPicker slots={list} value={slot} onChange={setSlot} />
      <T v="caption" color={colors.muted}>{o.status === "assigned" ? t("Your Laundry Pro will be released and we will find one for the new time.") : t("You can change the time {n} more times.", { n: o.reschedules_left })}</T>
      <Button testID="resched-confirm" title={t("Confirm new time")} disabled={!slot || slot.available === false} loading={busy} onPress={onConfirm} />
    </Sheet>
  );
}

const STEPS: [string, string][] = [["booked", "Booked"], ["assigned", "Pro confirmed"], ["picked_up", "Picked up"], ["washing", "Washing"], ["ready", "Ready"], ["out_for_delivery", "On the way"], ["delivered", "Delivered"]];

function Stars({ value, onChange }: { value: number; onChange: (n: number) => void }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", gap: space.sm, justifyContent: "center" }}>
      {[1, 2, 3, 4, 5].map((n) => (
        <Pressable key={n} testID={`star-${n}`} onPress={() => onChange(n)} style={{ width: 52, height: 52, alignItems: "center", justifyContent: "center" }}>
          <Icon name="star" size={38} color={n <= value ? "#F4A62A" : colors.borderStrong} />
        </Pressable>
      ))}
    </View>
  );
}

export function OrderDetail({ id }: { id: string }) {
  const { colors } = useTheme();
  const { t } = useT();
  const router = useRouter();
  const { data: o, error, reload } = usePoll<any>(`/laundry/orders/${id}`, [id], 5);
  const prices = usePoll<any>("/laundry/prices", [], 600);
  const meQ = usePoll<any>("/laundry/me", [o?.balance_due], 15);
  const [stars, setStars] = useState(0);
  const [comment, setComment] = useState("");
  const [fav, setFav] = useState(false);
  const [problem, setProblem] = useState(false);
  const [kind, setKind] = useState("damage");
  const [ptext, setPtext] = useState("");
  const [busy, setBusy] = useState(false);
  const [resched, setResched] = useState(false);
  const [askCancel, setAskCancel] = useState(false);
  const [newSlot, setNewSlot] = useState<any>(null);
  const [tipCustom, setTipCustom] = useState("");
  if (!o && !error) return <Loading />;
  if (!o) return <ErrorView message={error} onRetry={reload} />;
  const q = o.final || o.quote;
  const idx = STEPS.findIndex(([k]) => k === (o.status === "closed" || o.status === "claim_open" ? "delivered" : o.status));
  const doCancel = () => act(() => api(`/laundry/orders/${id}/cancel`, { method: "POST", body: {} }), t("Order cancelled"));
  const act = async (fn: () => Promise<any>, ok?: string) => { setBusy(true); try { await fn(); if (ok) toast(ok); await reload(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); } };
  const photo = (u?: string) => u ? <Image source={{ uri: fileUrl(u) }} style={{ width: 96, height: 96, borderRadius: radius.md }} /> : null;
  const delivered = ["delivered", "closed", "claim_open"].includes(o.status);
  const due = o.balance_due || 0;
  const wallet = meQ.data?.credits ?? 0;
  const payDue = async (topFirst: boolean) => {
    setBusy(true);
    try {
      if (topFirst && wallet < due) { const b = await addMoney(due - wallet, "extra"); if (b == null) return; }
      await api(`/laundry/orders/${id}/pay-due`, { method: "POST", body: {} });
      toast(t("Paid. Thank you!")); await reload();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  return (
    <View style={{ gap: space.lg }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
        <View><T v="h1">{o.no}</T><T color={colors.muted}>{(o.services?.length ? o.services : [o.service]).map((x: string) => SERVICE[x]).join(" + ")} · {SPEED[o.speed]}</T></View>
        <StatusPill status={o.status} />
      </View>

      {o.pro_stage ? <Card tone="sage" testID="pro-stage"><T weight="bold" color={colors.brandPrimary}>{o.pro_stage === "reached" ? `${o.pro?.name || "Your Laundry Pro"} has reached your door.` : `${o.pro?.name || "Your Laundry Pro"} is on the way for the pickup.`}</T></Card> : null}
      {o.pay?.upi_link ? (
        <Card testID="pay-card" style={{ gap: space.sm, alignItems: "center", borderColor: colors.brandPrimary, borderWidth: 2 }}>
          <T v="h3">{t("Please pay {amount}", { amount: rupees(o.pay.due) })}</T>
          <T color={colors.muted} style={{ textAlign: "center" }}>Scan the QR with any UPI app, or tap Pay. We mark it paid here after we receive it.</T>
          {o.pay.qr_url ? <Image source={{ uri: o.pay.qr_url }} style={{ width: 220, height: 220 }} testID="pay-qr" /> : null}
          <Button testID="pay-upi" title="Pay with a UPI app" onPress={() => Linking.openURL(o.pay.upi_link)} style={{ alignSelf: "stretch" }} />
        </Card>
      ) : null}
      {due > 0 && !o.pay ? (
        <Card testID="due-banner" style={{ gap: space.sm, borderColor: colors.brandPrimary, borderWidth: 2 }}>
          <T v="h3">{t("Please pay {amount} more", { amount: rupees(due) })}</T>
          {o.weigh_at_door ? <T color={colors.muted}>{t("Your Laundry Pro weighed your clothes at pickup: {w}. Your booking amount is already adjusted. Your Laundry Pro will bring them back as soon as the rest is paid.", { w: (o.final?.lines || []).map((l: any) => qtyText(l.service, l.billable_grams)).join(" + ") })}</T> : <T color={colors.muted}>{t(isPiece(o.service) ? "We counted {w} (you booked {e}). Your Laundry Pro will bring them back as soon as this is paid." : "Your clothes weighed {w} (you booked {e}). Your Laundry Pro will bring them back as soon as this is paid.", { w: qtyText(o.service, o.final_grams || 0), e: qtyText(o.service, o.est_grams) })}</T>}
          <Button testID="pay-now" title={wallet >= due ? `${t("Pay now")} ${rupees(due)}` : `${t("Pay now")} ${rupees(due)} ${t("online")}`} loading={busy} onPress={() => payDue(true)} />
          {wallet >= due ? <T v="caption" color={colors.muted}>{t("Taken from your wallet balance of {amount}.", { amount: rupees(wallet) })}</T> : wallet > 0 ? <T v="caption" color={colors.muted}>{t("Your wallet has {amount}, so we will ask for the rest.", { amount: rupees(wallet) })}</T> : null}
        </Card>
      ) : null}
      {o.refunded > 0 ? <Card tone="sage" testID="refund-note"><T weight="bold" color={colors.success}>{t("{amount} is back in your wallet", { amount: rupees(o.refunded) })}</T><T color={colors.muted}>{t("Your clothes weighed less than you booked.")}</T></Card> : null}

      {o.status === "cancelled" ? <Card tone="sage"><T>{t("This order was cancelled. What you paid is back in your wallet.")}</T></Card> : (
        <Card style={{ gap: 0 }}>
          {STEPS.map(([k, label], i) => {
            const done = i < idx || (i === idx && idx === STEPS.length - 1), now = i === idx && !done;
            const dot = done ? colors.aqua : now ? colors.brandPrimary : colors.border;
            return (
              <View key={k} style={{ flexDirection: "row", gap: space.md, minHeight: 44, alignItems: "stretch" }}>
                <View style={{ alignItems: "center", width: 28 }}>
                  <View style={{ width: 28, height: 28, borderRadius: 14, backgroundColor: now ? colors.blushMid : "transparent", alignItems: "center", justifyContent: "center" }}>
                    <View style={{ width: 18, height: 18, borderRadius: 9, backgroundColor: dot, alignItems: "center", justifyContent: "center" }}>{done ? <Icon name="check" size={12} color="#fff" /> : null}</View>
                  </View>
                  {i < STEPS.length - 1 ? <View style={{ width: 3, flex: 1, borderRadius: 2, backgroundColor: i < idx ? colors.aqua : colors.border }} /> : null}
                </View>
                <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm, paddingTop: 3, alignSelf: "flex-start" }}>
                  <T weight={now ? "extrabold" : done ? "semibold" : "regular"} color={done || now ? colors.onSurface : colors.muted}>{t(label)}</T>
                  {now ? <View style={{ backgroundColor: colors.brandPrimary, borderRadius: 999, paddingHorizontal: 8, paddingVertical: 2 }}><T v="caption" weight="bold" color="#fff">{t("Now")}</T></View> : null}
                </View>
              </View>
            );
          })}
        </Card>
      )}

      <Card style={{ gap: space.sm }}>
        <T v="label" color={colors.muted}>{t("PICKUP")}</T>
        <T weight="bold">{o.slot?.label}</T>
        <T color={colors.muted}>{o.flat}, {o.address} · {o.pincode}</T>
        <T v="caption" color={colors.muted}>{t("Delivery by")} {istTime(o.deliver_by)}</T>
      </Card>

      {o.pro ? (
        <Card style={{ gap: space.sm }} testID="pro-card">
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
            <View style={{ width: 48, height: 48, borderRadius: 24, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center" }}><T v="h2" color={colors.brandPrimary}>{o.pro.name[0]}</T></View>
            <View style={{ flex: 1 }}><T weight="bold">{o.pro.name}</T><T color={colors.muted}>{o.pro.level}{o.pro.rating ? ` · ★ ${o.pro.rating}` : ""} · {o.pro.jobs} {t("orders")}</T></View>
            <Pressable testID="call-pro" onPress={() => Linking.openURL(`tel:${(o.pro_phone || o.masked_number).replace(/\s/g, "")}`)} style={{ width: 48, height: 48, borderRadius: 24, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" }}><Icon name="phone" size={22} color="#fff" /></Pressable>
          </View>
          <T v="caption" color={colors.muted}>{t("Calls go through a TezHelp number, so your number stays private.")}</T>
        </Card>
      ) : null}

      {o.pro || ["delivered", "closed", "claim_open"].includes(o.status) ? <ChatButton orderId={id} /> : null}

      {o.otp ? <Card tone="sage"><T color={colors.muted}>{t("Share this code at the door")}</T><T style={{ fontSize: 36, lineHeight: 44, letterSpacing: 6 }} weight="extrabold" testID="delivery-otp">{o.otp}</T></Card> : null}

      {o.photos && (o.photos.bag || o.photos.scale || o.photos.door) ? (
        <View style={{ gap: space.sm }}>
          <T v="label" color={colors.muted}>{t("PHOTOS")}</T>
          <View style={{ flexDirection: "row", gap: space.sm }}>{photo(o.photos.bag)}{photo(o.photos.scale)}{photo(o.photos.door)}</View>
        </View>
      ) : null}

      <Card style={{ gap: space.sm }}>
        {(q.lines?.length ? q.lines.filter((l: any) => l.subtotal) : [{ service: o.service, billable_grams: q.billable_grams, rate: q.rate, subtotal: q.subtotal }]).map((l: any) => <Row2 key={l.service} k={`${q.lines?.length > 1 ? SERVICE[l.service] + ": " : ""}${o.final ? "" : o.weigh_at_door ? t("minimum") + " " : ""}${qtyText(l.service, l.billable_grams)} × ${rupees(l.rate)}`} v={rupees(l.subtotal)} />)}
        {q.discount ? <Row2 k={q.ambassador ? t("Ambassador benefit") : `${t("Coupon")} ${q.coupon}`} v={`− ${rupees(q.discount)}`} color={colors.success} /> : null}
        {q.fee ? <Row2 k={t("Trust & Safety Fee")} v={rupees(q.fee)} /> : null}
        {q.gst ? <TaxRow amount={rupees(q.gst)} label={t("Est. govt. taxes")} title={t("About taxes")} body={t(TAX_EXPLAINER)} /> : null}
        {o.tip ? <Row2 k={t("Tip")} v={rupees(o.tip)} /> : null}
        <Row2 k={o.final ? t("Final amount") : o.weigh_at_door ? t("Minimum bill (before weighing)") : t("Estimate")} v={rupees(q.payable + (o.tip || 0))} bold />
        {o.weigh_at_door && o.paid ? <Row2 k={t("Paid so far")} v={rupees(o.paid)} color={colors.success} /> : null}
        {o.final && !o.weigh_at_door && o.final_grams !== o.est_grams ? <T v="caption" color={colors.muted}>{t(isPiece(o.service) ? "Counted {w} (you booked {e})." : "Weighed {w} (you booked {e}).", { w: qtyText(o.service, o.final_grams), e: qtyText(o.service, o.est_grams) })}</T> : null}
      </Card>

      {delivered ? (
        <View style={{ gap: space.md }}>
          {!o.rating ? (
            <Card style={{ gap: space.md }}>
              <T v="h3" style={{ textAlign: "center" }}>{t("How was it?")}</T>
              <Stars value={stars} onChange={setStars} />
              {stars ? <Input value={comment} onChangeText={setComment} placeholder={t("Anything to add? (optional)")} /> : null}
              {stars >= 4 ? <Chip label={t("Make them my favourite Pro")} selected={fav} onPress={() => setFav(!fav)} /> : null}
              <Button testID="rate-submit" title={t("Submit")} disabled={!stars} loading={busy} onPress={() => act(() => api(`/laundry/orders/${id}/rate`, { body: { stars, comment, favourite: fav } }), t("Thank you!"))} />
            </Card>
          ) : <Card tone="sage"><T>{t("You rated this")} {"★".repeat(o.rating)}</T></Card>}
          {!o.tip ? (
            <Card style={{ gap: space.md }}>
              <T v="h3">{t("Add a tip")}</T>
              <T color={colors.muted}>{t("100% goes to your Laundry Pro.")}</T>
              <OptionGrid cols={(prices.data?.tips || [1, 2, 3]).length} minHeight={52}
                items={(prices.data?.tips || [2000, 5000, 10000]).map((a: number) => ({ key: String(a), label: rupees(a), testID: `tip-${a / 100}` }))}
                onSelect={(k) => act(() => api(`/laundry/orders/${id}/tip`, { body: { amount: Number(k) } }), t("Tip sent"))} />
              <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
                <View style={{ flex: 1 }}><Input value={tipCustom} onChangeText={setTipCustom} keyboardType="number-pad" placeholder={t("Other amount (₹)")} /></View>
                <Button small title={t("Send")} disabled={!Number(tipCustom)} onPress={() => act(() => api(`/laundry/orders/${id}/tip`, { body: { amount: Math.round(Number(tipCustom) * 100) } }), t("Tip sent"))} />
              </View>
            </Card>
          ) : null}
          <Button variant="outline" icon="file-text" title={t("Download invoice")} onPress={() => downloadAuthed(`/laundry/orders/${id}/invoice.pdf`, `${o.no}.pdf`).catch((e: any) => toast(e.message, "error"))} />
          {o.can_report ? <Button variant="ghost" testID="report-problem" title={t("Report a problem")} onPress={() => setProblem(true)} /> : null}
          <Button testID="book-again" title={t("Book again")} onPress={() => router.replace("/home")} />
        </View>
      ) : null}

      {o.can_reschedule ? <Button variant="outline" icon="calendar-days" testID="reschedule-order" title={t("Change pickup time")} onPress={() => { setNewSlot(null); setResched(true); }} /> : null}
      {!o.can_reschedule && o.reschedule_why && ["booked", "assigned"].includes(o.status) ? <T v="caption" color={colors.muted}>{t(o.reschedule_why)}</T> : null}
      {o.can_cancel && o.cancel_fee_rule > 0 ? <T v="caption" color={o.cancel_fee ? colors.error : colors.muted} testID="cancel-fee-note">{o.cancel_fee ? t("Cancelling now costs {amt}. The rest goes back to your wallet.", { amt: rupees(o.cancel_fee) }) : t("Free to cancel until {time}. After that a {amt} fee applies.", { time: o.free_cancel_until ? istTime(o.free_cancel_until) : "", amt: rupees(o.cancel_fee_rule) })}</T> : null}
      {o.can_cancel ? <Button variant="danger" testID="cancel-order" title={o.cancel_fee ? t("Cancel order ({amt} fee)", { amt: rupees(o.cancel_fee) }) : t("Cancel order")} loading={busy} onPress={() => (o.can_reschedule ? setAskCancel(true) : doCancel())} /> : null}
      {!delivered && o.status !== "cancelled" && !o.can_cancel ? <T v="caption" color={colors.muted}>{t("Need help with this order? Call")} {prices.data?.support_phone}</T> : null}

      <Sheet visible={askCancel} onClose={() => setAskCancel(false)} title={t("Before you cancel")} testID="cancel-ask-sheet">
        <T>{o.cancel_fee ? t("Cancelling now costs {amt}. Moving your pickup to a later time costs nothing.", { amt: rupees(o.cancel_fee) }) : t("Not available at this time? You can move your pickup to a later date instead of cancelling.")}</T>
        <Button testID="cancel-ask-resched" icon="calendar-days" title={t("Pick a later time instead")} onPress={() => { setAskCancel(false); setNewSlot(null); setResched(true); }} />
        <Button variant="danger" testID="cancel-ask-confirm" title={o.cancel_fee ? t("Cancel anyway ({amt} fee)", { amt: rupees(o.cancel_fee) }) : t("Cancel anyway")} loading={busy} onPress={() => { setAskCancel(false); doCancel(); }} />
      </Sheet>
      <ReschedSheet visible={resched} o={o} slot={newSlot} setSlot={setNewSlot} onClose={() => setResched(false)} busy={busy}
        onConfirm={() => act(async () => { await api(`/laundry/orders/${id}/reschedule`, { body: { slot_date: newSlot.date, slot_start: newSlot.start } }); setResched(false); }, t("Pickup time changed"))} />
      <Sheet visible={problem} onClose={() => setProblem(false)} title={t("What went wrong?")}>
        <OptionGrid cols={2} value={kind} onSelect={setKind} minHeight={52}
          items={[["damage", "Damage", "shirt"], ["missing", "Missing item", "search"], ["stain", "Stain left", "droplet"], ["late", "Late", "clock"], ["redo", "Wash again", "rotate-ccw"]].map(([k, l, ic]) => ({ key: k, label: t(l), icon: ic, testID: `problem-${k}` }))} />
        <Input value={ptext} onChangeText={setPtext} multiline placeholder={t("Tell us what happened")} testID="problem-text" />
        <Button title={t("Send")} loading={busy} onPress={() => act(async () => { await api(`/laundry/orders/${id}/problem`, { body: { kind, text: ptext } }); setProblem(false); }, t("We are looking into it"))} testID="problem-send" />
      </Sheet>
    </View>
  );
}
