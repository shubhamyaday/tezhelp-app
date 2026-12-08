import React, { useCallback, useEffect, useState } from "react";
import { Image, View } from "react-native";
import { Redirect, useLocalSearchParams, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import { space, useTheme } from "@/src/theme";
import { currentFix } from "@/src/utils/location";
import { postForm, takePhoto, type Photo } from "@/src/utils/formPost";
import { Button, Card, Loading, T, toast } from "@/src/ui";

const hm = (t: string, addMin = 0) => { const [h, m] = t.split(":").map(Number); const x = h * 60 + m + addMin; return `${String(Math.floor(x / 60)).padStart(2, "0")}:${String(((x % 60) + 60) % 60).padStart(2, "0")}`; };
const clock = (iso?: string) => (iso ? new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : "");

/** Where the QR code stuck up at a client office lands. Staff sign in, see their shift at this site, and check in or out. */
export default function ScanPage() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { token } = useLocalSearchParams<{ token: string }>();
  const { user, ready, signOut } = useAuth();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [selfie, setSelfie] = useState<Photo | null>(null);
  const [done, setDone] = useState("");

  const load = useCallback(async () => {
    setError("");
    try { setData(await api(`/partner/qr/${token}`)); } catch (e: any) { setError(e.message); }
  }, [token]);
  useEffect(() => { if (user?.role === "partner") load(); }, [user?.id, user?.role, load]);

  if (!ready) return <Loading />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: `/c/${token}` } }} />;

  const shell = (children: React.ReactNode) => (
    <View style={{ flex: 1, backgroundColor: colors.surface, alignItems: "center", paddingTop: insets.top + space.xl, paddingHorizontal: space.lg }}>
      <View style={{ width: "100%", maxWidth: 460, gap: space.lg }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
          <Image source={require("../../assets/images/logo.png")} style={{ width: 40, height: 40, borderRadius: 10 }} />
          <T v="h3">TezHelp</T>
        </View>
        {children}
      </View>
    </View>
  );

  if (user.role !== "partner") {
    return shell(<Card style={{ gap: space.md }}><T v="h2">This code is for TezHelp staff</T><T color={colors.muted}>You are signed in with an account that is not staff. Sign out and sign in with your staff mobile number and PIN.</T><Button title="Sign out" variant="outline" onPress={async () => { await signOut(); router.replace({ pathname: "/auth/login", params: { next: `/c/${token}` } }); }} /></Card>);
  }
  if (error) return shell(<Card style={{ gap: space.md }}><T v="h2">Cannot use this code</T><T color={colors.muted}>{error}</T><Button title="Try again" variant="outline" onPress={load} /></Card>);
  if (!data) return <Loading />;

  const s = data.shift;
  const act = async (kind: "check-in" | "check-out") => {
    setBusy(true);
    try {
      const fix = await currentFix(kind === "check-in" ? 9000 : 6000);
      const fields: Record<string, string> = fix ? { lat: String(fix.lat), lng: String(fix.lng), ...(kind === "check-in" && fix.accuracy != null ? { accuracy: String(fix.accuracy) } : {}) } : {};
      const r = await postForm(`/partner/qr/${token}/${kind}`, fields, kind === "check-in" ? selfie : null);
      setData({ ...data, shift: r });
      setDone(kind === "check-in" ? "Checked in. Have a good shift." : "Checked out. Thank you.");
      if (!fix) toast("Turn on location next time so the office can confirm you are on site.");
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  if (!s) {
    return shell(<Card style={{ gap: space.md }}><T v="h2">{data.client_name}</T><T color={colors.muted}>{data.site_name}</T><T color={colors.warning}>{data.message}</T><Button title="Open my work" variant="outline" onPress={() => router.replace("/partner")} /></Card>);
  }
  const canIn = s.state === "open" || s.state === "late_not_in";
  const canOut = s.state === "in" || s.state === "no_checkout";
  const early = s.state === "upcoming";
  return shell(
    <>
      <View style={{ gap: 4 }}>
        <T v="caption" color={colors.muted}>YOU ARE AT</T>
        <T v="h1">{data.client_name}</T>
        <T color={colors.muted}>{data.site_name}{data.address ? ` · ${data.address}` : ""}</T>
      </View>
      <Card style={{ gap: space.sm }} testID="scan-card">
        <T v="label">Your shift today</T>
        <T v="h2">{s.start} to {s.end}</T>
        {done ? <T color={colors.success} weight="bold">{done}</T> : null}
        {s.state === "in" || s.state === "no_checkout" ? <T color={colors.muted}>Checked in at {clock(s.check_in?.at)}</T> : null}
        {s.state === "done" ? <T color={colors.success} weight="bold">You are done for today. Checked out at {clock(s.check_out?.at)}.</T> : null}
        {early ? <T color={colors.warning}>Check-in opens at {hm(s.start, -60)}.</T> : null}
        {["no_show", "absent", "leave"].includes(s.state) ? <T color={colors.warning}>This shift is closed. Ask the TezHelp office if this is a mistake.</T> : null}
        {canIn ? (
          <>
            <Button title="Check in" loading={busy} onPress={() => act("check-in")} testID="scan-checkin" />
            <Button small variant="light" icon="camera" title={selfie ? "Selfie added. Retake" : "Add a selfie (optional)"} onPress={async () => { const r = await takePhoto({ front: true }); if (r.photo) setSelfie(r.photo); }} />
          </>
        ) : null}
        {canOut ? <Button title="Check out" loading={busy} onPress={() => act("check-out")} testID="scan-checkout" /> : null}
      </Card>
      <Button variant="outline" title="Open today's checklist" onPress={() => router.replace("/partner")} testID="scan-open-day" />
    </>,
  );
}
