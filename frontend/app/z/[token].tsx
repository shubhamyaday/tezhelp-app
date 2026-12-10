import React, { useCallback, useEffect, useState } from "react";
import { Image, ScrollView, View } from "react-native";
import { Redirect, useLocalSearchParams, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import { space, useTheme } from "@/src/theme";
import { postFiles, takePhoto, type Photo } from "@/src/utils/formPost";
import { Button, Card, Chip, Loading, T, toast } from "@/src/ui";

const clock = (iso?: string) => (iso ? new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : "");

function Snap({ label, photo, onPick, front }: { label: string; photo: Photo | null; onPick: (p: Photo) => void; front?: boolean }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", gap: space.md, alignItems: "center" }}>
      {photo ? <Image source={{ uri: photo.uri }} style={{ width: 56, height: 56, borderRadius: 12 }} /> : <View style={{ width: 56, height: 56, borderRadius: 12, backgroundColor: colors.surfaceTertiary }} />}
      <View style={{ flex: 1 }}>
        <Button small variant={photo ? "light" : "primary"} icon="camera" title={photo ? `${label} added. Retake` : label} onPress={async () => { const r = await takePhoto({ front }); if (r.photo) onPick(r.photo); else if (r.denied) toast("Camera access is blocked in settings.", "error"); }} />
      </View>
    </View>
  );
}

/** Where a washroom or supply QR code lands. Staff log a clean or a restock with photos; start and end times are recorded for them. */
export default function ZonePage() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { token } = useLocalSearchParams<{ token: string }>();
  const { user, ready, signOut } = useAuth();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [selfie, setSelfie] = useState<Photo | null>(null);
  const [before, setBefore] = useState<Photo | null>(null);
  const [after, setAfter] = useState<Photo | null>(null);
  const [lines, setLines] = useState<{ item: string; unit: string; qty: number }[]>([]);
  const [done, setDone] = useState("");

  const load = useCallback(async () => {
    setError("");
    try { setData(await api(`/partner/zone/${token}`)); } catch (e: any) { setError(e.message); }
  }, [token]);
  useEffect(() => { if (user?.role === "partner") load(); }, [user?.id, user?.role, load]);

  if (!ready) return <Loading />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: `/z/${token}` } }} />;

  const shell = (children: React.ReactNode) => (
    <View style={{ flex: 1, backgroundColor: colors.surface, alignItems: "center" }}>
      <ScrollView style={{ width: "100%" }} contentContainerStyle={{ alignItems: "center", paddingTop: insets.top + space.xl, paddingHorizontal: space.lg, paddingBottom: insets.bottom + space.xxl }}>
        <View style={{ width: "100%", maxWidth: 460, gap: space.lg }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <Image source={require("../../assets/images/logo.png")} style={{ width: 40, height: 40, borderRadius: 10 }} />
            <T v="h3">TezHelp</T>
          </View>
          {children}
        </View>
      </ScrollView>
    </View>
  );

  if (user.role !== "partner") {
    return shell(<Card style={{ gap: space.md }}><T v="h2">This code is for staff</T><T color={colors.muted}>Sign out and sign in with your staff mobile number and PIN.</T><Button title="Sign out" variant="outline" onPress={async () => { await signOut(); router.replace({ pathname: "/auth/login", params: { next: `/z/${token}` } }); }} /></Card>);
  }
  if (error) return shell(<Card style={{ gap: space.md }}><T v="h2">Cannot use this code</T><T color={colors.muted}>{error}</T><Button title="Try again" variant="outline" onPress={load} /></Card>);
  if (!data) return <Loading />;

  const z = data.zone;
  const wash = z.kind === "washroom";
  const v = data.open_visit;
  const start = async () => {
    setBusy(true);
    try { const r = await postFiles(`/partner/zone/${token}/start`, {}, { selfie, before }); setData({ ...data, open_visit: r, message: "" }); setDone(""); setSelfie(null); setBefore(null); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const finish = async () => {
    setBusy(true);
    try {
      const r = await postFiles(`/partner/zone/${token}/finish`, { items: JSON.stringify(lines) }, { after });
      setData({ ...data, open_visit: null, today: [r, ...data.today] }); setAfter(null); setLines([]);
      setDone(`Done in ${r.minutes} min. Thank you.`);
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const addLine = (c: any) => setLines((x) => (x.some((l) => l.item === c.item) ? x : [...x, { item: c.item, unit: c.unit, qty: 1 }]));
  const patch = (i: number, k: string, val: any) => setLines((x) => x.map((l, j) => (j === i ? { ...l, [k]: val } : l)));

  return shell(
    <>
      <View style={{ gap: 4 }}>
        <T v="caption" color={colors.muted}>{wash ? "WASHROOM CLEANING" : "SUPPLY RESTOCKING"}</T>
        <T v="h1">{z.name}</T>
        <T color={colors.muted}>{data.client_name} · {data.site_name}</T>
      </View>
      {done ? <Card tone="sage"><T weight="bold" color={colors.success}>{done}</T></Card> : null}
      {data.message && !v ? (
        <Card style={{ gap: space.md }}><T color={colors.warning}>{data.message}</T><Button variant="outline" title="Open my work" onPress={() => router.replace("/partner")} /></Card>
      ) : !v ? (
        <Card style={{ gap: space.md }} testID="zone-start-card">
          <T v="label">Start</T>
          <T color={colors.muted}>{wash ? "Take a selfie and a BEFORE photo of the washroom, then start cleaning." : "Take a BEFORE photo of the shelf or store, then put the supplies out."}</T>
          {wash ? <Snap label="Take a selfie" photo={selfie} onPick={setSelfie} front /> : null}
          <Snap label="Take BEFORE photo" photo={before} onPick={setBefore} />
          <Button title={wash ? "Start cleaning" : "Start restocking"} loading={busy} disabled={!before || (wash && !selfie)} onPress={start} testID="zone-start" />
        </Card>
      ) : (
        <Card style={{ gap: space.md }} testID="zone-finish-card">
          <T v="label">In progress</T>
          <T color={colors.muted}>Started at {clock(v.started_at)}. The time is recorded for you.</T>
          {!wash ? (
            <View style={{ gap: space.sm }}>
              <T v="label">What did you put out?</T>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.xs }}>{data.catalog.map((c: any) => <Chip key={c.item} label={c.item} selected={lines.some((l) => l.item === c.item)} onPress={() => addLine(c)} />)}</View>
              {lines.map((l, i) => (
                <Card key={l.item} style={{ gap: space.xs }}>
                  <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
                    <T weight="bold" style={{ flex: 1 }}>{l.item}</T>
                    <Button small variant="light" title="-" onPress={() => patch(i, "qty", Math.max(1, l.qty - 1))} />
                    <T v="h3" style={{ minWidth: 28, textAlign: "center" }}>{l.qty}</T>
                    <Button small variant="light" title="+" onPress={() => patch(i, "qty", l.qty + 1)} />
                    <Button small variant="ghost" title="Remove" onPress={() => setLines((x) => x.filter((_, j) => j !== i))} />
                  </View>
                  <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.xs }}>{data.units.map((u: string) => <Chip key={u} label={u} selected={l.unit === u} onPress={() => patch(i, "unit", u)} />)}</View>
                </Card>
              ))}
            </View>
          ) : null}
          <Snap label="Take AFTER photo" photo={after} onPick={setAfter} />
          <Button title="Finish" loading={busy} disabled={!after || (!wash && !lines.length)} onPress={finish} testID="zone-finish" />
        </Card>
      )}
      {data.today.length ? (
        <View style={{ gap: space.xs }}>
          <T v="label">Your visits here today</T>
          {data.today.filter((t: any) => t.status === "done").map((t: any) => <T key={t.id} color={colors.muted}>{clock(t.started_at)} to {clock(t.ended_at)} · {t.minutes} min{t.items?.length ? ` · ${t.items.map((i: any) => `${i.qty} ${i.unit} ${i.item}`).join(", ")}` : ""}</T>)}
        </View>
      ) : null}
    </>,
  );
}
