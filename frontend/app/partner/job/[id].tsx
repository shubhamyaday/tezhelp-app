import React, { useCallback, useEffect, useState } from "react";
import { Alert, Linking, Platform, ScrollView, View } from "react-native";
import { useFocusEffect, useLocalSearchParams } from "expo-router";
import * as ImagePicker from "expo-image-picker";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, BACKEND_URL, fmtDate, fmtSlot, loadToken, money } from "@/src/api";
import { PhotoStrip, PROGRESS_LABEL } from "@/src/components/Partner";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, ErrorView, Header, Input, Loading, Row, Sheet, T, toast } from "@/src/ui";
import { uploadForm } from "@/src/utils/upload";

const NEXT: Record<string, { step: string; title: string; icon: string }> = {
  assigned: { step: "on_the_way", title: "I'm on the way", icon: "navigation" },
  on_the_way: { step: "arrived", title: "I've reached the customer's home", icon: "map-pin" },
  arrived: { step: "started", title: "Start job", icon: "play" },
  started: { step: "completed", title: "Mark job completed", icon: "check" },
};
const XSTATUS: Record<string, string> = { pending_admin: "Waiting for TezHelp to approve", pending_customer: "Waiting for the customer", paid: "Approved and paid", declined: "Customer declined", rejected: "Not approved", cancelled: "Cancelled" };

function confirmDone(onYes: () => void) {
  const msg = "Make sure the job is finished and after photos are added.";
  if (Platform.OS === "web") { if (window.confirm(`Mark job completed?\n\n${msg}`)) onYes(); return; }
  Alert.alert("Mark job completed?", msg, [{ text: "Not yet", style: "cancel" }, { text: "Completed", onPress: onYes }]);
}

export default function PartnerJob() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { id } = useLocalSearchParams<{ id: string }>();
  const [j, setJ] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [blocked, setBlocked] = useState(false);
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
      if (!found) throw new Error("This job is no longer assigned to you.");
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
      setJ((x: any) => ({ ...x, ...out })); setOtp(""); toast("Customer updated"); load();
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
    if (!items.length) { toast("Choose something to add", "error"); return; }
    setBusy("extra");
    try { await api(`/partner/jobs/${id}/extras`, { body: { items, note: xNote } }); toast(items.some((i) => i.kind === "custom") ? "Sent to TezHelp for approval" : "Sent to the customer"); setXOpen(false); load(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const [lx, setLx] = useState({ title: "", amount: "", note: "" });
  const sendLeadExtra = async () => {
    setBusy("extra");
    try {
      const x = await api(`/partner/leads/${id}/extras`, { body: { title: lx.title.trim(), amount_inr: Number(lx.amount), note: lx.note.trim() } });
      toast(x.status === "pending_admin" ? "Sent to TezHelp to check first" : "Sent to the customer"); setXOpen(false); setLx({ title: "", amount: "", note: "" }); load();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const cancelExtra = async (xid: string) => {
    try { await api(`${base}/extras/${xid}/cancel`, { method: "POST" }); load(); } catch (e: any) { toast(e.message, "error"); }
  };

  const accept = async () => {
    setBusy("accept");
    try { setJ(await api(`${base}/accept`, { method: "POST" })); toast("Job accepted"); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const decline = async () => {
    setBusy("decline");
    try { await api(`${base}/decline`, { method: "POST", body: { reason: why } }); toast("Thanks, we'll find someone else"); setError("This job is no longer assigned to you."); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };

  const photo = async (kind: "before" | "after") => {
    if (Platform.OS !== "web") {
      let perm = await ImagePicker.getCameraPermissionsAsync();
      if (!perm.granted && perm.canAskAgain) perm = await ImagePicker.requestCameraPermissionsAsync();
      if (!perm.granted) { setBlocked(!perm.canAskAgain); toast("Allow camera access to add job photos.", "error"); return; }
    }
    const res = Platform.OS === "web"
      ? await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], quality: 0.7 })
      : await ImagePicker.launchCameraAsync({ mediaTypes: ["images"], quality: 0.7 });
    if (res.canceled || !res.assets?.[0]) return;
    const a = res.assets[0];
    setBusy(kind);
    try {
      const token = await loadToken();
      if (!token) throw new Error("Please sign in again.");
      const r = await uploadForm(`${BACKEND_URL}/api${base}/photos?kind=${kind}`, {
        headers: { Authorization: `Bearer ${token}` }, files: { file: { uri: a.uri, name: a.fileName ?? "job.jpg", mimeType: a.mimeType ?? "image/jpeg" } },
      });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(body.detail || "Upload failed");
      setJ((x: any) => ({ ...x, photos: [...(x.photos || []), body] }));
      toast("Photo added");
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };

  if (error) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title="Job" /><ErrorView message={error} onRetry={load} /></View>;
  if (!j) return <Loading />;
  const next = j.status !== "completed" && j.ack !== "pending" ? NEXT[j.progress || "assigned"] : null;
  const tel = j.customer_mobile?.replace(/\s/g, "");
  const future = j.date > new Date().toLocaleDateString("en-CA");
  const has = (k: string) => (j.photos || []).some((p: any) => p.kind === k);
  const atDoor = ["arrived", "started"].includes(j.progress || "") && j.status !== "completed";
  const waiting = (j.extras || []).some((x: any) => ["pending_admin", "pending_customer"].includes(x.status));
  const blockedBy = next?.step === "started" ? (!has("before") ? "Add a before photo first." : otp.trim().length !== otpLen ? `Ask the customer for their ${otpLen}-digit start code.` : j.otp_locked ? "Code locked. Ask the customer to make a new one." : "")
    : next?.step === "completed" ? (!has("after") ? "Add an after photo first." : waiting ? "Extra work is still waiting for approval." : "") : "";

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={j.service_name} subtitle={`${fmtDate(j.date)} · ${fmtSlot(j.slot)}`} />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        {j.ack === "pending" ? (
          <Card style={{ gap: space.sm, borderColor: colors.brandPrimary }} testID="partner-job-ack">
            <T v="h3">Can you take this job?</T>
            <T v="small" color={colors.muted}>The customer is told you're confirmed once you accept. If you can't make it, tell us now so we can find someone else.</T>
            {declining ? (
              <>
                <Input label="Why can't you do it?" value={why} onChangeText={setWhy} maxLength={200} testID="partner-decline-reason" />
                <View style={{ flexDirection: "row", gap: space.sm }}>
                  <Button small variant="danger" title="Send" disabled={why.trim().length < 3} loading={busy === "decline"} onPress={decline} testID="partner-decline-send" />
                  <Button small variant="ghost" title="Back" onPress={() => setDeclining(false)} />
                </View>
              </>
            ) : (
              <View style={{ flexDirection: "row", gap: space.sm }}>
                <Button title="Accept job" loading={busy === "accept"} onPress={accept} style={{ flex: 1 }} testID="partner-accept" />
                <Button variant="outline" title="Can't do it" onPress={() => setDeclining(true)} testID="partner-decline" />
              </View>
            )}
          </Card>
        ) : null}
        <Card style={{ gap: space.sm }} testID="partner-job-customer">
          <View style={{ flexDirection: "row", alignItems: "center" }}>
            <T v="h3" style={{ flex: 1 }}>{j.customer_name}</T>
            <Badge label={PROGRESS_LABEL[j.progress] || j.status} status={j.status === "completed" ? "completed" : "active"} />
          </View>
          {j.address ? <T v="small">{j.address}</T> : null}
          {j.access_instructions ? <T v="small" color={colors.muted}>Access: {j.access_instructions}</T> : null}
          {j.preferences ? <T v="small" color={colors.muted}>Preferences: {j.preferences}</T> : null}
          {j.notes ? <T v="small" color={colors.muted}>Note: {j.notes}</T> : null}
          {tel ? <Button icon="phone" title={`Call ${j.customer_name.split(" ")[0]}`} variant="outline" onPress={() => Linking.openURL(`tel:${tel}`)} testID="partner-call-button" /> : null}
          {j.map_url ? <Button icon="navigation" title="Navigate to the home" variant="secondary" onPress={() => Linking.openURL(j.map_url)} testID="partner-navigate-button" /> : null}
          {j.contact_hidden ? <T v="caption" color={colors.muted}>For privacy, the customer's phone number and address are removed once the job is completed.</T> : null}
        </Card>
        {j.breakup ? (
          <Card style={{ gap: space.sm }} testID="partner-job-breakup">
            <T v="h3">Job amount</T>
            {j.breakup.lines.map((l: any, i: number) => <Row key={i} label={`${l.name}${l.qty > 1 ? ` × ${l.qty}` : ""}${l.covered ? " (covered by plan)" : ""}`} value={l.covered ? "Included" : money(l.amount)} />)}
            <Row label="Subtotal" value={money(j.breakup.subtotal)} />
            <Row label="GST" value={money(j.breakup.gst)} />
            <Row label="Total" value={money(j.breakup.total)} />
            <T v="caption" color={colors.muted}>Includes any extra work the customer approved. Platform fee not shown.</T>
          </Card>
        ) : null}
        <Card style={{ gap: 2 }}>
          <T v="h3">Job</T>
          <Row label="Booking" value={j.code} />
          <Row label="Duration" value={`${j.duration_mins} min`} />
          {(j.lines || []).filter((l: any) => l.kind !== "platform_fee").map((l: any) => <Row key={l.name} label={l.name} value={l.qty > 1 ? `× ${l.qty}` : ""} />)}
        </Card>
        <Card style={{ gap: space.md }} testID="partner-job-photos">
          <T v="h3">Before / after photos</T>
          <PhotoStrip photos={j.photos} />
          <View style={{ flexDirection: "row", gap: space.sm }}>
            <Button icon="camera" variant="secondary" title="Before" loading={busy === "before"} onPress={() => photo("before")} style={{ flex: 1 }} testID="partner-photo-before" />
            <Button icon="camera" variant="secondary" title="After" loading={busy === "after"} onPress={() => photo("after")} style={{ flex: 1 }} testID="partner-photo-after" />
          </View>
          {blocked ? <Button small variant="outline" title="Open Settings" onPress={() => Linking.openSettings()} testID="partner-photo-settings" /> : null}
        </Card>
        {j.progress === "arrived" && j.status !== "completed" ? (
          <Card style={{ gap: space.sm }} testID="partner-job-otp">
            <T v="h3">Start code</T>
            <T v="small" color={colors.muted}>Ask the customer for the 4-digit code shown in their TezHelp app. Take a before photo, then start.</T>
            <Input label="Customer's code" value={otp} onChangeText={(v) => setOtp(v.replace(/\D/g, "").slice(0, otpLen))} keyboardType="number-pad" maxLength={otpLen} testID="partner-otp-input" />
          </Card>
        ) : null}
        {j.kind !== "lead" && (atDoor || (j.extras || []).length) ? (
          <Card style={{ gap: space.sm }} testID="partner-job-extras">
            <T v="h3">Extra work</T>
            {(j.extras || []).map((x: any) => (
              <View key={x.id} style={{ gap: 2, paddingVertical: 4, borderBottomWidth: 1, borderBottomColor: colors.border }}>
                {x.lines.map((l: any) => <T key={l.name} v="small">{l.name}{l.qty > 1 ? ` × ${l.qty}` : ""}</T>)}
                <T v="small" weight="semibold">{money(x.total)} · {XSTATUS[x.status] || x.status}</T>
                {["pending_admin", "pending_customer"].includes(x.status) ? <Button small variant="ghost" title="Cancel request" onPress={() => cancelExtra(x.id)} style={{ alignSelf: "flex-start" }} /> : null}
              </View>
            ))}
            {atDoor ? <Button small variant="secondary" icon="plus" title="Add extra work or add-on" onPress={openExtra} testID="partner-add-extra" /> : null}
            <T v="caption" color={colors.muted}>The customer approves and pays in their app before you start any extra work.</T>
          </Card>
        ) : null}
        {j.kind === "lead" && (j.status === "in_progress" || (j.extras || []).length) ? (
          <Card style={{ gap: space.sm }} testID="partner-lead-extras">
            <T v="h3">Extra work</T>
            {(j.extras || []).map((x: any) => (
              <View key={x.id} style={{ gap: 2, paddingVertical: 4, borderBottomWidth: 1, borderBottomColor: colors.border }}>
                <T v="small">{x.title}</T>
                <T v="small" weight="semibold">{money(x.amount_inr)} · {XSTATUS[x.status] || x.status}</T>
                {["pending_admin", "pending_customer"].includes(x.status) ? <Button small variant="ghost" title="Cancel request" onPress={() => cancelExtra(x.id)} style={{ alignSelf: "flex-start" }} /> : null}
              </View>
            ))}
            {j.status === "in_progress" ? <Button small variant="secondary" icon="plus" title="Ask for extra work" onPress={() => setXOpen(true)} testID="partner-add-lead-extra" /> : null}
            <T v="caption" color={colors.muted}>Quote your own price. The customer sees it next to the original job price and approves and pays in their app before you start. You get your quoted amount.</T>
          </Card>
        ) : null}
        {j.status === "completed" && j.review ? (
          <Card style={{ gap: 2 }} testID="partner-job-rating"><T v="h3">Customer rating: {j.review.rating} / 5</T>{j.review.comment ? <T v="small" color={colors.muted}>“{j.review.comment}”</T> : null}</Card>
        ) : null}
        {next && !future && blockedBy ? <T v="small" color={colors.muted} style={{ textAlign: "center" }} testID="partner-step-hint">{blockedBy}</T> : null}
        {next && future ? (
          <T v="small" color={colors.muted} style={{ textAlign: "center" }} testID="partner-job-future">You can start this job on {fmtDate(j.date)}.</T>
        ) : next ? <Button icon={next.icon as any} title={next.title} loading={busy === next.step} disabled={!!blockedBy} onPress={() => (next.step === "completed" ? confirmDone(() => step("completed")) : step(next.step))} testID="partner-next-step" /> : j.status !== "completed" ? null : (
          <T v="small" color={colors.success} style={{ textAlign: "center" }} testID="partner-job-done">Job completed. Great work!</T>
        )}
      </ScrollView>
      <Sheet visible={xOpen && j.kind === "lead"} onClose={() => setXOpen(false)} title="Ask for extra work" testID="partner-lead-extra-sheet">
        <View style={{ gap: space.md }}>
          <Input label="What needs doing?" value={lx.title} onChangeText={(v) => setLx({ ...lx, title: v })} maxLength={80} testID="lead-extra-title" />
          <Input label="Your price in ₹ (same basis as your quote)" value={lx.amount} onChangeText={(v) => setLx({ ...lx, amount: v.replace(/[^0-9.]/g, "") })} keyboardType="decimal-pad" testID="lead-extra-amount" />
          <Input label="Why is it needed? (the customer reads this)" value={lx.note} onChangeText={(v) => setLx({ ...lx, note: v })} maxLength={300} />
          <Button title="Send for approval" disabled={lx.title.trim().length < 3 || !(Number(lx.amount) > 0)} loading={busy === "extra"} onPress={sendLeadExtra} testID="lead-extra-send" />
        </View>
      </Sheet>
      <Sheet visible={xOpen && j.kind !== "lead"} onClose={() => setXOpen(false)} title="Add extra work" testID="partner-extra-sheet">
        <ScrollView style={{ maxHeight: 460 }} contentContainerStyle={{ gap: space.md }}>
          {!cat ? <Loading /> : (
            <>
              <T v="label" color={colors.muted}>SERVICES</T>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                {cat.services.map((s: any) => <Chip key={s.id} label={`${s.name} · ${money(s.price)}`} selected={picked.some((x) => x.ref_id === s.id)} onPress={() => toggle("service", s.id, s.name)} />)}
              </View>
              <T v="label" color={colors.muted}>ADD-ONS</T>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                {cat.addons.map((a: any) => <Chip key={a.id} label={`${a.name} · ${money(a.price)}`} selected={picked.some((x) => x.ref_id === a.id)} onPress={() => toggle("addon", a.id, a.name)} />)}
              </View>
              <T v="label" color={colors.muted}>SOMETHING NOT LISTED</T>
              <Input label="What needs doing?" value={custom.name} onChangeText={(v) => setCustom({ ...custom, name: v })} maxLength={80} testID="partner-extra-custom-name" />
              <Input label={`Price in ₹ before GST (up to ${money(cat.max_custom_price)})`} value={custom.price} onChangeText={(v) => setCustom({ ...custom, price: v.replace(/[^0-9.]/g, "") })} keyboardType="decimal-pad" testID="partner-extra-custom-price" />
              <T v="caption" color={colors.muted}>Anything not on the list is checked by TezHelp first, then the customer approves it.</T>
              <Input label="Note for the customer (optional)" value={xNote} onChangeText={setXNote} maxLength={300} />
            </>
          )}
        </ScrollView>
        <Button title="Send for approval" loading={busy === "extra"} onPress={sendExtra} testID="partner-extra-send" />
      </Sheet>
    </View>
  );
}
