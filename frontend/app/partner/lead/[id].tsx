import React, { useCallback, useState } from "react";
import { Linking, View } from "react-native";
import { useFocusEffect, useLocalSearchParams } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate, fmtDateTime } from "@/src/api";
import { LEAD_LABEL } from "@/src/components/VendorHome";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, ErrorView, Header, Input, Loading, Row, T, toast } from "@/src/ui";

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
  const [excl, setExcl] = useState("");
  const [valid, setValid] = useState(48);
  const [otp, setOtp] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const x = await api(`/vendor/leads/${id}`);
      setL(x);
      if (x.quote) { setAmount(String(x.quote.amount_inr)); setNote(x.quote.note); setFrom(x.quote.available_from || ""); setExcl(x.quote.excluded || ""); }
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
  const won = ["won", "started", "redo_requested"].includes(l.status);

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
            <Input label="What's not included (optional)" value={excl} onChangeText={setExcl} multiline placeholder="e.g. Compressor or part replacement" testID="vendor-quote-excluded" />
            <Input label="Earliest you can start (optional)" value={from} onChangeText={setFrom} placeholder="e.g. Tomorrow morning" />
            <T v="label" color={colors.muted}>QUOTE VALID FOR</T>
            <View style={{ flexDirection: "row", gap: space.sm }}>{[24, 48, 72].map((h) => <Chip key={h} label={`${h} hours`} selected={valid === h} onPress={() => setValid(h)} />)}</View>
            <Button title={l.quote ? "Update quote" : "Send quote"} disabled={!(Number(amount) > 0) || note.trim().length < 5} loading={busy === "q"} testID="vendor-quote-send"
              onPress={() => post("q", "quote", { amount_inr: Number(amount), note: note.trim(), excluded: excl.trim(), available_from: from.trim(), valid_hours: valid }, "Quote sent to TezHelp")} />
            <Button variant="ghost" title="Can't do this one" loading={busy === "d"} onPress={() => post("d", "decline", { reason: "" }, "Marked as declined")} testID="vendor-decline" />
          </Card>
        ) : null}

        {won && l.job?.needs_otp ? (
          <Card style={{ gap: space.md }} testID="vendor-otp-card">
            <T v="h3">Start the job</T>
            <T v="small" color={colors.muted}>When you reach the customer's home, ask them for their 6-digit start code and enter it here. You can't mark the work done before this.</T>
            {l.job.otp_locked ? <T color={colors.error}>Locked after too many wrong tries. Ask the customer to generate a new code, or contact TezHelp.</T> : null}
            <Input label="Customer's code" value={otp} onChangeText={(v: string) => setOtp(v.replace(/\D/g, "").slice(0, 6))} keyboardType="number-pad" maxLength={6} testID="vendor-otp-input" />
            <Button title="Start work" disabled={otp.length !== 6} loading={busy === "st"} onPress={() => post("st", "start", { otp }, "Job started")} testID="vendor-otp-start" />
          </Card>
        ) : null}
        {l.status === "redo_requested" ? <Card tone="sage"><T v="h3">Re-do requested</T><T v="small">{l.job?.redo_reason}</T><T v="caption" color={colors.muted}>Fix the issue, then post an update and tap "Work is done" again.</T></Card> : null}

        {["started", "redo_requested", "work_done", "confirmed"].includes(l.status) ? (
          <Card style={{ gap: space.md }}>
            <T v="h3">Updates for TezHelp</T>
            {(l.updates || []).map((u: any, i: number) => <T key={i} v="small" color={colors.muted}>{fmtDateTime(u.at)} · {u.text}</T>)}
            {["started", "redo_requested"].includes(l.status) ? (
              <>
                <Input label="Progress note" value={msg} onChangeText={setMsg} multiline placeholder="e.g. Gas refilled, checking cooling" testID="vendor-update-input" />
                <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
                  <Button small variant="secondary" title="Send update" disabled={msg.trim().length < 2} loading={busy === "u"} onPress={() => post("u", "update", { text: msg.trim() }, "Update sent")} testID="vendor-update-send" />
                  <Button small title="Work is done" disabled={msg.trim().length < 2} loading={busy === "done"} onPress={() => post("done", "update", { text: msg.trim(), done: true }, "Marked as done. The customer will confirm.")} testID="vendor-done" />
                </View>
                <T v="caption" color={colors.muted}>To finish, add a short note about what was completed. The customer then confirms, and has 24 hours to ask for a re-do.</T>
              </>
            ) : <T v="small" color={colors.success}>{l.status === "confirmed" ? "The customer confirmed the work." : "Marked done. Waiting for the customer to confirm."}</T>}
          </Card>
        ) : null}
      </KeyboardAwareScrollView>
    </View>
  );
}
