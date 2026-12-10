import React, { useState } from "react";
import { View } from "react-native";
import { Image } from "expo-image";

import { fileUrl } from "@/src/api";
import { useLoad } from "@/src/admin/useLoad";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Loading, T } from "@/src/ui";

const LABEL: Record<string, string> = {
  upcoming: "Not started", open: "Check-in open", late_not_in: "Late, not in", in: "In", done: "Done", no_checkout: "No check-out", no_show: "No show", absent: "Absent", leave: "On leave",
};
const ymd = (d: Date) => d.toLocaleDateString("en-CA");
const shift = (s: string, n: number) => { const d = new Date(s + "T12:00:00"); d.setDate(d.getDate() + n); return ymd(d); };
const hm = (iso?: string) => (iso ? new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : "");

/** Who turned up and which checklist tasks are done, for one day. Read only. */
export function TodayTab({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const [date, setDate] = useState(ymd(new Date()));
  const [view, setView] = useState<"att" | "list" | "visits">("att");
  const att = useLoad<any>(`/office/attendance?date=${date}`, [date, tick]);
  const lists = useLoad<any>(`/office/checklists?date=${date}`, [date, tick]);
  const vis = useLoad<any>(`/office/visits?date=${date}`, [date, tick]);
  const c = att.data?.counts;
  const stat = (label: string, v: number, warn?: boolean) => (
    <Card style={{ flex: 1, minWidth: 80 }}><T v="caption" color={colors.muted}>{label}</T><T v="h1" color={warn && v ? colors.error : colors.onSurface}>{v}</T></Card>
  );
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <Chip label="Attendance" selected={view === "att"} onPress={() => setView("att")} testID="off-tab-att" />
        <Chip label="Checklists" selected={view === "list"} onPress={() => setView("list")} testID="off-tab-list" />
        <Chip label="Washrooms & supplies" selected={view === "visits"} onPress={() => setView("visits")} testID="off-tab-visits" />
      </View>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <Button small variant="light" icon="chevron-left" title="Prev" onPress={() => setDate(shift(date, -1))} />
        <View style={{ flex: 1, alignItems: "center" }}>
          <T v="h3">{new Date(date + "T12:00:00").toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "short" })}</T>
          {date !== ymd(new Date()) ? <T v="caption" color={colors.brandPrimary} onPress={() => setDate(ymd(new Date()))}>Back to today</T> : null}
        </View>
        <Button small variant="light" icon="chevron-right" title="Next" onPress={() => setDate(shift(date, 1))} />
      </View>
      {view === "visits" ? (vis.error ? <ErrorView message={vis.error} onRetry={vis.load} /> : !vis.data ? <Loading /> : (
        <>
          <View style={{ flexDirection: "row", gap: space.sm }}>{stat("Washrooms cleaned", vis.data.washroom)}{stat("Restocks", vis.data.supply)}{stat("In progress", vis.data.in_progress)}</View>
          {!vis.data.visits.length ? <Empty icon="droplet" title="Nothing logged yet" text="When staff scan a washroom or supply QR, each visit shows here with its photos and time. Print the codes under Team, QR codes." /> : vis.data.visits.map((v: any) => (
            <Card key={v.id} style={{ gap: space.xs }}>
              <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}><T weight="bold" style={{ flex: 1 }}>{v.zone_name}</T><Badge label={v.status === "done" ? `${v.minutes} min` : "In progress"} /></View>
              <T v="small" color={colors.muted}>{v.partner_name} · {v.site_name} · {hm(v.started_at)}{v.ended_at ? ` to ${hm(v.ended_at)}` : ""}</T>
              {v.items?.length ? <T v="small">{v.items.map((i: any) => `${i.qty} ${i.unit} ${i.item}`).join(" · ")}</T> : null}
              <View style={{ flexDirection: "row", gap: space.xs }}>{[v.selfie_url, v.before_url, v.after_url].filter(Boolean).map((u: string, i: number) => <Image key={i} source={{ uri: fileUrl(u) }} style={{ width: 64, height: 64, borderRadius: 10 }} contentFit="cover" />)}</View>
              <T v="caption" color={colors.muted}>{[v.selfie_url ? "selfie" : "", v.before_url ? "before" : "", v.after_url ? "after" : ""].filter(Boolean).join(" · ")}</T>
            </Card>
          ))}
        </>
      )) : view === "att" ? (att.error ? <ErrorView message={att.error} onRetry={att.load} /> : !att.data ? <Loading /> : (
        <>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{stat("Expected", c.expected)}{stat("Present", c.present)}{stat("Late", c.late, true)}{stat("Missing", c.missing, true)}</View>
          {!att.data.rows.length ? <Empty icon="calendar" title="No shifts this day" text="Add your staff to a site under Team. Shifts follow the site's working days." /> : att.data.rows.map((r: any) => (
            <Card key={r.id} style={{ gap: 4 }}>
              <View style={{ flexDirection: "row", gap: space.md }}>
                {r.check_in?.photo_url ? <Image source={{ uri: fileUrl(r.check_in.photo_url) }} style={{ width: 56, height: 56, borderRadius: 12 }} contentFit="cover" /> : <View style={{ width: 56, height: 56, borderRadius: 12, backgroundColor: colors.surfaceTertiary }} />}
                <View style={{ flex: 1, gap: 2 }}>
                  <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}>
                    <T weight="bold" style={{ flex: 1 }}>{r.partner_name} <T v="caption" color={colors.muted}>{r.role}</T></T>
                    <Badge label={LABEL[r.state] || r.state} />
                  </View>
                  <T v="small" color={colors.muted}>{r.site_name} · {r.start} to {r.end}{r.check_in?.at ? ` · in ${hm(r.check_in.at)}` : ""}{r.check_out?.at ? ` · out ${hm(r.check_out.at)}` : ""}</T>
                </View>
              </View>
            </Card>
          ))}
        </>
      )) : (lists.error ? <ErrorView message={lists.error} onRetry={lists.load} /> : !lists.data ? <Loading /> : !lists.data.runs.length ? <Empty icon="clipboard-check" title="No checklists this day" text="Each site gets a standard checklist. Edit it under Team." /> : (
        <>
          <Card tone="sage"><T v="caption" color={colors.muted}>Overall completion</T><T v="h1">{lists.data.pct}%</T><T v="caption" color={colors.muted}>{lists.data.done} of {lists.data.total} tasks done</T></Card>
          {lists.data.runs.map((r: any) => (
            <Card key={r.id} style={{ gap: space.xs }}>
              <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T v="h3" style={{ flex: 1 }}>{r.site_name}</T><T v="h3" color={r.pct === 100 ? colors.success : colors.warning}>{r.done}/{r.total}</T></View>
              {r.items.map((it: any) => (
                <View key={it.task_id} style={{ flexDirection: "row", gap: space.sm, alignItems: "center", paddingVertical: 4 }}>
                  <T style={{ width: 22 }} color={it.done ? colors.success : colors.muted}>{it.done ? "✓" : "○"}</T>
                  <View style={{ flex: 1 }}>
                    <T color={it.done ? colors.onSurface : colors.muted}>{it.title}</T>
                    {it.done ? <T v="caption" color={colors.muted}>{it.done_by_name} · {hm(it.started_at)}{it.started_at ? " to " : ""}{hm(it.done_at)}{it.minutes != null ? ` (${it.minutes} min)` : ""}{it.note ? ` · ${it.note}` : ""}</T> : null}
                  </View>
                  {it.photo_url ? <Image source={{ uri: fileUrl(it.photo_url) }} style={{ width: 44, height: 44, borderRadius: 8 }} contentFit="cover" /> : null}
                </View>
              ))}
            </Card>
          ))}
        </>
      ))}
    </View>
  );
}
