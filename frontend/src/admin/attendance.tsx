import React, { useState } from "react";
import { Linking, ScrollView, View } from "react-native";
import { Image } from "expo-image";

import { api, fileUrl } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Input, Loading, Sheet, T, toast } from "@/src/ui";
import { useLoad } from "./useLoad";

type P = { tick: number; go: (s: string) => void };

const LABEL: Record<string, string> = {
  upcoming: "Not started", open: "Check-in open", late_not_in: "Late, not in", in: "In", done: "Done", no_checkout: "No check-out", no_show: "No show", absent: "Absent", leave: "On leave",
};
const ymd = (d: Date) => d.toLocaleDateString("en-CA");
const shift = (s: string, n: number) => { const d = new Date(s + "T12:00:00"); d.setDate(d.getDate() + n); return ymd(d); };
const hm = (iso?: string) => (iso ? new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : "");

function CoverSheet({ row, onClose, onDone }: { row: any; onClose: () => void; onDone: () => void }) {
  const { colors } = useTheme();
  const pool = useLoad<any[]>("/admin/b2b/staff", []);
  const add = async (pid: string) => {
    try { await api("/admin/b2b/attendance/cover", { body: { site_id: row.site_id, date: row.date, partner_id: pid, covering: row.partner_name } }); toast("Cover added and told"); onDone(); onClose(); }
    catch (e: any) { toast(e.message, "error"); }
  };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }}>
      <T color={colors.muted}>Pick someone to cover {row.partner_name} at {row.site_name} on {row.date}.</T>
      {pool.error ? <ErrorView message={pool.error} onRetry={pool.load} /> : !pool.data ? <Loading /> : pool.data.filter((p) => p.id !== row.partner_id).map((p) => (
        <Card key={p.id} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <View style={{ flex: 1 }}><T weight="bold">{p.name}</T><T v="caption" color={colors.muted}>{p.mobile}</T></View>
          <Button small title="Cover" onPress={() => add(p.id)} testID={`cover-${p.id}`} />
        </Card>
      ))}
    </ScrollView>
  );
}

function MarkSheet({ row, status, onClose, onDone }: { row: any; status: "present" | "absent"; onClose: () => void; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try { await api(`/admin/b2b/attendance/${row.id}/mark`, { body: { status, note } }); toast(`Marked ${status}`); onDone(); onClose(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <View style={{ gap: space.md }}>
      <T>{row.partner_name} at {row.site_name}, {row.start} to {row.end}</T>
      <Input label="Reason (kept in the record)" value={note} onChangeText={setNote} multiline testID="mark-note" />
      <Button title={status === "present" ? "Mark present" : "Mark absent"} loading={busy} onPress={save} testID="mark-save" />
    </View>
  );
}

function ShiftRow({ r, reload }: { r: any; reload: () => void }) {
  const { colors } = useTheme();
  const [mark, setMark] = useState<null | "present" | "absent">(null);
  const [cover, setCover] = useState(false);
  const bad = ["late_not_in", "no_show", "absent", "no_checkout"].includes(r.state);
  const closed = r.state === "leave";
  return (
    <Card style={{ gap: 4 }} testID={`att-${r.id}`}>
      <View style={{ flexDirection: "row", gap: space.md, alignItems: "flex-start" }}>
        {r.check_in?.photo_url ? <Image source={{ uri: fileUrl(r.check_in.photo_url) }} style={{ width: 56, height: 56, borderRadius: 12 }} contentFit="cover" /> : <View style={{ width: 56, height: 56, borderRadius: 12, backgroundColor: colors.surfaceTertiary }} />}
        <View style={{ flex: 1, gap: 2 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}>
            <T weight="bold" style={{ flex: 1 }}>{r.partner_name} <T v="caption" color={colors.muted}>{r.cover ? "cover" : r.role}</T></T>
            <Badge label={LABEL[r.state] || r.state} />
          </View>
          <T v="small" color={colors.muted}>{r.start} to {r.end}{r.check_in?.at ? ` · in ${hm(r.check_in.at)}${r.check_in.method === "qr" ? " (QR)" : ""}` : ""}{r.check_out?.at ? ` · out ${hm(r.check_out.at)}${r.check_out.method === "qr" ? " (QR)" : ""}` : ""}{r.minutes_worked ? ` · ${Math.floor(r.minutes_worked / 60)}h ${r.minutes_worked % 60}m` : ""}</T>
          {r.flags?.length ? <T v="caption" color={colors.warning}>{r.flags.join(" · ")}</T> : null}
          {r.covering ? <T v="caption" color={colors.muted}>Covering {r.covering}</T> : null}
          {r.note ? <T v="caption" color={colors.muted}>Note: {r.note}</T> : null}
        </View>
      </View>
      {!closed ? (
        <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", marginTop: 4 }}>
          {r.partner_mobile ? <Button small variant="light" icon="phone" title="Call" onPress={() => Linking.openURL(`tel:+91${r.partner_mobile}`)} /> : null}
          {r.state !== "done" && r.state !== "in" ? <Button small variant="light" title="Mark present" onPress={() => setMark("present")} testID={`att-present-${r.id}`} /> : null}
          {r.state !== "absent" && r.state !== "done" ? <Button small variant="danger" title="Mark absent" onPress={() => setMark("absent")} testID={`att-absent-${r.id}`} /> : null}
          {bad ? <Button small icon="user-plus" title="Add cover" onPress={() => setCover(true)} testID={`att-cover-${r.id}`} /> : null}
        </View>
      ) : null}
      <Sheet visible={!!mark} onClose={() => setMark(null)} title={mark === "present" ? "Mark present" : "Mark absent"}>{mark ? <MarkSheet row={r} status={mark} onClose={() => setMark(null)} onDone={reload} /> : null}</Sheet>
      <Sheet visible={cover} onClose={() => setCover(false)} title="Add cover"><CoverSheet row={r} onClose={() => setCover(false)} onDone={reload} /></Sheet>
    </Card>
  );
}

function Checklists({ date }: { date: string }) {
  const { colors } = useTheme();
  const q = useLoad<any>(`/admin/b2b/checklists?date=${date}`, [date]);
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  if (!q.data.runs.length) return <Empty icon="clipboard-check" title="No checklists this day" text="Add a checklist to a site under Clients & sites. It then appears here on that site's working days." />;
  return (
    <View style={{ gap: space.md }}>
      <Card tone="sage"><T v="caption" color={colors.muted}>Overall completion</T><T v="h1">{q.data.pct}%</T><T v="caption" color={colors.muted}>{q.data.done} of {q.data.total} tasks done</T></Card>
      {q.data.runs.map((r: any) => (
        <Card key={r.id} style={{ gap: space.xs }} testID={`run-${r.id}`}>
          <View style={{ flexDirection: "row", justifyContent: "space-between" }}><View style={{ flex: 1 }}><T v="h3">{r.client_name}</T><T v="caption" color={colors.muted}>{r.site_name}</T></View><T v="h3" color={r.pct === 100 ? colors.success : colors.warning}>{r.done}/{r.total}</T></View>
          {r.items.map((it: any) => (
            <View key={it.task_id} style={{ flexDirection: "row", gap: space.sm, alignItems: "center", paddingVertical: 4 }}>
              <T style={{ width: 22 }} color={it.done ? colors.success : colors.muted}>{it.done ? "✓" : "○"}</T>
              <View style={{ flex: 1 }}>
                <T color={it.done ? colors.onSurface : colors.muted}>{it.title}</T>
                {it.done ? <T v="caption" color={colors.muted}>{it.done_by_name} · {hm(it.done_at)}{it.note ? ` · ${it.note}` : ""}</T> : it.photo_required ? <T v="caption" color={colors.muted}>Needs photo proof</T> : null}
              </View>
              {it.photo_url ? <Image source={{ uri: fileUrl(it.photo_url) }} style={{ width: 44, height: 44, borderRadius: 8 }} contentFit="cover" /> : null}
            </View>
          ))}
        </Card>
      ))}
    </View>
  );
}

function Month() {
  const { colors } = useTheme();
  const [m, setM] = useState(new Date().toLocaleDateString("en-CA").slice(0, 7));
  const q = useLoad<any>(`/admin/b2b/attendance/month?month=${m}`, [m]);
  const move = (n: number) => { const d = new Date(m + "-15T12:00:00"); d.setMonth(d.getMonth() + n); setM(ymd(d).slice(0, 7)); };
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <Button small variant="light" icon="chevron-left" title="Prev" onPress={() => move(-1)} />
        <T v="h3" style={{ flex: 1, textAlign: "center" }}>{new Date(m + "-15").toLocaleDateString("en-IN", { month: "long", year: "numeric" })}</T>
        <Button small variant="light" icon="chevron-right" title="Next" onPress={() => move(1)} />
      </View>
      {q.error ? <ErrorView message={q.error} onRetry={q.load} /> : !q.data ? <Loading /> : !q.data.clients.length ? <Empty icon="calendar" title="No shifts to count yet" text="Shifts appear once a live client has staff on a site." /> : q.data.clients.map((c: any) => (
        <Card key={c.client_id} style={{ gap: 4 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T v="h3">{c.client_name}</T><T v="h3" color={c.verified_pct >= 95 ? colors.success : colors.warning}>{c.verified_pct}%</T></View>
          <T color={colors.muted}>{c.verified} verified of {c.expected} shifts so far</T>
          <T v="caption" color={colors.muted}>{c.absent} absent · {c.no_show} no-show · {c.late} late · {c.flagged} flagged · {c.cover_shifts} cover shifts</T>
        </Card>
      ))}
      <T v="caption" color={colors.muted}>Verified means a check-in with a selfie, or marked present by the office. This is the count to bill from.</T>
    </View>
  );
}

export function AttendanceSection({ tick }: P) {
  const { colors } = useTheme();
  const [view, setView] = useState<"day" | "list" | "month">("day");
  const [date, setDate] = useState(ymd(new Date()));
  const q = useLoad<any>(`/admin/b2b/attendance?date=${date}`, [date, tick, view]);
  const c = q.data?.counts;
  const groups: Record<string, any[]> = {};
  (q.data?.rows || []).forEach((r: any) => { (groups[`${r.client_name} · ${r.site_name}`] ||= []).push(r); });
  const stat = (label: string, v: number, warn?: boolean) => (
    <Card style={{ flex: 1, minWidth: 90 }}><T v="caption" color={colors.muted}>{label}</T><T v="h1" color={warn && v ? colors.error : colors.onSurface}>{v}</T></Card>
  );
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <Chip label="Day board" selected={view === "day"} onPress={() => setView("day")} testID="att-tab-day" />
        <Chip label="Checklists" selected={view === "list"} onPress={() => setView("list")} testID="att-tab-list" />
        <Chip label="Month summary" selected={view === "month"} onPress={() => setView("month")} testID="att-tab-month" />
      </View>
      {view === "month" ? <Month /> : (
        <>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <Button small variant="light" icon="chevron-left" title="Prev" onPress={() => setDate(shift(date, -1))} testID="att-prev" />
            <View style={{ flex: 1, alignItems: "center" }}>
              <T v="h3">{new Date(date + "T12:00:00").toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "short" })}</T>
              {date !== ymd(new Date()) ? <T v="caption" color={colors.brandPrimary} onPress={() => setDate(ymd(new Date()))}>Back to today</T> : null}
            </View>
            <Button small variant="light" icon="chevron-right" title="Next" onPress={() => setDate(shift(date, 1))} testID="att-next" />
          </View>
          {view === "list" ? <Checklists date={date} /> : q.error ? <ErrorView message={q.error} onRetry={q.load} /> : !q.data ? <Loading /> : (
            <>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                {stat("Expected", c.expected)}{stat("Present", c.present)}{stat("Late", c.late, true)}{stat("Missing", c.missing, true)}{stat("Absent", c.absent, true)}
              </View>
              {!q.data.rows.length ? <Empty icon="calendar" title="No shifts this day" text="Shifts come from each site's working days and its assigned staff. Set them under Clients & sites." /> : Object.entries(groups).map(([k, rows]) => (
                <View key={k} style={{ gap: space.sm }}>
                  <T v="label" color={colors.muted}>{k}</T>
                  {rows.map((r) => <ShiftRow key={r.id} r={r} reload={q.load} />)}
                </View>
              ))}
              <T v="caption" color={colors.muted}>Location never blocks a check-in. It adds a flag when someone checks in far from the site pin.</T>
            </>
          )}
        </>
      )}
    </View>
  );
}
