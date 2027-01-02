import { ChatButton } from "@/src/laundry/chat";
import React, { useEffect, useState } from "react";
import { Image, Linking, Pressable, ScrollView, View } from "react-native";
import { Redirect, useLocalSearchParams, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fileUrl } from "@/src/api";
import { useAuth } from "@/src/auth";
import { useT } from "@/src/i18n";
import { PIECE_GRAMS, SERVICE, SPEED, Stepper, isPiece, qtyText, rupees, usePoll } from "@/src/laundry/kit";
import { eventId, sendStep } from "@/src/laundry/pro/queue";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Header, Icon, Input, Loading, Sheet, T, toast } from "@/src/ui";
import { Photo, pickPhoto, takePhoto } from "@/src/utils/formPost";

const BIG = { fontSize: 18, lineHeight: 26 } as const;

// The seven steps from the Pro's point of view. Each one is one big button.
const STEPS = [
  { key: "collect", need: "assigned", icon: "scale", title: "Weigh and collect", help: "Weigh the clothes at the customer's door. Enter the weight and take a photo of the clothes on the scale. This is the weight the customer pays for.", photo: "Photo of the scale", weight: true },
  { key: "sort", need: "picked_up", icon: "list-checks", title: "Check pockets and sort", help: "Check every pocket. Take a photo of any stain (optional).", photo: "Photo of a stain (optional)", optionalPhoto: true },
  { key: "wash", need: "washing", icon: "washing-machine", title: "Wash", help: "Wash the clothes. Tap Done when they are in the wash." },
  { key: "dry", need: "washing", icon: "wind", title: "Dry", help: "Dry the clothes. Tap Done when they are dry." },
  { key: "fold", need: "washing", icon: "shirt", title: "Fold or iron", help: "Fold, or iron if the order says Wash + Iron." },
  { key: "out", need: "ready", icon: "truck", title: "Start delivery", help: "Tap when you leave to deliver." },
  { key: "deliver", need: "out_for_delivery", icon: "door-open", title: "Deliver", help: "Take a photo at the door, or ask the customer for their 4-digit code.", photo: "Photo at the door", otp: true },
] as const;
// Ironing by the piece: counted at the door, no scale, no washing or drying.
const IRON_STEPS = [
  { key: "collect", need: "assigned", icon: "list-checks", title: "Count and collect", help: "Count the clothes with the customer at their door. Enter the number of pieces and take a photo of them. This is what the customer pays for.", photo: "Photo of the clothes", weight: true },
  STEPS[1],
  { key: "fold", need: "washing", icon: "shirt", title: "Iron and fold", help: "Iron and fold every piece. Tap Done when they are ready." },
  STEPS[5], STEPS[6],
] as const;
// Orders collected before weighing moved to the doorstep are still weighed once, after folding.
const LEGACY_WEIGH = { key: "weigh", need: "washing", icon: "scale", title: "Weigh", help: "Put the folded clothes on the scale. Enter the weight and take a photo of the scale.", photo: "Photo of the scale", weight: true } as const;

export default function JobScreen() {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user, ready } = useAuth();
  const { data: j, error, reload } = usePoll<any>(`/laundry/pro/jobs/${id}`, [id], 6);
  const [photo, setPhoto] = useState<Photo | null>(null);
  const [kg, setKg] = useState(5);
  const estKg = j?.est_grams ? j.est_grams / 1000 : 0;
  const piece = isPiece(j?.service);
  const estQty = piece ? j.est_grams / PIECE_GRAMS : estKg;
  useEffect(() => { if (estQty) setKg(estQty); }, [estQty]);        // start the scale entry at what the customer booked
  // At pickup the Pro records every service in the bag: kilos for washing, pieces for ironing. One scale photo covers the whole washing load.
  const [picked, setPicked] = useState<string[]>([]);
  const [qty, setQty] = useState<Record<string, number>>({});
  const booked = JSON.stringify((j?.lines || []).map((l: any) => l.service));
  useEffect(() => {
    if (!j) return;
    const ls: any[] = j.lines?.length ? j.lines : [{ service: j.service, grams: j.est_grams }];
    setPicked(ls.map((l) => l.service));
    setQty(Object.fromEntries(ls.map((l, i) => [l.service, isPiece(l.service) ? Math.max(1, Math.round((l.grams || 0) / PIECE_GRAMS) || 15) : Math.max(0.5, (l.grams || 0) / 1000 || (i ? 2 : 5))])));
  }, [j?.id, booked]); // eslint-disable-line
  const togglePick = (sv: string) => setPicked((p) => (p.includes(sv) ? (p.length > 1 ? p.filter((x) => x !== sv) : p) : [...p, sv]));
  const pickedPiece = picked.length > 0 && picked.every((x) => isPiece(x));
  const washKg = picked.filter((x) => !isPiece(x)).reduce((a, x) => a + (qty[x] || 0), 0);
  const [otp, setOtp] = useState("");
  const [busy, setBusy] = useState(false);
  const [help, setHelp] = useState(false);
  const [eid, setEid] = useState(eventId());
  const [confirmBack, setConfirmBack] = useState(false);

  if (!ready) return <View style={{ flex: 1, backgroundColor: colors.surface }} />;
  if (!user) return <Redirect href={{ pathname: "/auth/login", params: { next: "/pro" } }} />;
  if (!j) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title={t("Job")} />{error ? <T style={{ padding: space.lg }} color={colors.error}>{error}</T> : <Loading />}</View>;

  const done = j.steps || {};
  const wash3 = ["wash", "dry", "fold"];
  const steps: readonly ((typeof STEPS)[number] | (typeof IRON_STEPS)[number])[] = piece ? IRON_STEPS : STEPS;
  let cur: (typeof STEPS)[number] | (typeof IRON_STEPS)[number] | typeof LEGACY_WEIGH | undefined;
  if (j.status === "washing") cur = steps.find((s) => wash3.includes(s.key) && !done[s.key]) || (j.final_grams ? undefined : LEGACY_WEIGH);
  else cur = steps.find((s) => s.need === j.status);
  const idx = cur ? (cur.key === "weigh" ? 4 : steps.findIndex((s) => s.key === cur!.key)) : steps.length;
  const finished = ["delivered", "closed", "claim_open"].includes(j.status);

  const snap = async () => {
    const r = await takePhoto();
    if (r.denied) toast(t("Allow the camera in your phone settings"), "error");
    else if (r.photo) setPhoto(r.photo);
  };
  const fromGallery = async () => {
    const p = await pickPhoto();
    if (p) setPhoto(p);
  };
  const needPhoto = cur && "photo" in cur && cur.photo && !("optionalPhoto" in cur && cur.optionalPhoto);
  const waiting = !!cur && cur.key === "out" && (j.balance_due || 0) > 0;
  const canGo = cur && !waiting && (!needPhoto || !!photo || (cur.key === "deliver" && otp.length === 4));
  const go = async () => {
    if (!cur) return;
    setBusy(true);
    try {
      const f: Record<string, string> = { step: cur.key, client_event_id: eid };
      if (cur.key === "collect") {
        const ls = picked.map((sv) => ({ service: sv, grams: Math.round((qty[sv] || 0) * (isPiece(sv) ? PIECE_GRAMS : 1000)) }));
        f.lines = JSON.stringify(ls);
        f.grams = String(ls.reduce((a, l) => a + l.grams, 0));
      } else if (cur.key === "weigh") f.grams = String(Math.round(kg * (piece ? PIECE_GRAMS : 1000)));
      if (cur.key === "deliver" && otp) f.otp = otp;
      const r = await sendStep(j.id, f, photo);
      if (!r.sent) toast(t("No internet. This step is saved and will be sent soon."));
      setPhoto(null); setOtp(""); setEid(eventId());
      await reload();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const mark = async (k: string) => {
    setBusy(true);
    try { await sendStep(j.id, { step: k, client_event_id: eventId() }); await reload(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const canBack = !finished && ["picked_up", "washing"].includes(j.status) && !!done.collect && !["wash", "dry", "fold", "weigh"].some((k) => done[k]);
  const goBack = async () => {
    if (!confirmBack) { setConfirmBack(true); return; }
    setBusy(true);
    try {
      await sendStep(j.id, { step: "back", client_event_id: eventId() });
      setConfirmBack(false); setPhoto(null); setEid(eventId());
      toast(t("Back at step 1. Weigh again."));
      await reload();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const act = async (kind: string) => {
    try { await api(`/laundry/pro/jobs/${j.id}/help`, { body: { kind } }); setHelp(false); if (kind === "need_help") { toast(t("Job handed back")); router.replace("/pro"); } else toast(t("TezHelp has been told. Stay where you are, help is coming.")); } catch (e: any) { toast(e.message, "error"); }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={j.no} subtitle={`${(j.lines || [{ service: j.service }]).map((l: any) => SERVICE[l.service]).join(" + ")} · ${SPEED[j.speed]}`} right={!finished ? <Pressable testID="help-button" onPress={() => setHelp(true)} style={{ minHeight: 48, paddingHorizontal: space.md, justifyContent: "center", borderRadius: radius.md, backgroundColor: colors.errorSoft }}><T weight="bold" color={colors.error} style={BIG}>{t("Help")}</T></Pressable> : null} />
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xxl, maxWidth: 640, width: "100%", alignSelf: "center" }}>
        <Card style={{ gap: 6 }}>
          <T weight="bold" style={BIG}>{j.flat}, {j.address}</T>
          <T style={BIG} color={colors.muted}>{j.pincode}{j.landmark ? ` · ${j.landmark}` : ""}</T>
          {j.maps_url ? <Button testID="open-map" icon="navigation" title={t("Open in Maps")} onPress={() => Linking.openURL(j.maps_url)} style={{ minHeight: 56 }} /> : null}
          <T style={BIG} color={colors.muted}>{t("Pickup")} {j.slot?.label}{j.final_grams || !j.weigh_at_door ? ` · ${qtyText(j.service, j.final_grams || j.est_grams)}` : ` · ${t("weigh at the door")}`}</T>
          <T weight="extrabold" color={colors.success} style={{ fontSize: 22, lineHeight: 28 }}>{t("You earn")} {rupees(j.pro_earning)}</T>
          {j.care_notes ? <View style={{ backgroundColor: colors.warningSoft, padding: space.md, borderRadius: radius.md }}><T style={BIG}>📝 {j.care_notes}</T></View> : null}
          {!finished ? <Pressable testID="call-customer" onPress={() => Linking.openURL(`tel:${(j.customer_phone || j.masked_number).replace(/\s/g, "")}`)} style={{ minHeight: 48, flexDirection: "row", alignItems: "center", gap: space.sm }}><Icon name="phone" size={20} color={colors.brandPrimary} /><T weight="bold" color={colors.brandPrimary} style={BIG}>{j.customer_phone ? `${t("Call customer")} ${j.customer_phone.replace(/^\+91/, "")}` : t("Call customer (private number)")}</T></Pressable> : null}
        </Card>

        <ChatButton orderId={j.id} />

        {j.status === "assigned" ? (
          <Card style={{ gap: space.sm }} testID="journey">
            <T weight="bold" style={BIG}>{done.reached ? t("You have reached the customer") : done.start ? t("On the way to the customer") : t("Going for the pickup?")}</T>
            <View style={{ flexDirection: "row", gap: space.sm }}>
              <Button testID="start-pickup" variant={done.start ? "outline" : "primary"} icon="navigation" title={done.start ? t("Started") : t("Start pickup")} disabled={!!done.start || busy} onPress={() => mark("start")} style={{ flex: 1, minHeight: 56 }} />
              <Button testID="reached" variant={done.reached ? "outline" : "secondary"} icon="map-pin" title={done.reached ? t("Reached") : t("I have reached")} disabled={!!done.reached || busy} onPress={() => mark("reached")} style={{ flex: 1, minHeight: 56 }} />
            </View>
            <T v="caption" color={colors.muted}>{t("The customer is told when you start and when you reach. Then do step 1 below.")}</T>
          </Card>
        ) : null}

        <View style={{ flexDirection: "row", gap: 4 }}>
          {steps.map((s, i) => <View key={s.key} style={{ flex: 1, height: 8, borderRadius: 4, backgroundColor: i < idx ? colors.success : i === idx ? colors.brandPrimary : colors.border }} />)}
        </View>

        {finished ? (
          <Card tone="sage" style={{ alignItems: "center", gap: space.sm }}>
            <Icon name="circle-check" size={48} color={colors.success} />
            <T v="h1">{t("Delivered. Well done!")}</T>
            <T style={BIG} color={colors.muted}>{t("You earned {amount}", { amount: rupees(j.pro_earning) })}</T>
            <Button title={t("Back to jobs")} onPress={() => router.replace("/pro")} style={{ alignSelf: "stretch", minHeight: 60 }} />
          </Card>
        ) : cur ? (
          <Card style={{ gap: space.lg }} testID={`step-${cur.key}`}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <View style={{ width: 56, height: 56, borderRadius: 28, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center" }}><Icon name={cur.icon as any} size={28} color={colors.brandPrimary} /></View>
              <View style={{ flex: 1 }}><T v="caption" color={colors.muted}>{t("STEP")} {Math.min(idx + 1, steps.length)} / {steps.length}</T><T v="h1" style={{ fontSize: 24 }}>{t(cur.title)}</T></View>
            </View>
            {waiting ? <View style={{ backgroundColor: colors.warningSoft, padding: space.md, borderRadius: radius.md }} testID="waiting-customer"><T weight="bold" style={BIG}>{t("Waiting for the customer to pay {amount} extra", { amount: rupees(j.balance_due) })}</T><T color={colors.muted}>{t("We have asked them. This unlocks by itself once they pay.")}</T></View> : null}
            <T style={BIG} color={colors.muted}>{t(cur.help)}</T>
            {"weight" in cur && cur.weight && cur.key === "collect" ? (
              <View style={{ gap: space.md }} testID="collect-lines">
                <T style={BIG} color={colors.muted}>{t("Booked")}: {(j.lines || []).map((l: any) => SERVICE[l.service]).join(" + ")}. {t("The customer pays the minimum load first and the rest for what you weigh.")}</T>
                <T weight="bold" style={BIG}>{t("What is in the bag?")}</T>
                <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                  {["wash_fold", "wash_iron", "iron_piece"].filter((sv) => j.speed !== "tez" || sv === "iron_piece").map((sv) => {
                    const on = picked.includes(sv);
                    return <Pressable key={sv} testID={`pick-${sv}`} accessibilityRole="button" onPress={() => togglePick(sv)} style={{ minHeight: 52, paddingHorizontal: space.md, borderRadius: radius.md, borderWidth: on ? 2 : 1, borderColor: on ? colors.brandPrimary : colors.border, backgroundColor: on ? colors.brandTertiary : colors.surfaceSecondary, alignItems: "center", justifyContent: "center" }}><T weight="bold" color={on ? colors.brandPrimary : colors.muted}>{SERVICE[sv]}</T></Pressable>;
                  })}
                </View>
                {picked.map((sv) => (
                  <View key={sv} style={{ gap: space.sm }}>
                    <T weight="bold" style={BIG}>{SERVICE[sv]}{picked.length > 1 ? "" : ""}: {isPiece(sv) ? t("pieces counted") : t("weight")}</T>
                    {isPiece(sv) ? <Stepper big value={qty[sv] || 1} onChange={(v) => setQty({ ...qty, [sv]: v })} min={1} max={120} step={1} unit={t("pieces")} /> : <Stepper big value={qty[sv] || 0.5} onChange={(v) => setQty({ ...qty, [sv]: v })} min={0.5} max={60} step={0.5} />}
                  </View>
                ))}
                {!pickedPiece && washKg > 0 ? <T weight="extrabold" style={{ fontSize: 20 }} testID="scale-total">{t("Scale total")}: {washKg} kg</T> : null}
                {picked.filter((x) => !isPiece(x)).length > 1 ? <T color={colors.muted}>{t("Put all the washing clothes on the scale together, take one photo, and split the weight between the services so they add up to the scale.")}</T> : null}
              </View>
            ) : "weight" in cur && cur.weight ? <><T style={BIG} color={colors.muted}>{piece ? t("Customer booked {n} pieces", { n: estQty }) : t("Customer booked {kg} kg", { kg: estKg })}</T>{piece ? <Stepper big value={kg} onChange={setKg} min={1} max={120} step={1} unit={t("pieces")} /> : <Stepper big value={kg} onChange={setKg} min={0.5} max={60} step={0.5} />}</> : null}
            {"photo" in cur && cur.photo ? (
              <View style={{ gap: space.sm }}>
                {photo ? <Image source={{ uri: photo.uri }} style={{ width: "100%", height: 200, borderRadius: radius.md }} /> : null}
                <Button testID="take-photo" variant={photo ? "outline" : "secondary"} icon="camera" title={photo ? t("Retake photo") : t(cur.key === "collect" && pickedPiece ? "Photo of the clothes" : cur.photo)} onPress={snap} style={{ minHeight: 60 }} />
                {cur.key === "collect" ? <Button testID="pick-photo" variant="outline" icon="image" title={t("Choose from gallery")} onPress={fromGallery} style={{ minHeight: 56 }} /> : null}
              </View>
            ) : null}
            {"otp" in cur && cur.otp ? <Input label={t("Or the customer's 4-digit code")} value={otp} onChangeText={(v) => setOtp(v.replace(/\D/g, "").slice(0, 4))} keyboardType="number-pad" testID="deliver-otp" /> : null}
            <Button testID="step-go" title={cur.key === "wash" || cur.key === "dry" || cur.key === "fold" ? t("Done") : t(cur.title)} loading={busy} disabled={!canGo} onPress={go} style={{ minHeight: 64 }} />
          </Card>
        ) : null}

        {canBack ? (
          <View style={{ gap: space.sm }}>
            <Button testID="go-back" variant={confirmBack ? "danger" : "outline"} icon="undo-2" title={confirmBack ? t("Tap again to go back to step 1") : t("Made a mistake? Go back to step 1")} loading={busy} onPress={goBack} style={{ minHeight: 56 }} />
            {confirmBack ? <T color={colors.muted}>{t("This clears the weight and photo so you can do step 1 again. The customer's payment is settled again on the new weight.")}</T> : null}
          </View>
        ) : null}

        {j.photos?.bag ? <View style={{ flexDirection: "row", gap: space.sm }}>{[j.photos.bag, j.photos.scale, j.photos.door].filter(Boolean).map((u: string) => <Image key={u} source={{ uri: fileUrl(u) }} style={{ width: 84, height: 84, borderRadius: radius.md }} />)}</View> : null}
      </ScrollView>
      <Sheet visible={help} onClose={() => setHelp(false)} title={t("Need help?")}>
        {j.status === "assigned" ? <Button testID="hand-back" variant="outline" title={t("I cannot do this job")} onPress={() => act("need_help")} style={{ minHeight: 60 }} /> : null}
        <Button testID="sos" variant="danger" title={t("Emergency: call TezHelp")} onPress={() => act("sos")} style={{ minHeight: 60 }} />
      </Sheet>
    </View>
  );
}
