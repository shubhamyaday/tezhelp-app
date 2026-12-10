import React, { useEffect, useState } from "react";
import { Linking, View } from "react-native";

import { api, money } from "@/src/api";
import { useLoad } from "@/src/admin/useLoad";
import { radius, space, useTheme } from "@/src/theme";
import { Badge, Button, Card, ErrorView, Icon, Loading, T, toast } from "@/src/ui";
import { enablePush, pushState, type PushState } from "./webpush";

function Stat({ label, value, hint, bad, onPress }: { label: string; value: string | number; hint?: string; bad?: boolean; onPress?: () => void }) {
  const { colors } = useTheme();
  return (
    <Card onPress={onPress} style={{ width: "48%", gap: 2, padding: space.lg, borderRadius: radius.lg }}>
      <T v="caption" color={colors.muted}>{label}</T>
      <T v="h1" color={bad ? colors.error : colors.onSurface}>{value}</T>
      {hint ? <T v="caption" color={colors.muted}>{hint}</T> : null}
    </Card>
  );
}

function PushCard() {
  const { colors } = useTheme();
  const [st, setSt] = useState<PushState>("on");
  useEffect(() => { pushState().then(setSt); }, []);
  if (st === "on" || st === "unsupported") return null;
  const turnOn = async () => { try { setSt(await enablePush()); } catch (e: any) { toast(e.message || "Could not turn on notifications", "error"); } };
  return (
    <Card tone="sage" style={{ gap: space.sm }} testID="office-push-card">
      <T weight="bold">Get an alert the moment staff are late</T>
      <T color={colors.muted}>{st === "denied" ? "Notifications are blocked in your browser. Allow them for this site in the browser settings." : "Turn on notifications on this device. We will tell you if someone has not checked in, or a problem is reported."}</T>
      {st !== "denied" ? <View style={{ flexDirection: "row" }}><Button small icon="bell" title="Turn on notifications" onPress={turnOn} testID="office-push-on" /></View> : null}
    </Card>
  );
}

/** What an HR or admin needs at a glance: who is in, what is wrong, and what needs a decision. */
export function OverviewTab({ tick, go }: { tick: number; go: (t: string) => void }) {
  const { colors } = useTheme();
  const q = useLoad<any>("/office/pulse", [tick]);
  const [busy, setBusy] = useState("");
  useEffect(() => { const id = setInterval(q.load, 60000); return () => clearInterval(id); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  const d = q.data, a = d.attendance;
  const act = async (path: string, ok: string, id: string) => {
    setBusy(id);
    try { await api(path, { body: {} }); toast(ok); q.load(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const offers = d.replacements.filter((r: any) => ["offered", "requested", "assigned"].includes(r.status));
  const dismiss = async () => { try { await api("/office/alerts/read", { body: {} }); q.load(); } catch {} };
  const hm = (iso?: string) => (iso ? new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : "");
  return (
    <View style={{ gap: space.lg }}>
      <PushCard />
      {d.unread_alerts ? (
        <Card style={{ gap: space.sm, borderLeftWidth: 4, borderLeftColor: colors.warning }} testID="office-alerts">
          <View style={{ flexDirection: "row", alignItems: "center" }}><T v="label" style={{ flex: 1 }}>New alerts</T><Button small variant="light" title="Dismiss" onPress={dismiss} /></View>
          {d.alerts.filter((x: any) => !x.read).map((x: any) => <View key={x.id}><T weight="bold">{x.title}</T><T v="small" color={colors.muted}>{x.body}</T></View>)}
        </Card>
      ) : null}

      {offers.map((r: any) => (
        <Card key={r.id} style={{ gap: space.sm }} testID={`office-replacement-${r.id}`}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <Icon name="user-plus" size={20} color={colors.brandPrimary} />
            <T v="h3" style={{ flex: 1 }}>Replacement for {r.missing_name}</T>
            <Badge label={r.status === "offered" ? "Offer" : r.status === "requested" ? "Requested" : "On the way"} />
          </View>
          <T color={colors.muted}>{r.site_name} · today {r.start} to {r.end}</T>
          {r.status === "offered" ? (
            <>
              <T>TezHelp can send a {r.role} today for <T weight="bold">{money(r.price)}</T> (+ GST). Ready within {r.tat_minutes} minutes.</T>
              <View style={{ flexDirection: "row", gap: space.sm }}>
                <Button small title={`Send a replacement · ${money(r.price)}`} loading={busy === r.id} onPress={() => act(`/office/replacements/${r.id}/accept`, "Requested. TezHelp is on it.", r.id)} testID="office-replacement-accept" />
                <Button small variant="ghost" title="No thanks" onPress={() => act(`/office/replacements/${r.id}/decline`, "Okay", r.id)} />
              </View>
            </>
          ) : r.status === "requested" ? <T>Requested. Someone will be at your site by {hm(r.deadline)}.</T> : <T>{r.assigned_name} {r.assigned_mobile ? `(${r.assigned_mobile})` : ""} is covering today.</T>}
        </Card>
      ))}

      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md, justifyContent: "space-between" }}>
        <Stat label="On site now" value={a.in} hint={`${a.present} of ${a.expected} shifts started`} onPress={() => go("today")} />
        <Stat label="Not turned up" value={a.missing} bad={!!a.missing} hint={a.late ? `${a.late} came late` : "Nobody late"} onPress={() => go("today")} />
        <Stat label="Checklist done" value={d.checklists.total ? `${d.checklists.pct}%` : "–"} hint={d.checklists.total ? `${d.checklists.done} of ${d.checklists.total} tasks` : "No checklist today"} onPress={() => go("today")} />
        <Stat label="Washrooms cleaned" value={d.visits.washroom} hint={`${d.visits.supply} restocks${d.visits.in_progress ? ` · ${d.visits.in_progress} in progress` : ""}`} onPress={() => go("today")} />
        <Stat label="Open problems" value={d.problem_counts.open} bad={!!d.problem_counts.urgent} hint={d.problem_counts.to_close ? `${d.problem_counts.to_close} fixed, to close` : d.problem_counts.urgent ? `${d.problem_counts.urgent} urgent` : "All clear"} onPress={() => go("repairs")} />
      </View>

      {d.missing.length ? (
        <View style={{ gap: space.sm }}>
          <T v="label" color={colors.muted}>NOT CHECKED IN</T>
          {d.missing.map((m: any, i: number) => (
            <Card key={i} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <View style={{ flex: 1 }}><T weight="bold">{m.partner_name}</T><T v="caption" color={colors.muted}>{m.site_name} · from {m.start}</T></View>
              {m.partner_mobile ? <Button small variant="light" icon="phone" title="Call" onPress={() => Linking.openURL(`tel:${m.partner_mobile.startsWith("+") ? m.partner_mobile : `+91${m.partner_mobile}`}`)} /> : null}
            </Card>
          ))}
        </View>
      ) : null}

      {d.problems.length ? (
        <View style={{ gap: space.sm }}>
          <View style={{ flexDirection: "row", alignItems: "center" }}><T v="label" color={colors.muted} style={{ flex: 1 }}>PROBLEMS</T><Button small variant="ghost" title="See all" onPress={() => go("repairs")} /></View>
          {d.problems.slice(0, 3).map((p: any) => <Card key={p.id} onPress={() => go("repairs")}><View style={{ flexDirection: "row", gap: space.sm }}><T weight="bold" style={{ flex: 1 }}>{p.title}</T>{p.priority === "urgent" ? <Badge label="Urgent" /> : null}</View><T v="caption" color={colors.muted}>{p.site_name} · {p.status === "resolved" ? "Fixed, please close" : p.handler === "tezhelp" ? "TezHelp is handling" : "You are handling"}</T></Card>)}
        </View>
      ) : null}
    </View>
  );
}
