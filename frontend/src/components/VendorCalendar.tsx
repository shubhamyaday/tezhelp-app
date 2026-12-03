import React, { useCallback, useState } from "react";
import { View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";

import { api } from "@/src/api";
import { mark, useT } from "@/src/i18n";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Chip, ErrorView, Input, Loading, T, toast } from "@/src/ui";

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const DAY_NAME: Record<string, string> = { mon: mark("Monday"), tue: mark("Tuesday"), wed: mark("Wednesday"), thu: mark("Thursday"), fri: mark("Friday"), sat: mark("Saturday"), sun: mark("Sunday") };
const pad = (n: number) => String(n).padStart(2, "0");
const next14 = () => Array.from({ length: 14 }, (_, i) => { const d = new Date(Date.now() + i * 86400000); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; });
const dayLabel = (iso: string) => new Date(iso + "T12:00:00").toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
const DEFAULT_HOURS: Record<string, [string, string] | null> = Object.fromEntries(DAYS.map((d) => [d, d === "sun" ? null : ["09:00", "18:00"]]));

/** The vendor's calendar: TezHelp jobs appear on their own, the vendor sets working hours and blocks any time taken outside TezHelp. Customers and Tez pick only from what is left. */
export default function VendorCalendar() {
  const { colors } = useTheme();
  const { t } = useT();
  const router = useRouter();
  const [cal, setCal] = useState<any>(null);
  const [error, setError] = useState("");
  const [hours, setHours] = useState<Record<string, [string, string] | null>>(DEFAULT_HOURS);
  const [editing, setEditing] = useState(false);
  const [slotMins, setSlotMins] = useState(120);
  const [busy, setBusy] = useState("");
  const [bDate, setBDate] = useState("");
  const [bStart, setBStart] = useState("09:00");
  const [bEnd, setBEnd] = useState("18:00");
  const [bNote, setBNote] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const c = await api("/vendor/calendar");
      setCal(c);
      if (c.working_hours) { setHours(c.working_hours); setSlotMins(c.slot_mins || 120); }
      else setEditing(true);
    } catch (e: any) { setError(e.message); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const run = async (k: string, fn: () => Promise<any>, ok: string) => {
    setBusy(k);
    try { const r = await fn(); toast(ok, "success"); await load(); return r; } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const setDay = (d: string, i: 0 | 1, v: string) => setHours((h) => ({ ...h, [d]: [i === 0 ? v : h[d]?.[0] || "09:00", i === 1 ? v : h[d]?.[1] || "18:00"] as [string, string] }));
  const saveHours = () => run("hours", async () => { await api("/vendor/availability", { method: "PUT", body: { working_hours: hours, slot_mins: slotMins } }); setEditing(false); }, t("Working hours saved"));
  const addBlock = () => run("block", async () => {
    const r = await api("/vendor/calendar/blocks", { method: "POST", body: { date: bDate, start: bStart, end: bEnd, note: bNote.trim() } });
    setBDate(""); setBNote("");
    if (r.clashes_with_tezhelp_jobs?.length) toast(t("This overlaps a TezHelp job. Message TezHelp if you can't make it."), "error");
  }, t("Time blocked"));

  if (error) return <ErrorView message={error} onRetry={load} />;
  if (!cal) return <Loading />;

  // one list per day: TezHelp jobs and the vendor's own blocks, in time order
  const byDay: Record<string, { key: string; time: string; title: string; sub: string; kind: "job" | "block"; id: string; lead?: string; tentative?: boolean }[]> = {};
  (cal.jobs || []).forEach((j: any) => { (byDay[j.date] ||= []).push({ key: `j${j.lead_id}${j.tentative}`, time: j.time, title: j.title, sub: j.tentative ? t("Time proposed, waiting for a reply") : t("TezHelp job"), kind: "job", id: j.lead_id, lead: j.lead_id, tentative: j.tentative }); });
  (cal.blocks || []).forEach((b: any) => { (byDay[b.date] ||= []).push({ key: `b${b.id}`, time: b.start, title: b.note || t("Blocked"), sub: `${b.start}–${b.end}`, kind: "block", id: b.id }); });
  const days = Object.keys(byDay).sort();

  return (
    <View style={{ gap: space.lg }} testID="vendor-calendar">
      <Card style={{ gap: space.sm }}>
        <T v="h3">{t("Upcoming")}</T>
        <T v="caption" color={colors.muted}>{t("TezHelp jobs are added here automatically. Customers can only pick times you are free.")}</T>
        {days.length === 0 ? <T v="small" color={colors.muted}>{t("Nothing scheduled yet.")}</T> : days.map((d) => (
          <View key={d} style={{ gap: 6, marginTop: space.xs }}>
            <T v="caption" weight="bold" color={colors.muted}>{dayLabel(d)}</T>
            {byDay[d].sort((a, b) => a.time.localeCompare(b.time)).map((e) => (
              <View key={e.key} style={{ flexDirection: "row", alignItems: "center", gap: space.sm, padding: space.sm, borderRadius: radius.md, backgroundColor: e.kind === "job" ? colors.brandTertiary : colors.surfaceTertiary, opacity: e.tentative ? 0.75 : 1 }}>
                <T weight="bold" style={{ width: 50 }}>{e.time}</T>
                <View style={{ flex: 1 }}><T weight="semibold">{e.title}</T><T v="caption" color={colors.muted}>{e.sub}</T></View>
                {e.kind === "job" ? <Button small variant="ghost" title={t("Open")} onPress={() => router.push(`/partner/lead/${e.lead}`)} />
                  : <Button small variant="ghost" title={t("Remove")} loading={busy === e.id} onPress={() => run(e.id, () => api(`/vendor/calendar/blocks/${e.id}`, { method: "DELETE" }), t("Removed"))} />}
              </View>
            ))}
          </View>
        ))}
      </Card>

      <Card style={{ gap: space.sm }} testID="vendor-block-card">
        <T v="h3">{t("Block time")}</T>
        <T v="caption" color={colors.muted}>{t("Took a job outside TezHelp or need time off? Block it so no one can book you then.")}</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
          {next14().map((d) => <Chip key={d} label={dayLabel(d)} selected={bDate === d} onPress={() => setBDate(d)} />)}
        </View>
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <View style={{ flex: 1 }}><Input label={t("From")} value={bStart} onChangeText={setBStart} placeholder="09:00" /></View>
          <View style={{ flex: 1 }}><Input label={t("To")} value={bEnd} onChangeText={setBEnd} placeholder="18:00" /></View>
        </View>
        <Input label={t("Note (only you see it)")} value={bNote} onChangeText={setBNote} placeholder={t("e.g. Job for another customer")} />
        <Button small title={t("Block this time")} disabled={!bDate || !/^\d{2}:\d{2}$/.test(bStart) || !/^\d{2}:\d{2}$/.test(bEnd)} loading={busy === "block"} onPress={addBlock} testID="vendor-block-save" style={{ alignSelf: "flex-start" }} />
      </Card>

      <Card style={{ gap: space.sm }} testID="vendor-hours-card">
        <View style={{ flexDirection: "row", alignItems: "center" }}>
          <T v="h3" style={{ flex: 1 }}>{t("Working hours")}</T>
          {!editing ? <Button small variant="ghost" title={t("Edit")} onPress={() => setEditing(true)} /> : null}
        </View>
        {!cal.working_hours ? <T v="small" color={colors.warning}>{t("Set your working hours so customers can book visits that suit you.")}</T> : null}
        {DAYS.map((d) => {
          const h = hours[d];
          return (
            <View key={d} style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
              <T style={{ width: 92 }} weight="semibold">{t(DAY_NAME[d])}</T>
              {editing ? (
                h ? (<>
                  <View style={{ flex: 1 }}><Input value={h[0]} onChangeText={(v) => setDay(d, 0, v)} placeholder="09:00" /></View>
                  <View style={{ flex: 1 }}><Input value={h[1]} onChangeText={(v) => setDay(d, 1, v)} placeholder="18:00" /></View>
                  <Button small variant="ghost" title={t("Off")} onPress={() => setHours((x) => ({ ...x, [d]: null }))} />
                </>) : (<>
                  <T color={colors.muted} style={{ flex: 1 }}>{t("Closed")}</T>
                  <Button small variant="ghost" title={t("Open")} onPress={() => setHours((x) => ({ ...x, [d]: ["09:00", "18:00"] }))} />
                </>)
              ) : <T color={h ? undefined : colors.muted}>{h ? `${h[0]}–${h[1]}` : t("Closed")}</T>}
            </View>
          );
        })}
        {editing ? (
          <>
            <T v="label" color={colors.muted}>{t("VISIT LENGTH")}</T>
            <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
              {[60, 120, 180, 240].map((m) => <Chip key={m} label={t("{n} hours", { n: m / 60 })} selected={slotMins === m} onPress={() => setSlotMins(m)} />)}
            </View>
            <Button small title={t("Save working hours")} loading={busy === "hours"} onPress={saveHours} testID="vendor-hours-save" style={{ alignSelf: "flex-start" }} />
          </>
        ) : null}
      </Card>
    </View>
  );
}
