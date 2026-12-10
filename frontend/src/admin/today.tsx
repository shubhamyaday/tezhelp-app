import React, { useState } from "react";
import { Linking, View } from "react-native";

import { api, money } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { useWide } from "@/src/useWide";
import { Badge, Button, Card, ErrorView, Icon, Loading, Sheet, T, toast } from "@/src/ui";
import { ScrollView } from "react-native";
import { monthLabel } from "./monthNav";
import { useLoad } from "./useLoad";

type P = { tick: number; go: (s: string) => void };

function Stat({ label, value, hint, tone, onPress, testID }: { label: string; value: string | number; hint?: string; tone?: "bad" | "good"; onPress?: () => void; testID?: string }) {
  const { colors } = useTheme();
  const wide = useWide();
  const c = tone === "bad" ? colors.error : tone === "good" ? colors.success : colors.onSurface;
  return (
    <Card onPress={onPress} testID={testID} style={{ width: wide ? "23.5%" : "48%", gap: 2, padding: space.lg, borderRadius: radius.lg }}>
      <T v="caption" color={colors.muted}>{label}</T>
      <T v="h1" color={c}>{value}</T>
      {hint ? <T v="caption" color={colors.muted}>{hint}</T> : null}
    </Card>
  );
}

function Alert({ icon, title, text, onPress, tone }: { icon: string; title: string; text?: string; onPress: () => void; tone?: "bad" | "warn" }) {
  const { colors } = useTheme();
  return (
    <Card onPress={onPress} style={{ flexDirection: "row", alignItems: "center", gap: space.md, borderLeftWidth: 4, borderLeftColor: tone === "bad" ? "#C0392B" : colors.warning }}>
      <Icon name={icon as any} size={22} color={tone === "bad" ? "#C0392B" : colors.warning} />
      <View style={{ flex: 1 }}><T weight="bold">{title}</T>{text ? <T v="caption" color={colors.muted}>{text}</T> : null}</View>
      <Icon name="chevron-right" size={18} color={colors.muted} />
    </Card>
  );
}

/** Offices that asked for a same-day replacement. TezHelp picks one of its own staff. */
function Replacements({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const q = useLoad<any[]>("/admin/b2b/replacements", [tick]);
  const pool = useLoad<any[]>("/admin/b2b/staff", []);
  const [sel, setSel] = useState<any>(null);
  const pick = async (pid: string) => {
    try { await api(`/admin/b2b/replacements/${sel.id}/assign`, { body: { partner_id: pid } }); toast("Assigned. The office has been told."); setSel(null); q.load(); }
    catch (e: any) { toast(e.message, "error"); }
  };
  const hm = (iso?: string) => (iso ? new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : "");
  if (!q.data?.length) return null;
  return (
    <View style={{ gap: space.sm }}>
      <T v="h2">Replacement requests</T>
      {q.data.map((r: any) => (
        <Card key={r.id} style={{ gap: 4, borderLeftWidth: 4, borderLeftColor: r.status === "requested" ? "#C0392B" : colors.success }} testID={`rep-${r.id}`}>
          <View style={{ flexDirection: "row", gap: space.sm }}><T weight="bold" style={{ flex: 1 }}>{r.client_name} · {r.site_name}</T><Badge label={r.status === "requested" ? "Needs someone" : "Assigned"} /></View>
          <T v="small" color={colors.muted}>{r.role} for {r.date}, {r.start} to {r.end} · replacing {r.missing_name} · {money(r.price)}{r.status === "requested" ? ` · must arrive by ${hm(r.deadline)}` : ` · ${r.assigned_name} ${r.assigned_mobile || ""}`}</T>
          {r.status === "requested" ? <View style={{ flexDirection: "row" }}><Button small title="Assign someone" onPress={() => setSel(r)} testID={`rep-assign-${r.id}`} /></View> : null}
        </Card>
      ))}
      <Sheet visible={!!sel} onClose={() => setSel(null)} title="Who goes?">
        <ScrollView contentContainerStyle={{ gap: space.md }}>
          {(pool.data || []).map((p) => <Card key={p.id} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}><View style={{ flex: 1 }}><T weight="bold">{p.name}</T><T v="caption" color={colors.muted}>{p.mobile}</T></View><Button small title="Send" onPress={() => pick(p.id)} /></Card>)}
        </ScrollView>
      </Sheet>
    </View>
  );
}

/** The home screen: what needs the office's attention right now. */
export function TodaySection({ tick, go }: P) {
  const { colors } = useTheme();
  const q = useLoad<any>("/admin/b2b/today", [tick]);
  const al = useLoad<any>("/admin/b2b/alerts", [tick]);
  const dismiss = async () => { try { await api("/admin/b2b/alerts/read", { body: {} }); al.load(); } catch {} };
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  const d = q.data, a = d.attendance, tk = d.tickets;
  const nothing = !d.attention.length && !d.urgent_tickets.length && !d.enquiries && !d.to_bill.count && !d.invoices.overdue_count && !d.invoices.drafts && !tk.to_review;
  return (
    <View style={{ gap: space.lg }}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md, justifyContent: "space-between" }}>
        <Stat label="On site now" value={a.in} hint={`${a.done} finished · ${a.expected} shifts today`} onPress={() => go("attendance")} testID="today-onsite" />
        <Stat label="Not turned up" value={a.missing} tone={a.missing ? "bad" : "good"} hint={a.late ? `${a.late} checked in late` : "Nobody late"} onPress={() => go("attendance")} />
        <Stat label="Checklists done" value={d.checklists.pct == null ? "–" : `${d.checklists.pct}%`} hint={d.checklists.total ? `${d.checklists.done} of ${d.checklists.total} tasks` : "No checklists today"} onPress={() => go("attendance")} />
        <Stat label="Open repairs" value={tk.active} tone={tk.overdue ? "bad" : undefined} hint={tk.overdue ? `${tk.overdue} waiting over 4 hours` : `${tk.to_review} to review`} onPress={() => go("tickets")} />
      </View>

      {al.data?.unread ? (
        <Card tone="sage" style={{ gap: space.sm }} testID="today-alerts">
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <T v="label" style={{ flex: 1 }}>New alerts</T>
            <Button small variant="light" title="Dismiss all" onPress={dismiss} testID="today-alerts-dismiss" />
          </View>
          {al.data.alerts.filter((x: any) => !x.read).map((x: any) => (
            <View key={x.id}><T weight="bold">{x.title}</T><T v="caption" color={colors.muted}>{x.body}</T></View>
          ))}
        </Card>
      ) : null}

      <Replacements tick={tick} />
      <T v="h2">Needs your attention</T>
      {nothing ? <Card tone="sage"><T weight="bold">All clear</T><T color={colors.muted}>Nobody is missing, no repairs are stuck, and nothing is waiting to be billed.</T></Card> : null}
      {d.attention.map((x: any) => (
        <Card key={x.id} style={{ flexDirection: "row", alignItems: "center", gap: space.md, borderLeftWidth: 4, borderLeftColor: "#C0392B" }}>
          <View style={{ flex: 1 }}>
            <T weight="bold">{x.partner_name} {x.state === "absent" ? "is marked absent" : "has not checked in"}</T>
            <T v="caption" color={colors.muted}>{x.client_name} · {x.site_name} · shift from {x.start}</T>
          </View>
          <Button small variant="light" icon="phone" title="Call" onPress={() => Linking.openURL(`tel:+91${x.partner_mobile}`)} />
          <Button small variant="outline" title="Cover" onPress={() => go("attendance")} />
        </Card>
      ))}
      {d.urgent_tickets.map((t: any) => <Alert key={t.id} tone={t.overdue ? "bad" : "warn"} icon="wrench" title={`${t.ticket_no}: ${t.title}`} text={t.overdue ? "Nobody assigned for over 4 hours" : "Urgent"} onPress={() => go("tickets")} />)}
      {tk.to_review ? <Alert icon="check-circle" title={`${tk.to_review} repair${tk.to_review > 1 ? "s" : ""} fixed, waiting for you to close`} onPress={() => go("tickets")} /> : null}
      {d.enquiries ? <Alert icon="building" title={`${d.enquiries} new office enquir${d.enquiries > 1 ? "ies" : "y"}`} text="Call them back today" onPress={() => go("office_leads")} /> : null}
      {d.to_bill.count ? <Alert icon="receipt" title={`${d.to_bill.count} client${d.to_bill.count > 1 ? "s" : ""} not invoiced for ${monthLabel(d.to_bill.month)}`} onPress={() => go("billing")} /> : null}
      {d.invoices.drafts ? <Alert icon="file-text" title={`${d.invoices.drafts} draft invoice${d.invoices.drafts > 1 ? "s" : ""} to review and issue`} onPress={() => go("billing")} /> : null}
      {d.invoices.overdue_count ? <Alert tone="bad" icon="alert-triangle" title={`${money(d.invoices.overdue)} overdue from ${d.invoices.overdue_count} invoice${d.invoices.overdue_count > 1 ? "s" : ""}`} onPress={() => go("billing")} /> : null}

      <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
        <Badge label={`${d.clients.live} live clients`} />
        <Badge label={`${money(d.invoices.outstanding)} to collect`} />
      </View>
    </View>
  );
}
