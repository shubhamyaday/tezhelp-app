import React, { useEffect, useState } from "react";
import { Pressable, View } from "react-native";
import { useRouter } from "expo-router";

import { api } from "@/src/api";
import { useT } from "@/src/i18n";
import { SERVICE, SPEED, Pill, STATUS_LABEL, istTime, qtyText, rupees, usePoll } from "@/src/laundry/kit";
import { flushQueue } from "@/src/laundry/pro/queue";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Empty, ErrorView, Icon, Loading, T, toast } from "@/src/ui";

const BIG = { fontSize: 18, lineHeight: 26 } as const;

function Countdown({ seconds }: { seconds: number }) {
  const [s, setS] = useState(seconds);
  useEffect(() => { setS(seconds); const id = setInterval(() => setS((x) => Math.max(0, x - 1)), 1000); return () => clearInterval(id); }, [seconds]);
  return <T weight="bold" color={s < 60 ? "#B42318" : "#B7791F"} style={BIG}>{Math.floor(s / 60)}:{String(s % 60).padStart(2, "0")}</T>;
}

export function JobsTab({ me, reloadMe, tick }: { me: any; reloadMe: () => void; tick: number }) {
  const { colors } = useTheme();
  const { t } = useT();
  const router = useRouter();
  const offers = usePoll<any[]>("/laundry/pro/offers", [tick, me?.status], 5);
  const jobs = usePoll<any[]>("/laundry/pro/jobs", [tick, me?.status], 8);
  const [busy, setBusy] = useState("");
  useEffect(() => { flushQueue().then((n) => { if (n) jobs.reload(); }); }, [tick]); // eslint-disable-line

  if (me.status === "applied") return <Empty icon="clock" title={t("Your application is with TezHelp")} text={t("We are checking your details and ID photos. Once you are approved you can go online and take jobs. You will get a message here.")} />;
  if (me.status === "suspended") return <Empty icon="ban" title={t("Your account is paused")} text={t("Please call TezHelp support.")} />;

  const toggle = async () => { try { await api("/laundry/pro/online", { body: { online: !me.online } }); reloadMe(); } catch (e: any) { toast(e.message, "error"); } };
  const accept = async (id: string) => {
    setBusy(id);
    try { const j = await api(`/laundry/pro/offers/${id}/accept`, { method: "POST", body: {} }); toast(t("Job is yours!")); router.push(`/pro/job/${j.id}` as any); } catch (e: any) { toast(e.message, "error"); offers.reload(); } finally { setBusy(""); }
  };
  return (
    <View style={{ gap: space.lg }}>
      <Pressable testID="online-switch" onPress={toggle} style={{ minHeight: 72, borderRadius: 18, padding: space.lg, flexDirection: "row", alignItems: "center", gap: space.md, backgroundColor: me.online ? "#16847A" : colors.surfaceTertiary }}>
        <Icon name="power" size={30} color={me.online ? "#fff" : colors.muted} />
        <View style={{ flex: 1 }}>
          <T weight="extrabold" style={{ fontSize: 20, lineHeight: 26 }} color={me.online ? "#fff" : colors.onSurface}>{me.online ? t("You are online") : t("You are offline")}</T>
          <T style={BIG} color={me.online ? "#E6F4EC" : colors.muted}>{me.online ? t("You will get new jobs") : t("Tap to start getting jobs")}</T>
        </View>
      </Pressable>

      {offers.data?.length ? <T v="h2" style={{ fontSize: 22 }}>{t("New job")}</T> : null}
      {offers.data?.map((o) => (
        <Card key={o.id} testID={`offer-${o.id}`} style={{ gap: space.md, borderColor: colors.brandPrimary, borderWidth: 2, backgroundColor: colors.blushSoft }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
            <T weight="extrabold" color={colors.success} style={{ fontSize: 26, lineHeight: 32 }}>{t("You earn")} {rupees(o.earning)}</T>
            <Countdown seconds={o.seconds_left} />
          </View>
          <T style={BIG}>{(o.lines?.length > 1 ? o.lines.map((l: any) => SERVICE[l.service]).join(" + ") : SERVICE[o.service])} · {o.lines?.length > 1 ? t("weigh at door") : qtyText(o.service, o.est_grams)}{o.speed === "express" ? ` · ${t("Express")}` : o.speed === "tez" ? ` · ${t("Tez: 120 minutes")}` : ""}</T>
          <T style={BIG} color={colors.muted}>{t("Pickup")} {o.slot.label}</T>
          <T style={BIG} color={colors.muted}>{t("Pincode")} {o.pincode}{o.distance_km != null ? ` · ${o.distance_km} km ${t("away")}` : ""}</T>
          <Button testID="accept-job" title={t("Accept")} loading={busy === o.id} onPress={() => accept(o.id)} style={{ minHeight: 60 }} />
          <Button variant="ghost" title={t("Not now")} onPress={async () => { await api(`/laundry/pro/offers/${o.id}/decline`, { method: "POST", body: {} }); offers.reload(); }} />
        </Card>
      ))}

      <T v="h2" style={{ fontSize: 22 }}>{t("My jobs")}</T>
      {!jobs.data && !jobs.error ? <Loading /> : null}
      {jobs.error && !jobs.data ? <ErrorView message={jobs.error} onRetry={jobs.reload} /> : null}
      {jobs.data && !jobs.data.length ? <Card tone="sage"><T style={BIG}>{me.online ? t("No jobs right now. We will tell you when one comes.") : t("Go online to get jobs.")}</T></Card> : null}
      {jobs.data?.map((j) => (
        <Card key={j.id} testID={`job-${j.no}`} onPress={() => router.push(`/pro/job/${j.id}` as any)} style={{ gap: 6 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}><T weight="bold" style={BIG}>{j.no}</T><Pill text={t(STATUS_LABEL[j.status])} color="#8E7CC3" /></View>
          <T style={BIG}>{(j.lines?.length > 1 ? j.lines.map((l: any) => SERVICE[l.service]).join(" + ") : SERVICE[j.service])} · {j.lines?.length > 1 && !j.final_grams ? t("weigh at door") : qtyText(j.service, j.final_grams || j.est_grams)}</T>
          <T style={BIG} color={colors.muted}>{j.flat}, {j.address}</T>
          <T style={BIG} color={colors.muted}>{j.slot?.label}</T>
          <T weight="bold" color={colors.success} style={BIG}>{t("You earn")} {rupees(j.pro_earning)}</T>
        </Card>
      ))}
    </View>
  );
}
