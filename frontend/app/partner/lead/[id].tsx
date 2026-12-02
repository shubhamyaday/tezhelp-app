import React, { useCallback, useState } from "react";
import { Linking, View } from "react-native";
import { useFocusEffect, useLocalSearchParams } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate } from "@/src/api";
import { LEAD_LABEL } from "@/src/components/VendorHome";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, ErrorView, Header, Input, Loading, Row, T, toast } from "@/src/ui";

const pretty = (c?: string) => (c || "").replace(/_/g, " ").replace(/^\w/, (m) => m.toUpperCase());

export default function VendorLead() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { id } = useLocalSearchParams<{ id: string }>();
  const [l, setL] = useState<any>(null);
  const [error, setError] = useState("");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [from, setFrom] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const x = await api(`/vendor/leads/${id}`);
      setL(x);
      if (x.quote) { setAmount(String(x.quote.amount_inr)); setNote(x.quote.note); setFrom(x.quote.available_from || ""); }
    } catch (e: any) { setError(e.message); }
  }, [id]);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const post = async (key: string, path: string, body: any, ok: string) => {
    setBusy(key);
    try { setL(await api(`/vendor/leads/${id}/${path}`, { method: "POST", body })); toast(ok); setMsg(""); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };

  if (error) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title="Request" /><ErrorView message={error} onRetry={load} /></View>;
  if (!l) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title="Request" /><Loading /></View>;
  const canQuote = ["open", "quoted"].includes(l.status) && !l.request_closed;
  const won = l.status === "won";

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={pretty(l.subcategory || l.category)} subtitle={l.area || undefined} />
      <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        <Card style={{ gap: space.sm }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <T v="h3" style={{ flex: 1 }}>What the customer needs</T>
            <Badge label={LEAD_LABEL[l.status] || l.status} />
          </View>
          <T>{l.description}</T>
          {l.preferred_time ? <Row label="Preferred time" value={l.preferred_time} /> : null}
          {l.urgency === "urgent" ? <Row label="Urgency" value="Urgent" color={colors.error} /> : null}
          <Row label="Area" value={l.area || "—"} />
          {!l.job ? <T v="caption" color={colors.muted}>The customer's name, phone number and exact address are shared once you're selected.</T> : null}
        </Card>

        {l.job ? (
          <Card tone="sage" style={{ gap: space.sm }} testID="vendor-job-details">
            <T v="h3">Job details</T>
            <Row label="Customer" value={l.job.customer_name} />
            <Row label="Phone" value={l.job.customer_mobile} />
            <Row label="Address" value={l.job.address} />
            {l.job.access_instructions ? <Row label="Access" value={l.job.access_instructions} /> : null}
            {l.job.scheduled_for ? <Row label="Scheduled" value={l.job.scheduled_for} /> : null}
            {l.job.customer_mobile ? <Button small variant="secondary" icon="phone" title="Call customer" onPress={() => Linking.openURL(`tel:${l.job.customer_mobile}`)} style={{ alignSelf: "flex-start" }} /> : null}
          </Card>
        ) : null}

        {l.request_closed ? <Card><T color={colors.muted}>TezHelp has closed this request. Thanks for your time.</T></Card> : null}

        {canQuote ? (
          <Card style={{ gap: space.md }} testID="vendor-quote-form">
            <T v="h3">{l.quote ? "Your quote" : "Send your quote"}</T>
            <T v="caption" color={colors.muted}>Quote your price for the whole job, inclusive of materials and any GST. TezHelp adds its own margin before the customer sees a price.</T>
            <Input label="Your price (₹)" value={amount} onChangeText={(v: string) => setAmount(v.replace(/[^\d.]/g, ""))} keyboardType="decimal-pad" testID="vendor-quote-amount" />
            <Input label="What's included" value={note} onChangeText={setNote} multiline placeholder="e.g. Gas top-up, filter cleaning, 30-day warranty" testID="vendor-quote-note" />
            <Input label="Earliest you can start (optional)" value={from} onChangeText={setFrom} placeholder="e.g. Tomorrow morning" />
            <Button title={l.quote ? "Update quote" : "Send quote"} disabled={!(Number(amount) > 0) || note.trim().length < 5} loading={busy === "q"} testID="vendor-quote-send"
              onPress={() => post("q", "quote", { amount_inr: Number(amount), note: note.trim(), available_from: from.trim() }, "Quote sent to TezHelp")} />
            <Button variant="ghost" title="Can't do this one" loading={busy === "d"} onPress={() => post("d", "decline", { reason: "" }, "Marked as declined")} testID="vendor-decline" />
          </Card>
        ) : null}

        {won || l.status === "work_done" ? (
          <Card style={{ gap: space.md }}>
            <T v="h3">Updates for TezHelp</T>
            {(l.updates || []).map((u: any, i: number) => <T key={i} v="small" color={colors.muted}>{fmtDate(u.at, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })} · {u.text}</T>)}
            {won ? (
              <>
                <Input label="Progress note" value={msg} onChangeText={setMsg} multiline placeholder="e.g. Visiting at 4 pm, parts ordered" testID="vendor-update-input" />
                <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
                  <Button small variant="secondary" title="Send update" disabled={msg.trim().length < 2} loading={busy === "u"} onPress={() => post("u", "update", { text: msg.trim() }, "Update sent")} testID="vendor-update-send" />
                  <Button small title="Work is done" disabled={msg.trim().length < 2} loading={busy === "done"} onPress={() => post("done", "update", { text: msg.trim(), done: true }, "Marked as done. TezHelp will close it out.")} testID="vendor-done" />
                </View>
                <T v="caption" color={colors.muted}>To mark the work done, add a short note about what was completed.</T>
              </>
            ) : <T v="small" color={colors.success}>Marked done. TezHelp will close this out.</T>}
          </Card>
        ) : null}
      </KeyboardAwareScrollView>
    </View>
  );
}
