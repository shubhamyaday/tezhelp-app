import React, { useCallback, useState } from "react";
import { Linking, View } from "react-native";
import { useFocusEffect, useLocalSearchParams } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate, fmtDateTime } from "@/src/api";
import MessageThread from "@/src/components/MessageThread";
import SchedulePicker from "@/src/components/SchedulePicker";
import { LEAD_LABEL } from "@/src/components/VendorHome";
import { useT } from "@/src/i18n";
import { softShadow } from "@/src/components/TezChatUI";
import { radius, space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, ErrorView, Header, Icon, Input, Loading, Row, T, toast } from "@/src/ui";

const fmtWindow = (s: any) => {
  const f = (iso: string) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", hour12: true });
  return `${new Date(s.start_at).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" })}, ${f(s.start_at)} to ${f(s.end_at)}`;
};
const pretty = (c?: string) => (c || "").replace(/_/g, " ").replace(/^\w/, (m) => m.toUpperCase());

export default function VendorLead() {
  const { colors } = useTheme();
  const { t } = useT();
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
  const [crew, setCrew] = useState<any[]>([]);
  const [xs, setXs] = useState<any[]>([]);
  const [xf, setXf] = useState({ title: "", amount: "", note: "", open: false });
  const [picking, setPicking] = useState(false);
  const [cx, setCx] = useState(false);
  const [why, setWhy] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const x = await api(`/vendor/leads/${id}`);
      setL(x);
      if (["started", "redo_requested", "work_done"].includes(x.status)) api(`/partner/leads/${id}/extras`).then(setXs).catch(() => {});
      if (["won", "redo_requested"].includes(x.status)) api("/vendor/crew").then(setCrew).catch(() => {});
      if (x.quote) { setAmount(String(x.quote.amount_inr)); setNote(x.quote.note); setFrom(x.quote.available_from || ""); setExcl(x.quote.excluded || ""); }
    } catch (e: any) { setError(e.message); }
  }, [id]);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const post = async (key: string, path: string, body: any, ok: string) => {
    setBusy(key);
    try { setL(await api(`/vendor/leads/${id}/${path}`, { method: "POST", body })); toast(t(ok)); setMsg(""); setPicking(false); setCx(false); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };

  if (error) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title={t("Request")} /><ErrorView message={error} onRetry={load} /></View>;
  if (!l) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title={t("Request")} /><Loading /></View>;
  const canQuote = ["open", "quoted"].includes(l.status) && !l.request_closed;
  const won = ["won", "started", "redo_requested"].includes(l.status);

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={pretty(l.subcategory || l.category)} subtitle={l.area || undefined} />
      <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        <Card style={[{ gap: space.sm, borderRadius: radius.lg, padding: space.lg }, softShadow] as any}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <View style={{ width: 36, height: 36, borderRadius: 18, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center" }}><Icon name="clipboard-list" size={18} color={colors.brandPrimary} /></View>
            <T v="h3" style={{ flex: 1 }}>{t("What the customer needs")}</T>
            <Badge label={LEAD_LABEL[l.status] || l.status} />
          </View>
          <T>{l.description}</T>
          {l.preferred_time ? <Row label={t("Preferred time")} value={l.preferred_time} /> : null}
          {l.urgency === "urgent" ? <Row label={t("Urgency")} value={t("Urgent")} color={colors.error} /> : null}
          <Row label={t("Area")} value={l.area || "—"} />
          {!l.job ? <T v="caption" color={colors.muted}>{t("The customer's name, phone number and exact address are shared once you're selected.")}</T> : null}
        </Card>

        {l.job ? (
          <Card tone="sage" style={[{ gap: space.sm, borderRadius: radius.lg, padding: space.lg }, softShadow] as any} testID="vendor-job-details">
            <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}><Icon name="briefcase" size={18} color={colors.brandPrimary} /><T v="h3">{t("Job details")}</T></View>
            <Row label={t("Customer")} value={l.job.customer_name} />
            <Row label={t("Phone")} value={l.job.customer_mobile} />
            {l.job.address ? <Row label={t("Address")} value={l.job.address} /> : null}
            {l.job.access_instructions ? <Row label={t("Access")} value={l.job.access_instructions} /> : null}
            {l.job.scheduled_for ? <Row label={t("Scheduled")} value={l.job.scheduled_for} /> : null}
            {l.job.customer_mobile ? <Button small variant="secondary" icon="phone" title={t("Call customer")} onPress={() => Linking.openURL(`tel:${l.job.customer_mobile}`)} style={{ alignSelf: "flex-start" }} /> : null}
            {l.job.map_url ? <Button small variant="secondary" icon="navigation" title={t("Navigate to the home")} onPress={() => Linking.openURL(l.job.map_url)} style={{ alignSelf: "flex-start" }} testID="vendor-navigate-button" /> : null}
            {l.job.map_url && l.job.map_precise === false ? <T v="caption" color={colors.muted}>{t("No exact map pin for this home. Check the address above, and call the customer if the map looks wrong.")}</T> : null}
            {l.job.contact_hidden ? <T v="caption" color={colors.muted}>{t("The customer's phone number and address are removed once the job is completed.")}</T> : null}
            {l.job.breakup ? (
              <View style={{ gap: 4, marginTop: space.sm }} testID="vendor-job-breakup">
                <T v="h3">{t("Your amount")}</T>
                {l.job.breakup.lines.map((x: any, i: number) => <Row key={i} label={x.name} value={`₹${Number(x.amount).toLocaleString("en-IN")}`} />)}
                <Row label={t("Excl. GST")} value={`₹${Number(l.job.breakup.excl_gst).toLocaleString("en-IN")}`} />
                <Row label={`GST included (${l.job.breakup.gst_rate}%)`} value={`₹${Number(l.job.breakup.gst_included).toLocaleString("en-IN")}`} />
                <Row label={t("Total")} value={`₹${Number(l.job.breakup.total).toLocaleString("en-IN")}`} />
              </View>
            ) : null}
          </Card>
        ) : null}

        {l.request_closed ? <Card><T color={colors.muted}>{t("TezHelp has closed this request. Thanks for your time.")}</T></Card> : null}

        {canQuote ? (
          <Card style={{ gap: space.md }} testID="vendor-quote-form">
            <T v="h3">{l.quote ? "Your quote" : "Send your quote"}</T>
            <T v="caption" color={colors.muted}>{t("Quote your price for the whole job, inclusive of materials and any GST. TezHelp adds its own margin before the customer sees a price.")}</T>
            <Input label={t("Your price (₹)")} value={amount} onChangeText={(v: string) => setAmount(v.replace(/[^\d.]/g, ""))} keyboardType="decimal-pad" testID="vendor-quote-amount" />
            <Input label={t("What's included")} value={note} onChangeText={setNote} multiline placeholder={t("e.g. Gas top-up, filter cleaning, 30-day warranty")} testID="vendor-quote-note" />
            <Input label={t("What's not included (optional)")} value={excl} onChangeText={setExcl} multiline placeholder={t("e.g. Compressor or part replacement")} testID="vendor-quote-excluded" />
            <Input label={t("Earliest you can start (optional)")} value={from} onChangeText={setFrom} placeholder={t("e.g. Tomorrow morning")} />
            <T v="label" color={colors.muted}>{t("QUOTE VALID FOR")}</T>
            <View style={{ flexDirection: "row", gap: space.sm }}>{[24, 48, 72].map((h) => <Chip key={h} label={t("{h} hours", { h })} selected={valid === h} onPress={() => setValid(h)} />)}</View>
            <Button title={l.quote ? t("Update quote") : t("Send quote")} disabled={!(Number(amount) > 0) || note.trim().length < 5} loading={busy === "q"} testID="vendor-quote-send"
              onPress={() => post("q", "quote", { amount_inr: Number(amount), note: note.trim(), excluded: excl.trim(), available_from: from.trim(), valid_hours: valid }, "Quote sent to TezHelp")} />
            <Button variant="ghost" title={t("Can't do this one")} loading={busy === "d"} onPress={() => post("d", "decline", { reason: "" }, "Marked as declined")} testID="vendor-decline" />
          </Card>
        ) : null}

        {l.status === "started" || xs.length ? (
          <Card style={{ gap: space.sm }} testID="vendor-extras">
            <T v="h3">{t("Extra work")}</T>
            {xs.map((x: any) => <View key={x.id} style={{ gap: 2 }}><T v="small">{x.title} · ₹{Number(x.amount_inr).toLocaleString("en-IN")} · {String(x.status).replace(/_/g, " ")}</T>{["pending_admin", "pending_customer"].includes(x.status) ? <Button small variant="ghost" title={t("Cancel request")} onPress={async () => { try { await api(`/partner/leads/${id}/extras/${x.id}/cancel`, { method: "POST" }); load(); } catch (e: any) { toast(e.message, "error"); } }} style={{ alignSelf: "flex-start" }} /> : null}</View>)}
            {l.status === "started" ? (xf.open ? (
              <View style={{ gap: space.sm }}>
                <Input label={t("What needs doing?")} value={xf.title} onChangeText={(v) => setXf({ ...xf, title: v })} maxLength={80} testID="vendor-extra-title" />
                <Input label={t("Your price in ₹ (same basis as your quote)")} value={xf.amount} onChangeText={(v) => setXf({ ...xf, amount: v.replace(/[^0-9.]/g, "") })} keyboardType="decimal-pad" testID="vendor-extra-amount" />
                <Input label={t("Why is it needed?")} value={xf.note} onChangeText={(v) => setXf({ ...xf, note: v })} maxLength={300} />
                <Button small title={t("Send for approval")} disabled={xf.title.trim().length < 3 || !(Number(xf.amount) > 0)} testID="vendor-extra-send" onPress={async () => { try { await api(`/partner/leads/${id}/extras`, { body: { title: xf.title.trim(), amount_inr: Number(xf.amount), note: xf.note.trim() } }); toast(t("Sent for approval")); setXf({ title: "", amount: "", note: "", open: false }); load(); } catch (e: any) { toast(e.message, "error"); } }} />
              </View>
            ) : <Button small variant="secondary" icon="plus" title={t("Ask for extra work")} onPress={() => setXf({ ...xf, open: true })} testID="vendor-extra-open" style={{ alignSelf: "flex-start" }} />) : null}
            <T v="caption" color={colors.muted}>{t("The customer sees your price next to the original job price and approves and pays in their app first. You get your quoted amount.")}</T>
          </Card>
        ) : null}
        {["won", "redo_requested"].includes(l.status) ? (
          <Card style={{ gap: space.sm }} testID="vendor-crew-assign">
            <T v="h3">{t("Who is doing this job?")}</T>
            {l.job?.crew_name ? <T>{l.job.crew_name} · {l.job.crew_ack === "pending" ? t("has not accepted yet") : l.job.progress && l.job.progress !== "assigned" ? t("status: {s}", { s: t(pretty(l.job.progress)).toLowerCase() }) : t("accepted")}</T> : <T color={colors.muted}>{t("Not assigned. You can do it yourself with the customer's code, or give it to one of your crew.")}</T>}
            {crew.length ? <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>{crew.filter((c) => c.status === "active").map((c) => <Chip key={c.id} label={c.name} selected={l.job?.crew_id === c.id} onPress={() => post("crew", "assign", { crew_id: c.id }, t("Sent to {name}", { name: c.name }))} testID={`vendor-assign-${c.id}`} />)}</View> : <T v="caption" color={colors.muted}>{t("Add crew from the My crew tab on your home screen.")}</T>}
          </Card>
        ) : null}

        {["won", "redo_requested"].includes(l.status) ? (
          <Card style={[{ gap: space.md, borderRadius: radius.lg, padding: space.lg, borderWidth: l.job?.schedule ? 1 : 1.5, borderColor: l.job?.schedule ? colors.border : colors.warning }, softShadow] as any} testID="vendor-schedule">
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <View style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: l.job?.schedule ? colors.brandTertiary : colors.warningSoft, alignItems: "center", justifyContent: "center" }}>
                <Icon name={l.job?.schedule ? "calendar-check" : "calendar-clock"} size={21} color={l.job?.schedule ? colors.brandPrimary : colors.warning} />
              </View>
              <View style={{ flex: 1, gap: 2 }}>
                <T v="caption" weight="bold" color={colors.muted} style={{ letterSpacing: 0.6 }}>{t("Visit time").toUpperCase()}</T>
                {l.job?.schedule ? <T weight="bold" testID="vendor-schedule-time">{fmtWindow(l.job.schedule)}</T> : <T color={colors.warning} weight="semibold">{t("No time agreed yet. Propose one.")}</T>}
              </View>
            </View>
            {l.job?.proposal ? (
              l.job.proposal.by === "customer" ? (
                <View style={{ gap: space.sm }} testID="vendor-proposal">
                  <T>{t("The customer proposed {when}.", { when: fmtWindow(l.job.proposal) })}</T>
                  <View style={{ flexDirection: "row", gap: space.sm }}>
                    <Button small title={t("Accept")} loading={busy === "ok"} onPress={() => post("ok", "schedule/respond", { accept: true }, "Time confirmed")} testID="vendor-proposal-accept" />
                    <Button small variant="outline" title={t("Can't do it")} loading={busy === "no"} onPress={() => post("no", "schedule/respond", { accept: false }, "Declined. Propose another time.")} />
                  </View>
                </View>
              ) : <T color={colors.muted}>{t("You proposed {when}. Waiting for the customer.", { when: fmtWindow(l.job.proposal) })}</T>
            ) : null}
            {picking ? <SchedulePicker busy={busy === "sch"} onPick={(date, time) => post("sch", "schedule", { date, time }, "Sent to the customer")} /> : <Button small variant="secondary" title={l.job?.schedule ? "Ask to reschedule" : "Propose a time"} onPress={() => setPicking(true)} testID="vendor-schedule-open" style={{ alignSelf: "flex-start" }} />}
          </Card>
        ) : null}
        {!["declined", "lost", "cancelled", "vendor_cancelled", "no_show"].includes(l.status) ? <MessageThread path={`/vendor/leads/${l.id}/messages`} me="vendor" title={t("Messages")} hint={t("Tez and the customer can write to you here. You get a notification for every message.")} /> : null}
        {won && l.job?.needs_otp ? (
          <Card style={[{ gap: space.md, borderRadius: radius.lg, padding: space.lg, borderWidth: 1.5, borderColor: "#E9C44D" }, softShadow] as any} testID="vendor-otp-card">
            <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}><Icon name="key-round" size={18} color={colors.brandPrimary} /><T v="h3">{t("Start the job")}</T></View>
            <T v="small" color={colors.muted}>{t("When you reach the customer's home, ask them for their 6-digit start code and enter it here. You can't mark the work done before this.")}</T>
            {l.job.otp_locked ? <T color={colors.error}>{t(t("Locked after too many wrong tries. Ask the customer to generate a new code, or contact TezHelp."))}</T> : null}
            <Input label={t("Customer's code")} value={otp} onChangeText={(v: string) => setOtp(v.replace(/\D/g, "").slice(0, 6))} keyboardType="number-pad" maxLength={6} testID="vendor-otp-input" />
            <Button title={t("Start work")} disabled={otp.length !== 6} loading={busy === "st"} onPress={() => post("st", "start", { otp }, "Job started")} testID="vendor-otp-start" />
          </Card>
        ) : null}
        {l.status === "won" ? (
          cx ? (
            <Card style={{ gap: space.sm }} testID="vendor-cancel-card">
              <T v="h3">{t("Cancel this job?")}</T>
              <T v="small" color={colors.muted}>{t("The customer is refunded in full and gets other providers' quotes. A cancellation counts against your completion rate.")}</T>
              <Input label={t("Reason")} value={why} onChangeText={setWhy} multiline testID="vendor-cancel-reason" />
              <View style={{ flexDirection: "row", gap: space.sm }}>
                <Button small variant="danger" title={t("Cancel job")} disabled={why.trim().length < 5} loading={busy === "cx"} onPress={() => post("cx", "cancel", { reason: why.trim() }, "Job cancelled")} testID="vendor-cancel-confirm" />
                <Button small variant="ghost" title={t("Keep it")} onPress={() => setCx(false)} />
              </View>
            </Card>
          ) : <Button small variant="ghost" title={t("Cancel this job")} onPress={() => setCx(true)} testID="vendor-cancel" style={{ alignSelf: "flex-start" }} />
        ) : null}
        {["cancelled", "vendor_cancelled", "no_show"].includes(l.status) ? <Card><T color={colors.muted}>{l.status === "cancelled" ? t("The customer cancelled this booking.") : l.status === "no_show" ? t("This job was marked a no-show by TezHelp.") : t("You cancelled this job.")}{l.cancel?.reason ? ` ${t("Reason")}: ${l.cancel.reason}` : ""}</T></Card> : null}
        {l.status === "redo_requested" ? <Card tone="sage"><T v="h3">{t("Re-do requested")}</T><T v="small">{l.job?.redo_reason}</T><T v="caption" color={colors.muted}>{t("Fix the issue, then post an update and tap “Work is done” again.")}</T></Card> : null}

        {["started", "redo_requested", "work_done", "confirmed"].includes(l.status) ? (
          <Card style={{ gap: space.md }}>
            <T v="h3">{t("Updates for TezHelp")}</T>
            {(l.updates || []).map((u: any, i: number, arr: any[]) => (
              <View key={i} style={{ flexDirection: "row", gap: 10 }}>
                <View style={{ alignItems: "center", width: 12 }}>
                  <View style={{ width: 10, height: 10, borderRadius: 5, marginTop: 5, backgroundColor: i === arr.length - 1 ? colors.brandPrimary : colors.borderStrong }} />
                  {i < arr.length - 1 ? <View style={{ flex: 1, width: 2, backgroundColor: colors.border }} /> : null}
                </View>
                <View style={{ flex: 1, paddingBottom: 8 }}>
                  <T v="small">{u.text}</T>
                  <T v="caption" color={colors.muted} style={{ fontSize: 11 }}>{fmtDateTime(u.at)}</T>
                </View>
              </View>
            ))}
            {["started", "redo_requested"].includes(l.status) ? (
              <>
                <Input label={t(t("Progress note"))} value={msg} onChangeText={setMsg} multiline placeholder={t("e.g. Gas refilled, checking cooling")} testID="vendor-update-input" />
                <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
                  <Button small variant="secondary" title={t("Send update")} disabled={msg.trim().length < 2} loading={busy === "u"} onPress={() => post("u", "update", { text: msg.trim() }, "Update sent")} testID="vendor-update-send" />
                  <Button small title={t("Work is done")} disabled={msg.trim().length < 2} loading={busy === "done"} onPress={() => post("done", "update", { text: msg.trim(), done: true }, "Marked as done. The customer will confirm.")} testID="vendor-done" />
                </View>
                <T v="caption" color={colors.muted}>{t(t("To finish, add a short note about what was completed. The customer then confirms, and has 24 hours to ask for a re-do."))}</T>
              </>
            ) : <T v="small" color={colors.success}>{l.status === "confirmed" ? t("The customer confirmed the work.") : t("Marked done. Waiting for the customer to confirm.")}</T>}
          </Card>
        ) : null}
      </KeyboardAwareScrollView>
    </View>
  );
}
