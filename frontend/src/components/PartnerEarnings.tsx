import React, { useCallback, useState } from "react";
import { View } from "react-native";
import { useFocusEffect } from "expo-router";

import { api, fmtDate, money } from "@/src/api";
import { useT } from "@/src/i18n";
import { space, useTheme } from "@/src/theme";
import { Card, ErrorView, Icon, Loading, Row, T } from "@/src/ui";

/** Part-time partners are paid per job, so they see what they've earned and what's still to be paid. Full-time partners never see this. */
export default function PartnerEarnings({ incentive = false }: { incentive?: boolean }) {
  const { colors } = useTheme();
  const { t } = useT();
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState(false);
  const load = useCallback(async () => { setErr(""); try { setD(await api("/partner/earnings")); } catch (e: any) { setErr(e.message); } }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  if (err) return <ErrorView message={err} onRetry={load} />;
  if (!d) return <Loading />;
  return (
    <Card tone="sage" onPress={() => setOpen(!open)} testID="partner-earnings" style={{ gap: space.sm }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <Icon name="wallet" size={22} color={colors.brandPrimary} />
        <T v="h3" style={{ flex: 1 }}>{incentive ? t("Your incentives") : t("Your earnings")}</T>
        <Icon name={open ? "chevron-up" : "chevron-down"} size={16} color={colors.muted} />
      </View>
      <View style={{ flexDirection: "row", gap: space.md }}>
        <View style={{ flex: 1 }}><T v="caption" color={colors.muted}>{t("This month")}</T><T v="h2">{money(d.earned_month)}</T></View>
        <View style={{ flex: 1 }}><T v="caption" color={colors.muted}>{t("To be paid")}</T><T v="h2">{money(d.due)}</T></View>
        <View style={{ flex: 1 }}><T v="caption" color={colors.muted}>{t("Paid so far")}</T><T v="h2">{money(d.paid_total)}</T></View>
      </View>
      {d.on_hold ? <T v="small" color={colors.error}>Payouts on hold: {d.on_hold}. Please contact TezHelp.</T> : null}
      {d.processing > 0 ? <T v="small" weight="semibold">{t("{amount} is being sent to you now.", { amount: money(d.processing) })}</T> : null}
      {open ? (
        <View style={{ gap: 4, borderTopWidth: 1, borderTopColor: colors.border, paddingTop: space.sm }}>
          {d.adjustments.map((a: any) => <Row key={a.id} label={a.reason} value={money(a.amount)} />)}
          {d.jobs.length ? d.jobs.slice(0, 30).map((j: any) => <Row key={j.booking_id} label={`${j.service_name}${(j.source === "incentive" || j.source === "service") && j.units ? ` · ${[j.per_visit > 0 ? money(j.per_visit) : "", j.per_unit > 0 ? `${j.units} × ${money(j.per_unit)}` : ""].filter(Boolean).join(" + ")}` : ""} · ${fmtDate(j.date)}${j.state === "paid" ? ` · ${t("paid")}` : j.state === "processing" ? ` · ${t("processing")}` : ""}`} value={money(j.amount)} />) : <T v="small" color={colors.muted}>{t("Completed jobs will show here with your pay for each.")}</T>}
          {d.payouts.length ? <T v="h3" style={{ marginTop: space.sm }}>{t("Payments")}</T> : null}
          {d.payouts.map((p: any) => <Row key={p.id} label={p.status === "processing" ? `${fmtDate(p.started_at.slice(0, 10))} · ${p.method.toUpperCase()} · ${t("processing")}` : `${fmtDate(p.paid_at.slice(0, 10))} · ${p.method.toUpperCase()} · ${p.reference}`} value={money(p.amount)} />)}
        </View>
      ) : <T v="caption" color={colors.muted}>{incentive ? t("Tap to see each job. Incentives are paid on top of your salary.") : t("Tap to see each job. You're paid per completed job.")}</T>}
    </Card>
  );
}
