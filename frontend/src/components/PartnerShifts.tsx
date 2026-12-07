import React, { useState } from "react";
import { Linking, Platform, View } from "react-native";
import * as ImagePicker from "expo-image-picker";

import { BACKEND_URL, loadToken } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { currentFix } from "@/src/utils/location";
import { uploadForm } from "@/src/utils/upload";
import { Badge, Button, Card, Icon, Section, T, toast } from "@/src/ui";

const LABEL: Record<string, string> = {
  upcoming: "Not started", open: "Check-in open", late_not_in: "Late. Check in now", in: "Checked in", done: "Done", no_checkout: "Check out missing",
  no_show: "Missed", absent: "Marked absent", leave: "On leave",
};

/** Today's shifts at office sites. Check in with a selfie and location when you arrive, check out when you leave. */
export default function PartnerShifts({ shifts, reload }: { shifts: any[] | null; reload: () => void }) {
  const { colors } = useTheme();
  const [busy, setBusy] = useState("");
  const [blocked, setBlocked] = useState(false);
  if (!shifts?.length) return null;

  const post = async (s: any, path: "check-in" | "check-out", fields: Record<string, string>, file?: { uri: string; name: string; mimeType: string }) => {
    const token = await loadToken();
    if (!token) throw new Error("Please sign in again.");
    const r = await uploadForm(`${BACKEND_URL}/api/partner/attendance/${s.id}/${path}`, { headers: { Authorization: `Bearer ${token}` }, fields, files: file ? { file } : {} });
    const body = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Something went wrong. Please try again.");
    return body;
  };

  const checkIn = async (s: any) => {
    setBusy(s.id);
    try {
      if (Platform.OS !== "web") {
        let perm = await ImagePicker.getCameraPermissionsAsync();
        if (!perm.granted && perm.canAskAgain) perm = await ImagePicker.requestCameraPermissionsAsync();
        if (!perm.granted) { setBlocked(!perm.canAskAgain); toast("Allow camera access to take your check-in selfie.", "error"); return; }
      }
      const fix = await currentFix();
      const res = await ImagePicker.launchCameraAsync({ mediaTypes: ["images"], quality: 0.6, cameraType: ImagePicker.CameraType.front });
      if (res.canceled || !res.assets?.length) return;
      const a = res.assets[0];
      const fields: Record<string, string> = fix ? { lat: String(fix.lat), lng: String(fix.lng), ...(fix.accuracy != null ? { accuracy: String(fix.accuracy) } : {}) } : {};
      await post(s, "check-in", fields, { uri: a.uri, name: a.fileName ?? "selfie.jpg", mimeType: a.mimeType ?? "image/jpeg" });
      toast(fix ? "Checked in" : "Checked in. Turn on location next time so the office can confirm you are at the site.");
      reload();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };

  const checkOut = async (s: any) => {
    setBusy(s.id);
    try {
      const fix = await currentFix(6000);
      await post(s, "check-out", fix ? { lat: String(fix.lat), lng: String(fix.lng) } : {});
      toast("Checked out. Thank you.");
      reload();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };

  return (
    <Section title={shifts.length === 1 ? "Today's shift" : `Today's shifts · ${shifts.length}`}>
      {shifts.map((s) => {
        const canIn = s.state === "open" || s.state === "late_not_in";
        const canOut = s.state === "in" || s.state === "no_checkout";
        const bad = ["late_not_in", "no_show", "absent", "no_checkout"].includes(s.state);
        return (
          <Card key={s.id} tone={s.state === "done" ? "sage" : undefined} style={{ gap: space.sm }} testID={`shift-${s.id}`}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
              <Icon name="clock" size={20} color={bad ? colors.error : colors.brandPrimary} />
              <View style={{ flex: 1 }}>
                <T v="h3">{s.client_name}</T>
                <T v="caption" color={colors.muted}>{s.site_name} · {s.start} to {s.end}{s.cover ? " · cover shift" : ""}</T>
              </View>
              <Badge label={LABEL[s.state] || s.state} />
            </View>
            {s.check_in?.at ? <T v="small" color={colors.muted}>In at {new Date(s.check_in.at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}{s.check_out?.at ? ` · out at ${new Date(s.check_out.at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}` : ""}</T> : null}
            {s.flags?.length ? <T v="caption" color={colors.warning}>{s.flags.join(" · ")}</T> : null}
            {s.state === "upcoming" ? <T v="small" color={colors.muted}>Check-in opens an hour before the shift.</T> : null}
            {s.state === "no_show" ? <T v="small" color={colors.error}>This shift has ended without a check-in. Call the office if this is wrong.</T> : null}
            {canIn ? <Button icon="camera" title="Check in with selfie" loading={busy === s.id} onPress={() => checkIn(s)} testID={`shift-checkin-${s.id}`} /> : null}
            {canOut ? <Button icon="log-out" variant="outline" title="Check out" loading={busy === s.id} onPress={() => checkOut(s)} testID={`shift-checkout-${s.id}`} /> : null}
          </Card>
        );
      })}
      {blocked ? <Button small variant="outline" title="Open Settings" onPress={() => Linking.openSettings()} /> : null}
    </Section>
  );
}
