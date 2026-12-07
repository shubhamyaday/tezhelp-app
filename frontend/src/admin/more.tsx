import React, { useEffect, useState } from "react";
import { Linking, Platform, ScrollView, Switch, View } from "react-native";
import * as DocumentPicker from "expo-document-picker";
import { fetch as expoFetch } from "expo/fetch";

import { api, BACKEND_URL } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Input, Loading, Row, T, toast } from "@/src/ui";
import { useLoad } from "./sections";

type P = { tick: number; go: (s: string) => void };

async function readFile(uri: string) {
  if (Platform.OS === "web") return await (await fetch(uri)).text();
  return await (await expoFetch(uri)).text();
}

export function ImportSection({ tick }: P) {
  const { colors } = useTheme();
  const [file, setFile] = useState<{ name: string; text: string } | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [preview, setPreview] = useState<any>(null);
  const [mapField, setMapField] = useState<string | null>(null);
  const [invites, setInvites] = useState(true);
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState<any>(null);
  const logs = useLoad<any[]>("/admin/imports", [tick, summary]);

  const runPreview = async (text: string, name: string, map: Record<string, string>) => {
    setBusy(true);
    try { setPreview(await api("/admin/csv/preview", { body: { csv_text: text, mapping: map, file_name: name } })); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  const pick = async () => {
    const r = await DocumentPicker.getDocumentAsync({ type: ["text/csv", "text/comma-separated-values", "application/vnd.ms-excel", "text/plain"], copyToCacheDirectory: true });
    if (r.canceled || !r.assets?.[0]) return;
    try {
      const text = await readFile(r.assets[0].uri);
      setFile({ name: r.assets[0].name, text });
      setSummary(null);
      setMapping({});
      runPreview(text, r.assets[0].name, {});
    } catch {
      toast("Could not read that file", "error");
    }
  };

  const commit = async () => {
    if (!file) return;
    setBusy(true);
    try {
      const s = await api("/admin/csv/import", { body: { csv_text: file.text, mapping, send_invites: invites, file_name: file.name } });
      setSummary(s);
      setPreview(null);
      toast("Import complete");
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  return (
    <View style={{ gap: space.md }}>
      <Card style={{ gap: space.sm }}>
        <T v="h3">Bulk import customers, households & memberships</T>
        <T v="small" color={colors.muted}>One row per customer. Existing mobiles are updated, never duplicated. Rows with errors are skipped; valid rows still import.</T>
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <Button small icon="download" variant="secondary" title="Sample CSV" onPress={() => Linking.openURL(`${BACKEND_URL}/api/admin/csv/sample`)} testID="admin-csv-sample-button" />
          <Button small icon="upload" title={file ? "Choose another file" : "Choose CSV file"} onPress={pick} testID="admin-csv-pick-button" />
        </View>
        {file ? <T v="caption" color={colors.muted}>File: {file.name}</T> : null}
      </Card>

      {busy && !preview ? <Loading label="Checking rows…" /> : null}
      {preview ? (
        <>
          <Card style={{ gap: space.sm }} testID="admin-csv-mapping">
            <T v="h3">Field mapping</T>
            <T v="caption" color={colors.muted}>Tap a field to choose which column in your file it reads from.</T>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
              {preview.fields.map((f: string) => (
                <Chip key={f} label={`${f} ← ${mapping[f] ?? (preview.headers.includes(f) ? f : "—")}`} selected={mapField === f} onPress={() => setMapField(mapField === f ? null : f)} testID={`admin-csv-field-${f}`} />
              ))}
            </View>
            {mapField ? (
              <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
                {["", ...preview.headers].map((h: string) => (
                  <Chip key={h || "none"} label={h || "Not in file"} onPress={() => { const m = { ...mapping, [mapField]: h }; setMapping(m); setMapField(null); runPreview(file!.text, file!.name, m); }} testID={`admin-csv-header-${h || "none"}`} />
                ))}
              </ScrollView>
            ) : null}
          </Card>
          <Card style={{ gap: space.sm }} testID="admin-csv-preview">
            <T v="h3">Preview</T>
            <Row label="Rows" value={String(preview.total)} />
            <Row label="Valid" value={String(preview.valid)} color={colors.success} testID="admin-csv-valid-count" />
            <Row label="With errors" value={String(preview.invalid)} color={preview.invalid ? colors.error : undefined} testID="admin-csv-invalid-count" />
            {preview.rows.slice(0, 50).map((r: any) => (
              <View key={r.row} style={{ padding: space.md, borderRadius: radius.md, backgroundColor: r.status === "ok" ? colors.surfaceTertiary : colors.errorSoft, gap: 2 }}>
                <T v="small" weight="bold">Row {r.row}: {r.data.name || "—"} · {r.data.mobile}</T>
                <T v="caption" color={colors.muted}>{r.actions.join(" · ")}</T>
                {r.errors.map((e: string) => <T key={e} v="caption" color={colors.error}>{e}</T>)}
              </View>
            ))}
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <T v="small" style={{ flex: 1 }}>Prepare activation invites for new customers</T>
              <Switch value={invites} onValueChange={setInvites} trackColor={{ true: colors.brandPrimary, false: colors.border }} testID="admin-csv-invites-switch" />
            </View>
            <Button testID="admin-csv-import-button" title={`Import ${preview.valid} valid row(s)`} disabled={!preview.valid} loading={busy} onPress={commit} />
          </Card>
        </>
      ) : null}

      {summary ? (
        <Card tone="sage" style={{ gap: 4 }} testID="admin-csv-summary">
          <T v="h3">Import summary</T>
          <Row label="Customers created" value={String(summary.customers_created)} />
          <Row label="Customers updated" value={String(summary.customers_updated)} />
          <Row label="Households created" value={String(summary.households_created)} />
          <Row label="Memberships created" value={String(summary.memberships_created)} />
          <Row label="Rows skipped" value={String(summary.skipped)} />
          {summary.errors.map((e: any) => <T key={e.row} v="caption" color={colors.error}>Row {e.row}: {e.errors.join(", ")}</T>)}
          {summary.invites?.length ? <T v="small" weight="bold" style={{ marginTop: space.sm }}>Send activation invites</T> : null}
          {summary.invites?.map((inv: any, i: number) => (
            <Button key={i} small variant="light" icon="message-circle" title={`WhatsApp invite ${i + 1}`} onPress={() => Linking.openURL(inv.whatsapp_url)} testID={`admin-csv-invite-${i}`} />
          ))}
        </Card>
      ) : null}

      <T v="h3">Import history</T>
      {logs.error ? <ErrorView message={logs.error} onRetry={logs.load} /> : !logs.data ? <Loading /> : !logs.data.length ? <Empty icon="file-text" title="No imports yet" /> : logs.data.map((l) => (
        <Card key={l.id} style={{ gap: 2 }}>
          <T v="small" weight="bold">{l.file_name} · {l.rows} rows</T>
          <T v="caption" color={colors.muted}>{new Date(l.created_at).toLocaleString("en-IN")} by {l.admin_name} · +{l.customers_created} customers, {l.customers_updated} updated, {l.memberships_created} memberships, {l.skipped} skipped</T>
        </Card>
      ))}
    </View>
  );
}

const RULE_LABEL: Record<string, [string, string]> = {
  visit_due: ["Visit due / unused entitlement", "days_after_start"],
  upcoming_booking: ["Upcoming booking", "hours_before"],
  renewal: ["Renewal reminder", "days_before"],
  complimentary: ["Complimentary service available", "days_after_start"],
};

function PushCard() {
  const { colors } = useTheme();
  const st = useLoad<any>("/admin/push/status", []);
  const [busy, setBusy] = useState(false);
  const test = async () => {
    setBusy(true);
    try { const r = await api("/admin/push/test", { method: "POST" }); toast(r.message); st.load(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  if (!st.data) return null;
  const on = st.data.firebase_ready;
  return (
    <Card style={{ gap: space.sm }} testID="admin-push-card">
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <T v="h3" style={{ flex: 1 }}>Push notifications</T>
        <Badge label={on ? "Firebase connected" : "Firebase not set up"} status={on ? "active" : "paused"} />
      </View>
      {on ? (
        <>
          <Row label="Project" value={st.data.project_id} />
          <Row label="Registered phones" value={String(st.data.devices)} />
          <Row label="Your phones" value={String(st.data.my_devices)} />
          <Button small variant="secondary" title="Send a test to my phone" loading={busy} onPress={test} style={{ alignSelf: "flex-start" }} testID="admin-push-test" />
        </>
      ) : <T v="small" color={colors.muted}>Add the Firebase service account to the server (FIREBASE_SERVICE_ACCOUNT_JSON) and push notifications start going through Firebase. Until then the old push relay is used. In-app notifications always work.</T>}
    </Card>
  );
}

function LaunchSwitches({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const q = useLoad<any>("/admin/features", [tick]);
  const [busy, setBusy] = useState(false);
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  const flip = async (k: string, v: boolean) => {
    setBusy(true);
    try { await api("/admin/features", { method: "PUT", body: { [k]: v } }); toast(v ? "Turned on" : "Turned off"); q.load(); }
    catch (e: any) { toast(e.message || "Could not change"); } finally { setBusy(false); }
  };
  return (
    <Card style={{ gap: space.md }}>
      <T v="h3">Launch features</T>
      <T v="small" color={colors.muted}>Phase 1 is one-time services and membership. Turn these on for phase 2. The apps pick it up within a minute, no update needed.</T>
      {Object.entries(q.data.labels as Record<string, string>).map(([k, label]) => (
        <View key={k} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <T style={{ flex: 1 }}>{label}</T>
          <Switch value={!!q.data.features[k]} disabled={busy} onValueChange={(v) => flip(k, v)} testID={`feature-${k}`} />
        </View>
      ))}
      <T v="caption" color={colors.muted}>Vendor marketplace needs Tez AI. Turning Tez AI off turns the marketplace off too.</T>
    </Card>
  );
}

export function TezSection({ tick }: P) {
  const { colors } = useTheme();
  const s = useLoad<any>("/admin/settings", [tick]);
  const t = useLoad<any>("/admin/tez", [tick]);
  const audit = useLoad<any[]>("/admin/audit", [tick]);
  const [f, setF] = useState<any>(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    if (s.data) setF({ ...s.data, custom_membership: JSON.stringify(s.data.custom_membership || {}, null, 1), slot_times: s.data.slot_times.join(", "), blocked_dates: (s.data.blocked_dates || []).join(", "), knowledge: (s.data.knowledge || []).map((k: any) => `${k.q} | ${k.a}`).join("\n") });
  }, [s.data]);
  if (s.error) return <ErrorView message={s.error} onRetry={s.load} />;
  if (!f) return <Loading />;
  const set = (k: string) => (v: any) => setF((p: any) => ({ ...p, [k]: v }));
  const setRule = (i: number, k: string, v: any) => setF((p: any) => ({ ...p, reminder_rules: p.reminder_rules.map((r: any, j: number) => (j === i ? { ...r, [k]: v } : r)) }));

  const save = async () => {
    setSaving(true);
    try {
      let cm = {};
      try { cm = JSON.parse(f.custom_membership || "{}"); } catch { throw new Error("Custom membership rules: invalid JSON"); }
      const body = {
        ...f,
        custom_membership: cm,
        slot_times: f.slot_times.split(",").map((x: string) => x.trim()).filter(Boolean),
        blocked_dates: f.blocked_dates.split(",").map((x: string) => x.trim()).filter(Boolean),
        knowledge: f.knowledge.split("\n").filter((l: string) => l.includes("|")).map((l: string) => ({ q: l.split("|")[0].trim(), a: l.split("|").slice(1).join("|").trim() })),
        travel_buffer_mins: Number(f.travel_buffer_mins) || 0, sell_target_pct: Number(f.sell_target_pct) || 100,
        member_reserved_partners: Number(f.member_reserved_partners ?? 1) || 0, member_reserve_pct: Number(f.member_reserve_pct ?? 15) || 0,
        full_time_bonus: Number(f.full_time_bonus ?? 20) || 0, part_time_lead_hours: Number(f.part_time_lead_hours ?? 24) || 0,
        part_time_no_show_penalty: Number(f.part_time_no_show_penalty ?? 30) || 0, part_time_late_penalty: Number(f.part_time_late_penalty ?? 10) || 0,
        part_time_block_no_shows: Number(f.part_time_block_no_shows ?? 2) || 0, part_time_accept_mins: Number(f.part_time_accept_mins ?? 30) || 0,
        slot_capacity: Number(f.slot_capacity) || 1, booking_days_ahead: Number(f.booking_days_ahead) || 7, min_lead_hours: Number(f.min_lead_hours) || 0,
        cancel_cutoff_hours: Number(f.cancel_cutoff_hours) || 0, reschedule_cutoff_hours: Number(f.reschedule_cutoff_hours) || 0,
        platform_fee: Number(f.platform_fee) || 0, platform_fee_gst_rate: Number(f.platform_fee_gst_rate) || 0,
      };
      s.setData(await api("/admin/settings", { method: "PUT", body }));
      toast("Settings saved");
    } catch (e: any) { toast(e.message, "error"); } finally { setSaving(false); }
  };
  const run = async () => {
    try { const r = await api("/admin/reminders/run", { method: "POST" }); toast(`${r.sent} reminder(s) sent`); t.load(); } catch (e: any) { toast(e.message, "error"); }
  };

  return (
    <View style={{ gap: space.md }}>
      <LaunchSwitches tick={tick} />
      <PushCard />
      {t.data ? (
        <Card tone="sage" style={{ gap: 2 }} testID="admin-tez-stats">
          <T v="h3">Tez performance</T>
          <Row label="Members using Tez" value={String(t.data.members_using)} />
          <Row label="Questions asked" value={String(t.data.messages_total)} />
          <Row label="WhatsApp handoffs" value={String(t.data.handoffs_total)} />
          <Row label="Reminders sent" value={String(t.data.reminders_sent)} />
        </Card>
      ) : null}
      <Card style={{ gap: space.md }}>
        <T v="h3">Concierge</T>
        <Input testID="admin-settings-whatsapp" label="WhatsApp concierge number (with country code)" value={f.whatsapp_number} onChangeText={set("whatsapp_number")} placeholder="+91 98xxxxxxx" keyboardType="phone-pad" />
        <Input label="Concierge hours" value={f.concierge_hours} onChangeText={set("concierge_hours")} />
        <Input label="Welcome message" value={f.concierge_intro} onChangeText={set("concierge_intro")} multiline />
        <Input label="Knowledge (one per line: question | answer)" value={f.knowledge} onChangeText={set("knowledge")} multiline />
        <Input label="Support phone" value={f.support_phone} onChangeText={set("support_phone")} keyboardType="phone-pad" />
        <Input label="Support email" value={f.support_email} onChangeText={set("support_email")} autoCapitalize="none" />
      </Card>
      <Card style={{ gap: space.md }}>
        <T v="h3">Reminder rules</T>
        {f.reminder_rules.map((r: any, i: number) => {
          const [label, timingKey] = RULE_LABEL[r.type] || [r.type, "days_before"];
          return (
            <View key={r.type} style={{ gap: space.sm, paddingBottom: space.md, borderBottomWidth: 1, borderBottomColor: colors.divider }}>
              <View style={{ flexDirection: "row", alignItems: "center" }}>
                <T v="small" weight="bold" style={{ flex: 1 }}>{label}</T>
                <Switch testID={`admin-rule-${r.type}-enabled`} value={!!r.enabled} onValueChange={(v) => setRule(i, "enabled", v)} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
              </View>
              <View style={{ flexDirection: "row", gap: space.sm }}>
                <View style={{ flex: 1 }}><Input label={timingKey.replace(/_/g, " ")} value={String(r[timingKey] ?? "")} onChangeText={(v) => setRule(i, timingKey, Number(v.replace(/\D/g, "")) || 0)} keyboardType="number-pad" /></View>
                <View style={{ flex: 1 }}><Input label="Max per period" value={String(r.max_per_period ?? 1)} onChangeText={(v) => setRule(i, "max_per_period", Number(v.replace(/\D/g, "")) || 1)} keyboardType="number-pad" /></View>
              </View>
              <Input label="Title" value={r.title} onChangeText={(v) => setRule(i, "title", v)} />
              <Input label="Message ({name}, {plan}, {remaining}, {end_date}, {service}, {date}, {slot})" value={r.body} onChangeText={(v) => setRule(i, "body", v)} multiline />
              <View style={{ flexDirection: "row", alignItems: "center" }}>
                <T v="small" style={{ flex: 1 }}>Also send as phone push</T>
                <Switch value={(r.channels || []).includes("push")} onValueChange={(v) => setRule(i, "channels", v ? ["in_app", "push"] : ["in_app"])} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
              </View>
            </View>
          );
        })}
        <Button small variant="secondary" title="Run reminders now" onPress={run} testID="admin-run-reminders-button" />
      </Card>
      <Card style={{ gap: space.md }} testID="admin-custom-membership-card">
        <T v="h3">Custom membership builder rules</T>
        <T v="caption" color={colors.muted}>JSON overrides. Keys: enabled, service_ids, frequencies [key,label,visits_per_month], commitments [months,label,discount_pct], billing ["monthly","upfront"], upfront_extra_discount_pct, member_discount_pct, max_units, products [id,name,price_per_month], complimentary [name,description,min_monthly_value], terms. Empty = defaults.</T>
        <Input testID="admin-custom-membership-json" value={f.custom_membership} onChangeText={set("custom_membership")} multiline autoCapitalize="none" autoCorrect={false} />
      </Card>
      <Card style={{ gap: space.md }}>
        <T v="h3">Booking availability & rules</T>
        <Input testID="admin-settings-slots" label="Slot start times (comma separated, 24h)" value={f.slot_times} onChangeText={set("slot_times")} />
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <View style={{ flex: 1 }}><Input label="Bookings per slot" value={String(f.slot_capacity)} onChangeText={set("slot_capacity")} keyboardType="number-pad" /></View>
          <View style={{ flex: 1 }}><Input label="Days bookable ahead" value={String(f.booking_days_ahead)} onChangeText={set("booking_days_ahead")} keyboardType="number-pad" /></View>
        </View>
        <View style={{ flexDirection: "row", gap: space.sm }} testID="admin-settings-capacity">
          <View style={{ flex: 1 }}><Input label="Travel gap after each job (min)" value={String(f.travel_buffer_mins ?? 30)} onChangeText={set("travel_buffer_mins")} keyboardType="number-pad" /></View>
          <View style={{ flex: 1 }}><Input label="Sell up to (% of partner time)" value={String(f.sell_target_pct ?? 80)} onChangeText={set("sell_target_pct")} keyboardType="number-pad" /></View>
        </View>
        <T v="caption" color={colors.muted}>With partners set up, slots come from real partner time. The gap keeps travel between jobs, and the % keeps the rest of each day free for overruns, no-shows and same-day changes. 100 sells everything.</T>
        <T v="label" color={colors.muted}>MEMBERS FIRST</T>
        <View style={{ flexDirection: "row", gap: space.sm }} testID="admin-settings-members-first">
          <View style={{ flex: 1 }}><Input label="Partners held for members at every slot" value={String(f.member_reserved_partners ?? 1)} onChangeText={set("member_reserved_partners")} keyboardType="number-pad" /></View>
          <View style={{ flex: 1 }}><Input label="Share of each day kept for members (%)" value={String(f.member_reserve_pct ?? 15)} onChangeText={set("member_reserve_pct")} keyboardType="number-pad" /></View>
        </View>
        <T v="caption" color={colors.muted}>Regular customers can't book the last held partner or the reserved share of a day, so a member always finds a slot. If a member still ends up with no free partner, a regular customer's job is moved to another partner at the same time, and only if that is impossible is the team alerted straight away.</T>
        <T v="label" color={colors.muted}>FULL-TIME AND PART-TIME PARTNERS</T>
        <View style={{ flexDirection: "row", gap: space.sm }} testID="admin-settings-mix">
          <View style={{ flex: 1 }}><Input label="Full-time bonus (score)" value={String(f.full_time_bonus ?? 20)} onChangeText={set("full_time_bonus")} keyboardType="number-pad" /></View>
          <View style={{ flex: 1 }}><Input label="Part-timers need notice (hours)" value={String(f.part_time_lead_hours ?? 24)} onChangeText={set("part_time_lead_hours")} keyboardType="number-pad" /></View>
        </View>
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <View style={{ flex: 1 }}><Input label="Part-timer no-show penalty" value={String(f.part_time_no_show_penalty ?? 30)} onChangeText={set("part_time_no_show_penalty")} keyboardType="number-pad" /></View>
          <View style={{ flex: 1 }}><Input label="Part-timer late penalty" value={String(f.part_time_late_penalty ?? 10)} onChangeText={set("part_time_late_penalty")} keyboardType="number-pad" /></View>
        </View>
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <View style={{ flex: 1 }}><Input label="No-shows (60 days) before no new jobs" value={String(f.part_time_block_no_shows ?? 2)} onChangeText={set("part_time_block_no_shows")} keyboardType="number-pad" /></View>
          <View style={{ flex: 1 }}><Input label="Part-timer must accept within (min)" value={String(f.part_time_accept_mins ?? 30)} onChangeText={set("part_time_accept_mins")} keyboardType="number-pad" /></View>
        </View>
        <T v="caption" color={colors.muted}>Full-time partners are given jobs first so salaried hours are used. Part-timers only get jobs with this much notice, lose more score for no-shows and lateness, are skipped after repeated no-shows, and lose a job they don't accept in time. Members' jobs use part-timers only as a last resort. Use 0 to switch a rule off.</T>
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <View style={{ flex: 1 }}><Input label="Min lead (hours)" value={String(f.min_lead_hours)} onChangeText={set("min_lead_hours")} keyboardType="number-pad" /></View>
          <View style={{ flex: 1 }}><Input label="Cancel cut-off (h)" value={String(f.cancel_cutoff_hours)} onChangeText={set("cancel_cutoff_hours")} keyboardType="number-pad" /></View>
          <View style={{ flex: 1 }}><Input label="Reschedule cut-off (h)" value={String(f.reschedule_cutoff_hours)} onChangeText={set("reschedule_cutoff_hours")} keyboardType="number-pad" /></View>
        </View>
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <View style={{ flex: 1 }}><Input testID="admin-settings-platform-fee" label="Platform fee for non-members (₹)" value={String(f.platform_fee ?? 0)} onChangeText={set("platform_fee")} keyboardType="decimal-pad" /></View>
          <View style={{ flex: 1 }}><Input label="Platform fee GST %" value={String(f.platform_fee_gst_rate ?? 0)} onChangeText={set("platform_fee_gst_rate")} keyboardType="decimal-pad" /></View>
        </View>
        <Input label="Blocked dates (YYYY-MM-DD, comma separated)" value={f.blocked_dates} onChangeText={set("blocked_dates")} />
        <T v="h3">GST invoice details</T>
        <Input testID="admin-settings-business-name" label="Business legal name" value={f.business_name} onChangeText={set("business_name")} />
        <Input testID="admin-settings-gstin" label="GSTIN" value={f.business_gstin} onChangeText={set("business_gstin")} autoCapitalize="characters" />
        <Input testID="admin-settings-business-address" label="Registered address" value={f.business_address} onChangeText={set("business_address")} multiline />
        <Input label="Terms of service" value={f.terms_text} onChangeText={set("terms_text")} multiline />
        <Input label="Privacy policy" value={f.privacy_text} onChangeText={set("privacy_text")} multiline />
      </Card>
      <Button testID="admin-settings-save-button" title="Save settings" loading={saving} onPress={save} />
      <T v="h3">Recent WhatsApp handoffs</T>
      {!t.data ? <Loading /> : !t.data.handoffs.length ? <Empty icon="message-circle" title="No conversations yet" /> : t.data.handoffs.slice(0, 20).map((h: any) => (
        <Card key={h.id} style={{ gap: 2 }}>
          <T v="small" weight="bold">{h.customer_name}</T>
          <T v="small">{h.text}</T>
          <T v="caption" color={colors.muted}>{new Date(h.created_at).toLocaleString("en-IN")}</T>
        </Card>
      ))}
      <T v="h3">Audit log</T>
      {(audit.data || []).slice(0, 25).map((a) => (
        <View key={a.id} style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
          <Badge label={a.action.replace(/_/g, " ")} />
          <T v="caption" color={colors.muted} style={{ flex: 1 }}>{a.actor_name} · {new Date(a.created_at).toLocaleString("en-IN")}</T>
        </View>
      ))}
    </View>
  );
}

const NEED_LABEL: Record<string, string> = { daily_cleaning: "Daily cleaning", washrooms: "Washrooms", pantry: "Pantry", deep_clean: "Deep clean", pest: "Pest control", helpers: "Helpers", not_sure: "Not sure" };

export function OfficeLeadsSection({ tick, go }: P) {
  const { colors } = useTheme();
  const q = useLoad<{ leads: any[]; statuses: string[] }>("/admin/office-leads", [tick]);
  const [note, setNote] = useState<Record<string, string>>({});
  const convert = async (id: string) => {
    try { const r = await api<{ created: boolean }>(`/admin/office-leads/${id}/convert`, { method: "POST", body: {} }); toast(r.created ? "Client created. Find it under Clients & sites." : "Already a client. Find it under Clients & sites."); q.load(); go("clients"); }
    catch (e: any) { toast(e.message, "error"); }
  };
  const save = async (id: string, body: any) => {
    try { await api(`/admin/office-leads/${id}`, { body }); setNote((n) => ({ ...n, [id]: "" })); q.load(); }
    catch (e: any) { toast(e.message, "error"); }
  };
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  if (!q.data.leads.length) return <Empty icon="building" title="No office enquiries yet" text="Enquiries from the TezHelp for offices page appear here." />;
  return (
    <View style={{ gap: space.md }}>
      {q.data.leads.map((l) => (
        <Card key={l.id} style={{ gap: space.sm }} testID={`office-lead-${l.id}`}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}>
            <T v="h3" style={{ flex: 1 }}>{l.company}</T>
            <Badge label={l.status.replace("_", " ")} />
          </View>
          <T color={colors.muted}>{l.contact_name} · {l.mobile} · {l.area} · team {l.size}</T>
          {l.segment && l.segment !== "Office" ? <T v="small" weight="bold">{l.segment}</T> : null}
          {l.plan ? <T v="small">Interested in: {l.plan}</T> : null}
          {l.estimate ? <T v="caption" color={colors.muted}>Calculator: {l.estimate}</T> : null}
          {l.email ? <T v="caption" color={colors.muted}>{l.email}</T> : null}
          {l.needs?.length ? <T v="small">{l.needs.map((n: string) => NEED_LABEL[n] || n).join(", ")}</T> : null}
          {l.note ? <T v="small" color={colors.muted}>“{l.note}”</T> : null}
          <T v="caption" color={colors.muted}>{new Date(l.created_at).toLocaleString("en-IN")}</T>
          {(l.notes || []).map((n: any, i: number) => <T key={i} v="caption" color={colors.muted}>{n.by}: {n.text}</T>)}
          <View style={{ flexDirection: "row", gap: space.xs, flexWrap: "wrap" }}>
            <Button small icon="building" title={l.client_id ? "Open client" : "Make client"} onPress={() => convert(l.id)} testID={`office-lead-${l.id}-convert`} />
            <Button small variant="light" icon="phone" title="Call" onPress={() => Linking.openURL(`tel:+91${l.mobile}`)} />
            <Button small variant="light" icon="message-circle" title="WhatsApp" onPress={() => Linking.openURL(`https://wa.me/91${l.mobile}`)} />
            {q.data!.statuses.filter((s) => s !== l.status).map((s) => <Chip key={s} label={s.replace("_", " ")} onPress={() => save(l.id, { status: s })} testID={`office-lead-${l.id}-${s}`} />)}
          </View>
          <Input placeholder="Add a note" value={note[l.id] || ""} onChangeText={(v) => setNote((n) => ({ ...n, [l.id]: v }))} onSubmitEditing={() => note[l.id]?.trim() && save(l.id, { note: note[l.id] })} />
          {note[l.id]?.trim() ? <Button small title="Save note" onPress={() => save(l.id, { note: note[l.id] })} /> : null}
        </Card>
      ))}
    </View>
  );
}
