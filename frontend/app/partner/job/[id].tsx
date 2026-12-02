import React, { useCallback, useState } from "react";
import { Alert, Linking, Platform, ScrollView, View } from "react-native";
import { useFocusEffect, useLocalSearchParams } from "expo-router";
import * as ImagePicker from "expo-image-picker";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, BACKEND_URL, fmtDate, fmtSlot, loadToken } from "@/src/api";
import { PhotoStrip, PROGRESS_LABEL } from "@/src/components/Partner";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, ErrorView, Header, Input, Loading, Row, T, toast } from "@/src/ui";
import { uploadForm } from "@/src/utils/upload";

const NEXT: Record<string, { step: string; title: string; icon: string }> = {
  assigned: { step: "on_the_way", title: "I'm on the way", icon: "navigation" },
  on_the_way: { step: "started", title: "Start job", icon: "play" },
  started: { step: "completed", title: "Mark job completed", icon: "check" },
};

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

  const step = async (s: string) => {
    setBusy(s);
    try { setJ(await api(`/partner/jobs/${id}/progress`, { body: { step: s } })); toast("Customer updated"); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };

  const accept = async () => {
    setBusy("accept");
    try { setJ(await api(`/partner/jobs/${id}/accept`, { method: "POST" })); toast("Job accepted"); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const decline = async () => {
    setBusy("decline");
    try { await api(`/partner/jobs/${id}/decline`, { method: "POST", body: { reason: why } }); toast("Thanks, we'll find someone else"); setError("This job is no longer assigned to you."); }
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
      const r = await uploadForm(`${BACKEND_URL}/api/partner/jobs/${id}/photos?kind=${kind}`, {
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
          <T v="small">{j.address}</T>
          {j.access_instructions ? <T v="small" color={colors.muted}>Access: {j.access_instructions}</T> : null}
          {j.preferences ? <T v="small" color={colors.muted}>Preferences: {j.preferences}</T> : null}
          {j.notes ? <T v="small" color={colors.muted}>Note: {j.notes}</T> : null}
          <Button icon="phone" title={`Call ${j.customer_name.split(" ")[0]}`} variant="outline" onPress={() => Linking.openURL(`tel:${tel}`)} testID="partner-call-button" />
        </Card>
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
        {next && future ? (
          <T v="small" color={colors.muted} style={{ textAlign: "center" }} testID="partner-job-future">You can start this job on {fmtDate(j.date)}.</T>
        ) : next ? <Button icon={next.icon as any} title={next.title} loading={busy === next.step} onPress={() => (next.step === "completed" ? confirmDone(() => step("completed")) : step(next.step))} testID="partner-next-step" /> : j.status !== "completed" ? null : (
          <T v="small" color={colors.success} style={{ textAlign: "center" }} testID="partner-job-done">Job completed. Great work!</T>
        )}
      </ScrollView>
    </View>
  );
}
