import React, { useCallback, useEffect, useState } from "react";
import { Alert, Linking, Platform, ScrollView, View } from "react-native";
import { useFocusEffect, useLocalSearchParams } from "expo-router";
import * as ImagePicker from "expo-image-picker";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, BACKEND_URL, fmtDate, fmtSlot, loadToken, money } from "@/src/api";
import { PhotoStrip, progressLabel } from "@/src/components/Partner";
import { mark, tr, useT } from "@/src/i18n";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, ErrorView, Header, Input, Loading, Row, Sheet, T, toast } from "@/src/ui";
import { uploadForm } from "@/src/utils/upload";

const NEXT: Record<string, { step: string; title: string; icon: string }> = {
  assigned: { step: "on_the_way", title: mark("I'm on the way"), icon: "navigation" },
  on_the_way: { step: "arrived", title: mark("I've reached the customer's home"), icon: "map-pin" },
  arrived: { step: "started", title: mark("Start job"), icon: "play" },
  started: { step: "completed", title: mark("Mark job completed"), icon: "check" },
};
const XSTATUS: Record<string, string> = { pending_admin: mark("Waiting for TezHelp to approve"), pending_customer: mark("Waiting for the customer"), paid: mark("Approved and paid"), declined: mark("Customer declined"), rejected: mark("Not approved"), cancelled: mark("Cancelled") };

function confirmDone(onYes: () => void) {
  const msg = tr("Make sure the job is finished and after photos are added.");
  if (Platform.OS === "web") { if (window.confirm(`${tr("Mark job completed?")}\n\n${msg}`)) onYes(); return; }
  Alert.alert(tr("Mark job completed?"), msg, [{ text: tr("Not yet"), style: "cancel" }, { text: tr("Completed"), onPress: onYes }]);
}

export default function PartnerJob() {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const { id } = useLocalSearchParams<{ id: string }>();
  const [j, setJ] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [blocked, setBlocked] = useState(false);
  const [pick, setPick] = useState<"before" | "after" | null>(null);
  const [declining, setDeclining] = useState(false);
  const [why, setWhy] = useState("");
  const [otp, setOtp] = useState("");
  const [xOpen, setXOpen] = useState(false);
  const [cat, setCat] = useState<any>(null);
  const [picked, setPicked] = useState<{ kind: string; ref_id: string; qty: number; name: string }[]>([]);
  const [custom, setCustom] = useState({ name: "", price: "" });
  const [xNote, setXNote] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const all = await api("/partner/jobs");
      const found = [...all.today, ...all.upcoming, ...all.recent].find((x: any) => x.id === id);
      if (!found) throw new Error(t("This job is no longer assigned to you."));
      setJ(found);
    } catch (e: any) { setError(e.message); }
  }, [id]);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  useEffect(() => { const t = setInterval(load, 15000); return () => clearInterval(t); }, [load]);   // extras and the customer's reply show up without a refresh

  const base = j?.kind === "lead" ? `/partner/leads/${id}` : `/partner/jobs/${id}`;
  const otpLen = j?.otp_len || 4;
  const step = async (s: string) => {
    setBusy(s);
    try {
      const out = await api(`${base}/progress`, { body: { step: s, otp: s === "started" ? otp.trim() : undefined } });
      setJ((x: any) => ({ ...x, ...out })); setOtp(""); toast(t("Customer updated")); load();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };

  const openExtra = async () => {
    setXOpen(true); setPicked([]); setCustom({ name: "", price: "" }); setXNote("");
    if (!cat) { try { setCat(await api(`/partner/jobs/${id}/extras/catalogue`)); } catch (e: any) { toast(e.message, "error"); } }
  };
  const toggle = (kind: string, ref_id: string, name: string) =>
    setPicked((p) => (p.some((x) => x.ref_id === ref_id) ? p.filter((x) => x.ref_id !== ref_id) : [...p, { kind, ref_id, qty: 1, name }]));
  const sendExtra = async () => {
    const items: any[] = picked.map((x) => ({ kind: x.kind, ref_id: x.ref_id, qty: x.qty }));
    if (custom.name.trim() && Number(custom.price) > 0) items.push({ kind: "custom", name: custom.name.trim(), price: Number(custom.price), qty: 1 });
    if (!items.length) { toast(t("Choose something to add"), "error"); return; }
    setBusy("extra");
    try { await api(`/partner/jobs/${id}/extras`, { body: { items, note: xNote } }); toast(items.some((i) => i.kind === "custom") ? t("Sent to TezHelp for approval") : t("Sent to the customer")); setXOpen(false); load(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const [lx, setLx] = useState({ title: "", amount: "", note: "" });
  const sendLeadExtra = async () => {
    setBusy("extra");
    try {
      const x = await api(`/partner/leads/${id}/extras`, { body: { title: lx.title.trim(), amount_inr: Number(lx.amount), note: lx.note.trim() } });
      toast(x.status === "pending_admin" ? t("Sent to TezHelp to check first") : t("Sent to the customer")); setXOpen(false); setLx({ title: "", amount: "", note: "" }); load();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const cancelExtra = async (xid: string) => {
    try { await api(`${base}/extras/${xid}/cancel`, { method: "POST" }); load(); } catch (e: any) { toast(e.message, "error"); }
  };

  const accept = async () => {
    setBusy("accept");
    try { setJ(await api(`${base}/accept`, { method: "POST" })); toast(t("Job accepted")); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const decline = async () => {
    setBusy("decline");
    try { await api(`${base}/decline`, { method: "POST", body: { reason: why } }); toast(t("Thanks, we'll find someone else")); setError(t("This job is no longer assigned to you.")); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };

  // Before/after photos: take one with the camera, or pick up to 5 from the gallery in one go (the job holds 12 in all)
  const addPhotos = async (kind: "before" | "after", source: "camera" | "gallery") => {
    setPick(null);
    const room = 12 - (j?.photos || []).length;
    if (room <= 0) { toast(t("Up to 12 photos per job."), "error"); return; }
    if (source === "camera" && Platform.OS !== "web") {
      let perm = await ImagePicker.getCameraPermissionsAsync();
      if (!perm.granted && perm.canAskAgain) perm = await ImagePicker.requestCameraPermissionsAsync();
      if (!perm.granted) { setBlocked(!perm.canAskAgain); toast(t("Allow camera access to add job photos."), "error"); return; }
    }
    const limit = Math.min(5, room);
    const res = source === "camera"
      ? await ImagePicker.launchCameraAsync({ mediaTypes: ["images"], quality: 0.7 })
      : await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 0.7, allowsMultipleSelection: true, selectionLimit: limit });
    if (res.canceled || !res.assets?.length) return;
    const assets = res.assets.slice(0, limit);
    setBusy(kind);
    let added = 0;
    try {
      const token = await loadToken();
      if (!token) throw new Error(t("Please sign in again."));
      for (const a of assets) {
        const r = await uploadForm(`${BACKEND_URL}/api${base}/photos?kind=${kind}`, {
          headers: { Authorization: `Bearer ${token}` }, files: { file: { uri: a.uri, name: a.fileName ?? "job.jpg", mimeType: a.mimeType ?? "image/jpeg" } },
        });
        const body = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(body.detail || t("Upload failed"));
        setJ((x: any) => ({ ...x, photos: [...(x.photos || []), body] }));
        added += 1;
      }
      toast(added > 1 ? t("{n} photos added", { n: added }) : t("Photo added"));
    } catch (e: any) {
      toast(added ? `${t("{n} photos added", { n: added })}. ${e.message}` : e.message, "error");
    } finally { setBusy(""); }
  };

  if (error) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title={t("Job")} /><ErrorView message={error} onRetry={load} /></View>;
  if (!j) return <Loading />;
  const next = j.status !== "completed" && j.ack !== "pending" ? NEXT[j.progress || "assigned"] : null;
  const tel = j.customer_mobile?.replace(/\s/g, "");
  const future = j.date > new Date().toLocaleDateString("en-CA");
  const has = (k: string) => (j.photos || []).some((p: any) => p.kind === k);
  const atDoor = ["arrived", "started"].includes(j.progress || "") && j.status !== "completed";
  const waiting = (j.extras || []).some((x: any) => ["pending_admin", "pending_customer"].includes(x.status));
  const blockedBy = next?.step === "started" ? (!has("before") ? t("Add a before photo first.") : otp.trim().length !== otpLen ? t("Ask the customer for their {n}-digit start code.", { n: otpLen }) : j.otp_locked ? t("Code locked. Ask the customer to make a new one.") : "")
    : next?.step === "completed" ? (!has("after") ? t("Add an after photo first.") : waiting ? t("Extra work is still waiting for approval.") : "") : "";

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={j.service_name} subtitle={`${fmtDate(j.date)} · ${fmtSlot(j.slot)}`} />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        {j.ack === "pending" ? (
          <Card style={{ gap: space.sm, borderColor: colors.brandPrimary }} testID="partner-job-ack">
            <T v="h3">{t("Can you take this job?")}</T>
            <T v="small" color={colors.muted}>{t("The customer is told you're confirmed once you accept. If you can't make it, tell us now so we can find someone else.")}</T>
            {declining ? (
              <>
                <Input label={t("Why can't you do it?")} value={why} onChangeText={setWhy} maxLength={200} testID="partner-decline-reason" />
                <View style={{ flexDirection: "row", gap: space.sm }}>
                  <Button small variant="danger" title={t("Send")} disabled={why.trim().length < 3} loading={busy === "decline"} onPress={decline} testID="partner-decline-send" />
                  <Button small variant="ghost" title={t("Back")} onPress={() => setDeclining(false)} />
                </View>
              </>
            ) : (
              <View style={{ flexDirection: "row", gap: space.sm }}>
                <Button title={t("Accept job")} loading={busy === "accept"} onPress={accept} style={{ flex: 1 }} testID="partner-accept" />
                <Button variant="outline" title={t("Can't do it")} onPress={() => setDeclining(true)} testID="partner-decline" />
              </View>
            )}
          </Card>
        ) : null}
        <Card style={{ gap: space.sm }} testID="partner-job-customer">
          <View style={{ flexDirection: "row", alignItems: "center" }}>
            <T v="h3" style={{ flex: 1 }}>{j.customer_name}</T>
            <Badge label={progressLabel(t, j.progress, j.status)} status={j.status === "completed" ? "completed" : "active"} />
          </View>
          {j.address ? <T v="small">{j.address}</T> : null}
          {j.access_instructions ? <T v="small" color={colors.muted}>Access: {j.access_instructions}</T> : null}
          {j.preferences ? <T v="small" color={colors.muted}>Preferences: {j.preferences}</T> : null}
          {j.notes ? <T v="small" color={colors.muted}>{t("Note")}: {j.notes}</T> : null}
          {tel ? <Button icon="phone" title={t("Call {name}", { name: j.customer_name.split(" ")[0] })} variant="outline" onPress={() => Linking.openURL(`tel:${tel}`)} testID="partner-call-button" /> : null}
          {j.map_url ? <Button icon="navigation" title={t("Navigate to the home")} variant="secondary" onPress={() => Linking.openURL(j.map_url)} testID="partner-navigate-button" /> : null}
          {j.map_url && j.map_precise === false ? <T v="caption" color={colors.muted} testID="partner-no-pin-hint">{t("No exact map pin for this home. Check the address above, and call the customer if the map looks wrong.")}</T> : null}
          {j.contact_hidden ? <T v="caption" color={colors.muted}>{t("For privacy, the customer's phone number and address are removed once the job is completed.")}</T> : null}
        </Card>
        {j.breakup ? (
          <Card style={{ gap: space.sm }} testID="partner-job-breakup">
            <T v="h3">{t("Job amount")}</T>
            {j.breakup.lines.map((l: any, i: number) => <Row key={i} label={`${l.name}${l.qty > 1 ? ` × ${l.qty}` : ""}${l.covered ? ` (${t("covered by plan")})` : ""}`} value={l.covered ? t("Included") : money(l.amount)} />)}
            <Row label={t("Subtotal")} value={money(j.breakup.subtotal)} />
            <Row label={t("GST")} value={money(j.breakup.gst)} />
            <Row label={t("Total")} value={money(j.breakup.total)} />
            <T v="caption" color={colors.muted}>{t("Includes any extra work the customer approved. Platform fee not shown.")}</T>
          </Card>
        ) : null}
        <Card style={{ gap: 2 }}>
          <T v="h3">{t("Job")}</T>
          <Row label={t("Booking")} value={j.code} />
          <Row label={t("Duration")} value={t("{n} min", { n: j.duration_mins })} />
          {j.incentive?.amount > 0 && !j.pay ? <Row label={t("Incentive on this job")} value={t("{n} × {rate} = {amount}", { n: j.incentive.units, rate: money(j.incentive.per_unit), amount: money(j.incentive.amount) })} color={colors.success} testID="partner-incentive" /> : null}
          {j.pay > 0 && j.incentive ? <Row label={t("Incentive earned")} value={money(j.pay)} color={colors.success} testID="partner-incentive-earned" /> : null}
          {(j.lines || []).filter((l: any) => l.kind !== "platform_fee").map((l: any) => <Row key={l.name} label={l.name} value={l.qty > 1 ? `× ${l.qty}` : ""} />)}
        </Card>
        <Card style={{ gap: space.md }} testID="partner-job-photos">
          <T v="h3">{t("Before / after photos")}</T>
          <PhotoStrip photos={j.photos} />
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Button icon="camera" variant="secondary" title={t("Before")} loading={busy === "before"} onPress={() => setPick(pick === "before" ? null : "before")} style={{ flex: 1 }} testID="partner-photo-before" />
            <Button icon="camera" variant="secondary" title={t("After")} loading={busy === "after"} onPress={() => setPick(pick === "after" ? null : "after")} style={{ flex: 1 }} testID="partner-photo-after" />
          </View>
          {pick ? (
            <View style={{ gap: space.sm }} testID="partner-photo-source">
              <T v="small" color={colors.muted}>{t("Adding {kind} photos", { kind: pick === "before" ? t("Before") : t("After") })}</T>
              <View style={{ flexDirection: "row", gap: space.sm }}>
                <Button icon="camera" title={t("Take photo")} onPress={() => addPhotos(pick, "camera")} style={{ flex: 1 }} testID="partner-photo-camera" />
                <Button icon="image" variant="outline" title={t("From gallery (up to 5)")} onPress={() => addPhotos(pick, "gallery")} style={{ flex: 1 }} testID="partner-photo-gallery" />
              </View>
            </View>
          ) : null}
          {blocked ? <Button small variant="outline" title={t("Open Settings")} onPress={() => Linking.openSettings()} testID="partner-photo-settings" /> : null}
        </Card>
        {j.progress === "arrived" && j.status !== "completed" ? (
          <Card style={{ gap: space.sm }} testID="partner-job-otp">
            <T v="h3">{t("Start code")}</T>
            <T v="small" color={colors.muted}>{t("Ask the customer for the 4-digit code shown in their TezHelp app. Take a before photo, then start.")}</T>
            <Input label={t("Customer's code")} value={otp} onChangeText={(v) => setOtp(v.replace(/\D/g, "").slice(0, otpLen))} keyboardType="number-pad" maxLength={otpLen} testID="partner-otp-input" />
          </Card>
        ) : null}
        {j.kind !== "lead" && (atDoor || (j.extras || []).length) ? (
          <Card style={{ gap: space.sm }} testID="partner-job-extras">
            <T v="h3">{t("Extra work")}</T>
            {(j.extras || []).map((x: any) => (
              <View key={x.id} style={{ gap: 2, paddingVertical: 4, borderBottomWidth: 1, borderBottomColor: colors.border }}>
                {x.lines.map((l: any) => <T key={l.name} v="small">{l.name}{l.qty > 1 ? ` × ${l.qty}` : ""}</T>)}
                <T v="small" weight="semibold">{money(x.total)} · {t(XSTATUS[x.status] || x.status)}</T>
                {["pending_admin", "pending_customer"].includes(x.status) ? <Button small variant="ghost" title={t("Cancel request")} onPress={() => cancelExtra(x.id)} style={{ alignSelf: "flex-start" }} /> : null}
              </View>
            ))}
            {atDoor ? <Button small variant="secondary" icon="plus" title={t("Add extra work or add-on")} onPress={openExtra} testID="partner-add-extra" /> : null}
            <T v="caption" color={colors.muted}>{t("The customer approves and pays in their app before you start any extra work.")}</T>
          </Card>
        ) : null}
        {j.kind === "lead" && (j.status === "in_progress" || (j.extras || []).length) ? (
          <Card style={{ gap: space.sm }} testID="partner-lead-extras">
            <T v="h3">{t("Extra work")}</T>
            {(j.extras || []).map((x: any) => (
              <View key={x.id} style={{ gap: 2, paddingVertical: 4, borderBottomWidth: 1, borderBottomColor: colors.border }}>
                <T v="small">{x.title}</T>
                <T v="small" weight="semibold">{money(x.amount_inr)} · {t(XSTATUS[x.status] || x.status)}</T>
                {["pending_admin", "pending_customer"].includes(x.status) ? <Button small variant="ghost" title={t("Cancel request")} onPress={() => cancelExtra(x.id)} style={{ alignSelf: "flex-start" }} /> : null}
              </View>
            ))}
            {j.status === "in_progress" ? <Button small variant="secondary" icon="plus" title={t("Ask for extra work")} onPress={() => setXOpen(true)} testID="partner-add-lead-extra" /> : null}
            <T v="caption" color={colors.muted}>{t("Quote your own price. The customer sees it next to the original job price and approves and pays in their app before you start. You get your quoted amount.")}</T>
          </Card>
        ) : null}
        {j.status === "completed" && j.review ? (
          <Card style={{ gap: 2 }} testID="partner-job-rating"><T v="h3">Customer rating: {j.review.rating} / 5</T>{j.review.comment ? <T v="small" color={colors.muted}>“{j.review.comment}”</T> : null}</Card>
        ) : null}
        {next && !future && blockedBy ? <T v="small" color={colors.muted} style={{ textAlign: "center" }} testID="partner-step-hint">{blockedBy}</T> : null}
        {next && future ? (
          <T v="small" color={colors.muted} style={{ textAlign: "center" }} testID="partner-job-future">You can start this job on {fmtDate(j.date)}.</T>
        ) : next ? <Button icon={next.icon as any} title={t(next.title)} loading={busy === next.step} disabled={!!blockedBy} onPress={() => (next.step === "completed" ? confirmDone(() => step("completed")) : step(next.step))} testID="partner-next-step" /> : j.status !== "completed" ? null : (
          <T v="small" color={colors.success} style={{ textAlign: "center" }} testID="partner-job-done">{t("Job completed. Great work!")}</T>
        )}
      </ScrollView>
      <Sheet visible={xOpen && j.kind === "lead"} onClose={() => setXOpen(false)} title={t("Ask for extra work")} testID="partner-lead-extra-sheet">
        <View style={{ gap: space.md }}>
          <Input label={t("What needs doing?")} value={lx.title} onChangeText={(v) => setLx({ ...lx, title: v })} maxLength={80} testID="lead-extra-title" />
          <Input label={t("Your price in ₹ (same basis as your quote)")} value={lx.amount} onChangeText={(v) => setLx({ ...lx, amount: v.replace(/[^0-9.]/g, "") })} keyboardType="decimal-pad" testID="lead-extra-amount" />
          <Input label={t("Why is it needed? (the customer reads this)")} value={lx.note} onChangeText={(v) => setLx({ ...lx, note: v })} maxLength={300} />
          <Button title={t("Send for approval")} disabled={lx.title.trim().length < 3 || !(Number(lx.amount) > 0)} loading={busy === "extra"} onPress={sendLeadExtra} testID="lead-extra-send" />
        </View>
      </Sheet>
      <Sheet visible={xOpen && j.kind !== "lead"} onClose={() => setXOpen(false)} title={t("Add extra work")} testID="partner-extra-sheet">
        <ScrollView style={{ maxHeight: 460 }} contentContainerStyle={{ gap: space.md }}>
          {!cat ? <Loading /> : (
            <>
              <T v="label" color={colors.muted}>{t("SERVICES")}</T>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                {cat.services.map((s: any) => <Chip key={s.id} label={`${s.name} · ${money(s.price)}`} selected={picked.some((x) => x.ref_id === s.id)} onPress={() => toggle("service", s.id, s.name)} />)}
              </View>
              <T v="label" color={colors.muted}>{t("ADD-ONS")}</T>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                {cat.addons.map((a: any) => <Chip key={a.id} label={`${a.name} · ${money(a.price)}`} selected={picked.some((x) => x.ref_id === a.id)} onPress={() => toggle("addon", a.id, a.name)} />)}
              </View>
              <T v="label" color={colors.muted}>{t("SOMETHING NOT LISTED")}</T>
              <Input label={t("What needs doing?")} value={custom.name} onChangeText={(v) => setCustom({ ...custom, name: v })} maxLength={80} testID="partner-extra-custom-name" />
              <Input label={t("Price in ₹ before GST (up to {max})", { max: money(cat.max_custom_price) })} value={custom.price} onChangeText={(v) => setCustom({ ...custom, price: v.replace(/[^0-9.]/g, "") })} keyboardType="decimal-pad" testID="partner-extra-custom-price" />
              <T v="caption" color={colors.muted}>{t("Anything not on the list is checked by TezHelp first, then the customer approves it.")}</T>
              <Input label={t("Note for the customer (optional)")} value={xNote} onChangeText={setXNote} maxLength={300} />
            </>
          )}
        </ScrollView>
        <Button title={t("Send for approval")} loading={busy === "extra"} onPress={sendExtra} testID="partner-extra-send" />
      </Sheet>
    </View>
  );
}
