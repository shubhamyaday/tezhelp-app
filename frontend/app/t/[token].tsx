import React from "react";
import { Image, Linking, Platform, ScrollView, View } from "react-native";
import { useLocalSearchParams } from "expo-router";

import { BACKEND_URL } from "@/src/api";
import { AppLinks } from "@/src/laundry/app-links";
import { SERVICE, SPEED, isPiece, qtyText, rupees, usePoll } from "@/src/laundry/kit";
import { space, useTheme } from "@/src/theme";
import { Button, Card, ErrorView, Loading, T } from "@/src/ui";

/** The page a pilot customer opens from WhatsApp: where the order is, what to pay, and the QR. No login. */
export default function Track() {
  const { colors } = useTheme();
  const { token } = useLocalSearchParams<{ token: string }>();
  const d = usePoll<any>(`/laundry/pilot/track/${token}`, [token], 15);
  if (d.error && !d.data) return <ErrorView message={d.error} onRetry={d.reload} />;
  if (!d.data) return <Loading />;
  const o = d.data, m = o.money;
  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }} contentContainerStyle={{ padding: space.lg, gap: space.lg, maxWidth: 560, width: "100%", alignSelf: "center" }}>
      <View style={{ gap: 2 }}>
        <T v="h2" testID="track-no">Order {o.no}</T>
        <T color={colors.muted}>Hi {o.name}, {SERVICE[o.service]} · {SPEED[o.speed]} · pickup {o.pickup}</T>
      </View>
      {o.cancelled ? <Card tone="sage"><T weight="bold">This order was cancelled.</T></Card> : (
        <Card style={{ gap: space.sm }} testID="track-timeline">
          {o.timeline.map((s: any) => (
            <View key={s.key} style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
              <View style={{ width: 14, height: 14, borderRadius: 7, backgroundColor: s.done ? colors.brandPrimary : colors.border }} />
              <T weight={s.done ? "bold" : "regular"} color={s.done ? undefined : colors.muted}>{s.label}</T>
            </View>
          ))}
          {o.pro_name ? <T v="caption" color={colors.muted}>Your Laundry Pro is {o.pro_name}.</T> : null}
          {o.pro_stage ? <T weight="bold" color={colors.brandPrimary} testID="track-pro-stage">{o.pro_stage === "reached" ? `${o.pro_name || "Your Laundry Pro"} has reached your door.` : `${o.pro_name || "Your Laundry Pro"} is on the way for the pickup.`}</T> : null}
          {o.speed === "tez" && !o.weighed_grams ? <T v="caption" color={colors.muted}>Back within 120 minutes of pickup.</T> : o.deliver_by ? <T v="caption" color={colors.muted}>Delivery by {new Date(o.deliver_by).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}</T> : null}
        </Card>
      )}
      {o.delivery_code ? <Card tone="brand" style={{ gap: 2 }} testID="track-code"><T color="#fff">Your delivery code</T><T weight="extrabold" color="#fff" style={{ fontSize: 34 }}>{o.delivery_code}</T><T color="#fff" v="caption">Tell this to your Laundry Pro when the clothes arrive.</T></Card> : null}
      <Card style={{ gap: space.sm }} testID="track-pay">
        <T v="h3">Payment</T>
        {o.weighed_grams ? <T color={colors.muted}>We {isPiece(o.service) ? "counted" : "weighed"} {qtyText(o.service, o.weighed_grams)}{o.billed_grams && o.billed_grams !== o.weighed_grams ? ` and billed ${qtyText(o.service, o.billed_grams)}${isPiece(o.service) ? " (the minimum)" : ""}` : ""}.</T> : <T color={colors.muted}>Estimate for about {qtyText(o.service, o.est_grams)}. The final bill follows {isPiece(o.service) ? "the count at your door" : "the weight measured at your door"}.</T>}
        <T>Total {rupees(m.target)} · Received {rupees(m.paid)}</T>
        {o.pay_state === "pending" && !o.qr_url ? <T color={colors.muted} testID="track-pay-later">The payment link and QR appear here once your Laundry Pro has collected and weighed your clothes.</T>
        : o.pay_state === "pending" ? (
          <View style={{ gap: space.sm, alignItems: "center" }}>
            <T weight="extrabold" style={{ fontSize: 26 }} testID="track-due">{rupees(m.due)} to pay</T>
            {o.qr_url ? <Image source={{ uri: o.qr_url + `?t=${Date.now() % 100000}` }} style={{ width: 220, height: 220 }} testID="track-qr" /> : null}
            {o.upi_link && Platform.OS !== "web" ? <Button title="Pay with a UPI app" onPress={() => Linking.openURL(o.upi_link)} /> : null}
            {o.upi_link && Platform.OS === "web" ? <Button title="Open UPI app (on your phone)" variant="outline" onPress={() => { window.location.href = o.upi_link; }} testID="track-upi" /> : null}
            <T v="caption" color={colors.muted}>After you pay, we mark it paid here. This can take a few minutes.</T>
          </View>
        ) : o.pay_state === "paid" ? <T weight="bold" color="#2F855A" testID="track-paid">Paid. Thank you!</T>
        : o.pay_state === "refund" ? <T weight="bold" testID="track-refund">We owe you {rupees(m.refund_due)}. We will send it back on UPI.</T> : null}
      </Card>
      <AppLinks />
      {o.whatsapp_url ? <Button variant="outline" title="Message us on WhatsApp" onPress={() => Linking.openURL(o.whatsapp_url)} testID="track-wa" /> : null}
    </ScrollView>
  );
}
