import React, { useCallback, useEffect, useRef, useState } from "react";
import { Linking, Pressable, ScrollView, View } from "react-native";
import { useRouter } from "expo-router";

import { api, fmtDate, fmtSlot, money } from "@/src/api";
import { BookingDetail } from "@/app/admin/booking/[id]";
import { Split } from "@/src/admin/split";
import { radius, space, useTheme } from "@/src/theme";
import { useWide } from "@/src/useWide";
import { Button, Chip, Empty, ErrorView, Icon, Input, Loading, T, toast } from "@/src/ui";

const POLL_MS = 20000;
const VIEWS = [["attention", "Needs action"], ["allocation", "Needs allocation"], ["today", "Today"], ["upcoming", "Upcoming"], ["recurring", "Recurring"], ["done", "Completed"], ["cancelled", "Cancelled"], ["all", "All"]] as const;
const STEPS = ["Assigned", "On the way", "At the door", "Started", "Done"];

// Colour language used everywhere on this screen. Red = act now, amber = watch, green = covered.
const GOLD = { bg: "#FBF3E0", fg: "#8A6A12" };
const PURPLE = { bg: "#EEE8F8", fg: "#5B3FA0" };
const BLUE = { bg: "#E6EEF5", fg: "#3C6577" };

function Pill({ label, bg, fg, strike }: { label: string; bg: string; fg: string; strike?: boolean }) {
  return (
    <View style={{ paddingHorizontal: 8, paddingVertical: 3, borderRadius: radius.pill, backgroundColor: bg }}>
      <T v="caption" weight="bold" color={fg} style={{ letterSpacing: 0.3, textDecorationLine: strike ? "line-through" : "none" }}>{label}</T>
    </View>
  );
}

function StatusPill({ s }: { s: string }) {
  const { colors } = useTheme();
  const map: Record<string, [string, string, string]> = {
    confirmed: ["Confirmed", BLUE.bg, BLUE.fg], in_progress: ["In progress", colors.brandTertiary, colors.brandPrimary], completed: ["Completed", colors.surfaceTertiary, colors.success],
    pending_payment: ["Payment pending", colors.warningSoft, colors.warning], cancelled: ["Cancelled", colors.surfaceTertiary, colors.muted],
  };
  const [l, bg, fg] = map[s] || [s, colors.surfaceTertiary, colors.muted];
  return <Pill label={l.toUpperCase()} bg={bg} fg={fg} strike={s === "cancelled"} />;
}

function TypeTags({ v }: { v: any }) {
  const { colors } = useTheme();
  const t = v.tags;
  const pay = t.pay === "free" ? ["FREE (PLAN)", colors.brandTertiary, colors.brandPrimary] : t.pay === "free_plus_paid" ? [`FREE + ${money(v.to_collect)}`, colors.brandTertiary, colors.brandPrimary] : [`PAID ${money(v.to_collect)}`, BLUE.bg, BLUE.fg];
  return (
    <View style={{ flexDirection: "row", gap: 6, flexWrap: "wrap" }}>
      {t.member ? <Pill label="MEMBER" bg={GOLD.bg} fg={GOLD.fg} /> : <Pill label="REGULAR" bg={colors.surfaceTertiary} fg={colors.onSurface} />}
      <Pill label={pay[0]} bg={pay[1]} fg={pay[2]} />
      {t.recurring ? <Pill label={`RECURRING${v.frequency && v.frequency !== "once" ? ` · ${v.frequency === "weekly" ? "WEEKLY" : "2-WEEKLY"}` : ""}`} bg={PURPLE.bg} fg={PURPLE.fg} /> : <Pill label="ONE-TIME" bg={colors.surfaceTertiary} fg={colors.muted} />}
    </View>
  );
}

function Progress({ no }: { no: number }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 4, flexWrap: "wrap" }}>
      {STEPS.map((l, i) => (
        <View key={l} style={{ flexDirection: "row", alignItems: "center", gap: 3 }}>
          <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: no >= i + 1 ? colors.brandPrimary : colors.border }} />
          <T v="caption" weight={no === i + 1 ? "bold" : "regular"} color={no >= i + 1 ? colors.onSurface : colors.muted} style={{ fontSize: 11 }}>{l}</T>
        </View>
      ))}
    </View>
  );
}

/** Pick a partner for a booking without leaving the list. Free partners first. */
function QuickAssign({ id, onDone }: { id: string; onDone: () => void }) {
  const { colors } = useTheme();
  const [list, setList] = useState<any[] | null>(null);
  const [busy, setBusy] = useState("");
  useEffect(() => { api(`/admin/bookings/${id}/partners`).then(setList).catch((e) => { toast(e.message, "error"); setList([]); }); }, [id]);
  const pick = async (p: any) => {
    setBusy(p.id);
    try { await api(`/admin/bookings/${id}`, { method: "PATCH", body: { assigned_to: p.id } }); toast(`Assigned to ${p.name}. They have been asked to accept.`); onDone(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  if (!list) return <T v="small" color={colors.muted}>Finding partners…</T>;
  if (!list.length) return <T v="small" color={colors.error}>No active partners found. Add one in Partners.</T>;
  return (
    <View style={{ flexDirection: "row", gap: 6, flexWrap: "wrap" }}>
      {list.map((p) => <Chip key={p.id} label={`${p.name}${p.free ? "" : " (busy)"}`} selected={false} onPress={() => pick(p)} testID={`desk-pick-${id}-${p.id}`} />)}
    </View>
  );
}

function Allocation({ v, reload }: { v: any; reload: () => void }) {
  const { colors } = useTheme();
  const [open, setOpen] = useState(false);
  const p = v.partner;
  if (v.status === "cancelled" || v.status === "pending_payment") return null;
  if (!p) {
    if (v.status === "completed") return <T v="small" color={colors.muted}>No partner recorded</T>;
    return (
      <View style={{ gap: 6, padding: space.sm, borderRadius: radius.md, backgroundColor: colors.errorSoft, borderWidth: 1, borderColor: colors.error }} testID={`desk-unassigned-${v.id}`}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
          <Icon name="triangle-alert" size={15} color={colors.error} />
          <T v="small" weight="bold" color={colors.error} style={{ flex: 1 }}>NO PARTNER ALLOCATED</T>
          <Button small title={open ? "Close" : "Assign now"} variant={open ? "ghost" : "primary"} onPress={() => setOpen(!open)} testID={`desk-assign-${v.id}`} />
        </View>
        {open ? <QuickAssign id={v.id} onDone={() => { setOpen(false); reload(); }} /> : null}
      </View>
    );
  }
  const waiting = p.ack === "pending";
  const declined = p.ack === "declined";
  const tone = declined ? colors.error : waiting ? colors.warning : colors.brandPrimary;
  return (
    <View style={{ gap: 4, padding: space.sm, borderRadius: radius.md, backgroundColor: declined ? colors.errorSoft : waiting ? colors.warningSoft : colors.surface, borderWidth: 1, borderColor: declined ? colors.error : waiting ? colors.warning : colors.border }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
        <Icon name={(declined ? "circle-x" : waiting ? "clock" : "user-check") as any} size={15} color={tone} />
        <T v="small" weight="bold" style={{ flex: 1 }} numberOfLines={1}>{p.name}<T v="small" weight="semibold" color={tone}>{declined ? " · declined" : waiting ? " · hasn't accepted yet" : v.status === "completed" ? " · did this job" : " · accepted"}</T></T>
        {p.mobile && v.status !== "completed" ? <Pressable accessibilityLabel={`Call ${p.name}`} onPress={() => Linking.openURL(`tel:${p.mobile}`)} hitSlop={8}><Icon name="phone" size={16} color={colors.brandPrimary} /></Pressable> : null}
        {(waiting || declined) && v.status === "confirmed" ? <Button small variant="outline" title={open ? "Close" : "Change"} onPress={() => setOpen(!open)} /> : null}
      </View>
      {open ? <QuickAssign id={v.id} onDone={() => { setOpen(false); reload(); }} /> : null}
      {v.status === "in_progress" || (p.step_no || 0) > 1 ? <Progress no={p.step_no || 0} /> : null}
    </View>
  );
}

function BookingRow({ v, on, onPress, reload }: { v: any; on: boolean; onPress: () => void; reload: () => void }) {
  const { colors } = useTheme();
  const closed = v.status === "completed" || v.status === "cancelled";
  const edge = closed ? colors.border : v.risk === "critical" ? colors.error : v.risk === "warn" ? colors.warning : colors.brandPrimary;
  const d = new Date(v.date + "T12:00:00");
  const soon = !closed && v.starts_in_h != null && v.starts_in_h <= 24 ? (v.starts_in_h < 0 ? `${Math.max(1, Math.round(-v.starts_in_h))}h ago` : `in ${Math.max(1, Math.round(v.starts_in_h))}h`) : "";
  const place = [v.home?.flat, v.home?.society, v.home?.locality].filter(Boolean).join(", ");
  return (
    <View testID={`booking-row-${v.id}`} style={{ borderRadius: radius.lg, borderWidth: 1, borderColor: on ? colors.brandPrimary : colors.border, borderLeftWidth: 6, borderLeftColor: edge, backgroundColor: on ? colors.brandTertiary : colors.surfaceSecondary, padding: space.md, gap: space.sm, opacity: v.status === "cancelled" ? 0.7 : 1 }}>
      <Pressable onPress={onPress} accessibilityRole="button" style={{ gap: space.sm }}>
        <View style={{ flexDirection: "row", gap: space.md, alignItems: "center" }}>
          <View style={{ width: 54, borderRadius: radius.md, backgroundColor: closed ? colors.surfaceTertiary : colors.brandTertiary, alignItems: "center", paddingVertical: 6 }}>
            <T v="caption" weight="bold" color={colors.brandPrimary} style={{ textTransform: "uppercase" }}>{d.toLocaleDateString("en-IN", { weekday: "short" })}</T>
            <T v="h3" color={colors.brandPrimary} style={{ lineHeight: 22 }}>{d.getDate()}</T>
            <T v="caption" color={colors.brandPrimary} style={{ fontSize: 10 }}>{d.toLocaleDateString("en-IN", { month: "short" }).toUpperCase()}</T>
          </View>
          <View style={{ flex: 1, gap: 2 }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              <T weight="bold" numberOfLines={1} style={{ flexShrink: 1 }}>{v.service_name}</T>
              <T v="caption" color={colors.muted}>{v.code}</T>
            </View>
            <T v="small" color={colors.muted}>{fmtSlot(v.slot)}{v.units ? ` · ${v.units} unit${v.units > 1 ? "s" : ""}` : ""}{soon ? ` · ${soon}` : ""}</T>
            <T v="small" numberOfLines={1}>{v.customer_name}{v.customer_mobile ? ` · ${v.customer_mobile}` : ""}</T>
          </View>
          <StatusPill s={v.status} />
        </View>
        <TypeTags v={v} />
        {place ? <T v="caption" color={colors.muted} numberOfLines={1}>{place}</T> : null}
      </Pressable>
      <Allocation v={v} reload={reload} />
      {v.reasons.length ? (
        <View style={{ flexDirection: "row", gap: 6, flexWrap: "wrap" }}>
          {v.reasons.map((r: any, i: number) => <Pill key={i} label={r.text} bg={r.level === "critical" ? colors.errorSoft : colors.warningSoft} fg={r.level === "critical" ? colors.error : colors.warning} />)}
        </View>
      ) : null}
      {v.admin_note ? <T v="caption" color={colors.muted}>Note: {v.admin_note}</T> : null}
      {v.review ? <T v="caption" color={v.review.rating <= 2 ? colors.error : colors.muted}>{"★".repeat(v.review.rating)} {v.review.comment ? `“${v.review.comment}”` : ""}</T> : null}
    </View>
  );
}

function SeriesBox({ items, reload }: { items: any[]; reload: () => void }) {
  const { colors } = useTheme();
  const router = useRouter();
  const nudge = async (id: string) => { try { await api(`/admin/booking-desk/tasks/${id}/nudge`, { method: "POST" }); toast("Reminder sent to the customer"); } catch (e: any) { toast(e.message, "error"); } reload(); };
  if (!items.length) return null;
  return (
    <View testID="desk-series" style={{ borderRadius: radius.lg, borderWidth: 1, borderColor: colors.warning, backgroundColor: colors.warningSoft, padding: space.md, gap: space.sm }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
        <Icon name="repeat" size={16} color={colors.warning} />
        <T weight="bold" style={{ flex: 1 }}>Recurring visits that are not booked yet ({items.length})</T>
      </View>
      <T v="caption" color={colors.muted}>These repeat plans have no confirmed visit. If nobody acts they get missed.</T>
      {items.map((x) => (
        <View key={x.id} style={{ gap: 3, paddingVertical: 8, borderTopWidth: 1, borderTopColor: colors.border }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
            <T weight="semibold" style={{ flex: 1 }} numberOfLines={1}>{x.title}</T>
            <Pill label={x.risk === "critical" ? "ACT NOW" : "WATCH"} bg={x.risk === "critical" ? colors.errorSoft : colors.surface} fg={x.risk === "critical" ? colors.error : colors.warning} />
          </View>
          <T v="small">{x.customer_name || "Customer"}{x.customer_mobile ? ` · ${x.customer_mobile}` : ""}{x.date ? ` · due ${fmtDate(x.date)}${x.slot ? ` at ${fmtSlot(x.slot)}` : ""}` : ""}</T>
          <T v="small" color={x.risk === "critical" ? colors.error : colors.muted}>{x.reason}</T>
          <View style={{ flexDirection: "row", gap: space.sm }}>
            {x.status === "proposed" ? <Button small title="Remind customer" onPress={() => nudge(x.id)} testID={`desk-nudge-${x.id}`} /> : null}
            <Button small variant="outline" title="Open customer" onPress={() => router.push(`/admin/customer/${x.user_id}` as any)} />
            {x.customer_mobile ? <Button small variant="ghost" icon="phone" title="Call" onPress={() => Linking.openURL(`tel:${x.customer_mobile}`)} /> : null}
          </View>
        </View>
      ))}
    </View>
  );
}

function Tile({ label, value, sub, tone, onPress, testID }: { label: string; value: string | number; sub?: string; tone?: "bad" | "warn" | "good"; onPress?: () => void; testID?: string }) {
  const { colors } = useTheme();
  const c = tone === "bad" ? colors.error : tone === "warn" ? colors.warning : tone === "good" ? colors.success : colors.onSurface;
  return (
    <Pressable testID={testID} onPress={onPress} disabled={!onPress} style={{ flexGrow: 1, flexBasis: 120, padding: space.md, borderRadius: radius.lg, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: tone === "bad" ? colors.error : colors.border, gap: 1 }}>
      <T v="caption" weight="bold" color={colors.muted} style={{ letterSpacing: 0.5 }}>{label.toUpperCase()}</T>
      <T v="h1" color={c}>{value}</T>
      {sub ? <T v="caption" color={colors.muted}>{sub}</T> : null}
    </Pressable>
  );
}

function Health({ h, mix, go }: { h: any; mix: any; go: (v: string) => void }) {
  const { colors } = useTheme();
  const tone = h.level === "red" ? { bg: colors.errorSoft, fg: colors.error, icon: "triangle-alert" } : h.level === "amber" ? { bg: colors.warningSoft, fg: colors.warning, icon: "clock" } : { bg: colors.brandTertiary, fg: colors.brandPrimary, icon: "circle-check" };
  const pct = h.allocation_pct;
  return (
    <View style={{ gap: space.sm }} testID="desk-health">
      <View style={{ borderRadius: radius.lg, backgroundColor: tone.bg, padding: space.lg, gap: space.sm }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
          <Icon name={tone.icon as any} size={22} color={tone.fg} />
          <View style={{ flex: 1 }}>
            <T v="caption" weight="bold" color={tone.fg} style={{ letterSpacing: 0.6 }}>BOOKING HEALTH</T>
            <T v="h2" color={tone.fg}>{h.headline}</T>
          </View>
          {h.critical || h.unallocated ? <Button small title="Fix now" onPress={() => go(h.unallocated ? "allocation" : "attention")} testID="desk-fix-now" /> : null}
        </View>
        <View style={{ gap: 4 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
            <T v="small" weight="semibold">Allocated and accepted, next 72 hours</T>
            <T v="small" weight="bold" color={tone.fg}>{h.due_72h ? `${h.covered_72h} of ${h.due_72h} · ${pct}%` : "Nothing due"}</T>
          </View>
          <View style={{ height: 10, borderRadius: 5, backgroundColor: "rgba(0,0,0,0.08)", overflow: "hidden" }}>
            <View style={{ width: `${pct}%`, height: 10, backgroundColor: pct >= 100 ? colors.success : pct >= 80 ? colors.warning : colors.error }} />
          </View>
        </View>
      </View>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Tile label="Today" value={h.today.total} sub={`${h.today.done} done · ${h.today.in_progress} on now · ${h.today.to_go} to go`} onPress={() => go("today")} />
        <Tile label="No partner" value={h.unallocated} sub="any date" tone={h.unallocated ? "bad" : "good"} onPress={() => go("allocation")} testID="desk-tile-unallocated" />
        <Tile label="Not accepted" value={h.awaiting_accept} sub="partner hasn't said yes" tone={h.awaiting_accept ? "warn" : "good"} onPress={() => go("allocation")} />
        <Tile label="Recurring gaps" value={h.series_attention} sub="repeat visits not booked" tone={h.series_attention ? "warn" : "good"} onPress={() => go("recurring")} />
        <Tile label="Payment due" value={h.payment_due} sub={`${h.refunds} refund(s) · ${h.extras_waiting} extras to OK`} tone={h.payment_due || h.refunds || h.extras_waiting ? "warn" : "good"} onPress={() => go("attention")} />
        <Tile label="Rating, 30 days" value={h.avg_rating_30d ?? "–"} sub={`${h.completed_30d} done · ${h.cancelled_30d} cancelled${h.low_ratings_30d ? ` · ${h.low_ratings_30d} low` : ""}`} tone={h.low_ratings_30d ? "warn" : undefined} />
      </View>
      <T v="caption" color={colors.muted}>Open bookings: {mix.member} member · {mix.regular} regular · {mix.free} free · {mix.paid} paid · {mix.recurring} recurring · {mix.one_time} one-time</T>
    </View>
  );
}

function WeekStrip({ strip, day, setDay }: { strip: any[]; day: string; setDay: (d: string) => void }) {
  const { colors } = useTheme();
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }} style={{ flexGrow: 0 }}>
      {strip.map((s, i) => {
        const d = new Date(s.date + "T12:00:00");
        const on = day === s.date;
        const bad = s.unallocated || s.critical;
        return (
          <Pressable key={s.date} testID={`desk-day-${s.date}`} onPress={() => setDay(on ? "" : s.date)} style={{ width: 78, padding: space.sm, borderRadius: radius.md, borderWidth: 1.5, borderColor: on ? colors.brandPrimary : bad ? colors.error : colors.border, backgroundColor: on ? colors.brandTertiary : colors.surfaceSecondary, alignItems: "center", gap: 1 }}>
            <T v="caption" weight="bold" color={colors.muted}>{i === 0 ? "TODAY" : d.toLocaleDateString("en-IN", { weekday: "short" }).toUpperCase()}</T>
            <T v="h3">{d.getDate()}</T>
            <T v="small" weight="bold">{s.total} job{s.total === 1 ? "" : "s"}</T>
            {s.unallocated ? <T v="caption" weight="bold" color={colors.error}>{s.unallocated} no partner</T> : s.awaiting ? <T v="caption" weight="bold" color={colors.warning}>{s.awaiting} to accept</T> : <T v="caption" color={s.total ? colors.success : colors.muted}>{s.total ? "covered" : "–"}</T>}
          </Pressable>
        );
      })}
    </ScrollView>
  );
}

function Legend() {
  const { colors } = useTheme();
  const dot = (c: string, l: string) => <View key={l} style={{ flexDirection: "row", alignItems: "center", gap: 4 }}><View style={{ width: 10, height: 10, borderRadius: 2, backgroundColor: c }} /><T v="caption" color={colors.muted}>{l}</T></View>;
  return (
    <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
      {dot(colors.error, "Act now")}{dot(colors.warning, "Watch")}{dot(colors.brandPrimary, "Covered")}{dot(colors.border, "Closed")}
      <T v="caption" color={colors.muted}>·</T>
      <Pill label="MEMBER" bg={GOLD.bg} fg={GOLD.fg} /><Pill label="FREE (PLAN)" bg={colors.brandTertiary} fg={colors.brandPrimary} /><Pill label="PAID" bg={BLUE.bg} fg={BLUE.fg} /><Pill label="RECURRING" bg={PURPLE.bg} fg={PURPLE.fg} />
    </View>
  );
}

export function BookingsSection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const router = useRouter();
  const wide = useWide();
  const [view, setView] = useState<string>("attention");
  const [kind, setKind] = useState("");
  const [pay, setPay] = useState("");
  const [freq, setFreq] = useState("");
  const [partner, setPartner] = useState("");
  const [day, setDay] = useState("");
  const [q, setQ] = useState("");
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [sel, setSel] = useState<any>(null);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const n = ++seq.current;
    const qs = new URLSearchParams({ view, kind, pay, freq, partner, day, q }).toString();
    try { const r = await api(`/admin/booking-desk?${qs}`); if (n === seq.current) { setData(r); setError(""); } }
    catch (e: any) { if (n === seq.current) setError(e.message); }
  }, [view, kind, pay, freq, partner, day, q]);
  useEffect(() => { load(); }, [load, tick]);
  useEffect(() => { const t = setInterval(load, POLL_MS); return () => clearInterval(t); }, [load]);

  const goView = (v: string) => { setView(v); setSel(null); setDay(""); };
  const filtersOn = !!(kind || pay || freq || partner || day);
  const reset = () => { setKind(""); setPay(""); setFreq(""); setPartner(""); setDay(""); };
  const list: any[] = data?.bookings || [];
  const body = (
    <View style={{ gap: space.md }}>
      {data?.series?.length ? <SeriesBox items={data.series} reload={load} /> : null}
      {list.map((v) => <BookingRow key={v.id} v={v} on={sel?.id === v.id} reload={load} onPress={() => (wide ? setSel(v) : router.push(`/admin/booking/${v.id}` as any))} />)}
    </View>
  );
  const group = (label: string, items: [string, string][], val: string, set: (v: string) => void) => (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
      <T v="caption" weight="bold" color={colors.muted} style={{ width: 54 }}>{label}</T>
      {items.map(([k, l]) => <Chip key={k || "all"} label={l} selected={val === k} onPress={() => set(k)} testID={`desk-filter-${label.toLowerCase()}-${k || "all"}`} />)}
    </View>
  );

  return (
    <View style={{ gap: space.md }} testID="admin-bookings">
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: error ? colors.error : colors.brandPrimary }} />
        <T v="caption" color={colors.muted}>{error ? "Offline, retrying" : data ? `Live · updated ${new Date(data.as_of).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", second: "2-digit" })}` : "Loading"}</T>
      </View>
      {data ? <Health h={data.health} mix={data.mix} go={goView} /> : null}
      {data ? <WeekStrip strip={data.strip} day={day} setDay={(d) => { setDay(d); if (d && ["attention", "allocation"].includes(view)) setView("all"); setSel(null); }} /> : null}
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }} style={{ flexGrow: 0 }}>
        {VIEWS.map(([k, l]) => <Chip key={k} label={data?.counts?.[k] != null ? `${l} (${data.counts[k]})` : l} selected={view === k} onPress={() => goView(k)} testID={`admin-bookings-view-${k}`} />)}
      </ScrollView>
      <Input testID="admin-bookings-search" placeholder="Search booking ID, name or mobile" value={q} onChangeText={setQ} />
      <View style={{ gap: 6 }}>
        {group("Who", [["", "All"], ["member", "Members"], ["regular", "Regular"]], kind, setKind)}
        {group("Price", [["", "All"], ["free", "Free"], ["paid", "Paid"]], pay, setPay)}
        {group("Repeat", [["", "All"], ["once", "One-time"], ["recurring", "Recurring"]], freq, setFreq)}
        {data?.partners?.length ? (
          <View style={{ flexDirection: "row", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
            <T v="caption" weight="bold" color={colors.muted} style={{ width: 54 }}>Partner</T>
            {data.partners.map((p: any) => <Chip key={p.id} label={`${p.name} (${p.today} today)`} selected={partner === p.id} onPress={() => setPartner(partner === p.id ? "" : p.id)} />)}
          </View>
        ) : null}
        {filtersOn ? <Button small variant="ghost" title="Clear filters" onPress={reset} style={{ alignSelf: "flex-start" }} /> : null}
      </View>
      <Legend />
      {error && !data ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !list.length && !data.series?.length ? (
        <Empty icon={view === "attention" || view === "allocation" ? "circle-check" : "inbox"} title={view === "attention" ? "Nothing needs action" : view === "allocation" ? "Every booking has a partner" : "No bookings here"} text={view === "attention" || view === "allocation" ? "Every open booking is allocated and on track." : "Try another view or clear the filters."} />
      ) : wide ? (
        <Split list={body} detail={sel ? <BookingDetail key={sel.id} id={sel.id} embedded /> : null} onClose={() => setSel(null)} title={sel ? `${sel.code} · ${sel.service_name}` : ""} />
      ) : body}
    </View>
  );
}
