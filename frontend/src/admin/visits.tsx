import React, { useCallback, useEffect, useRef, useState } from "react";
import { ScrollView, View } from "react-native";
import { useRouter } from "expo-router";

import { api, fmtDate, fmtSlot, money } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { useWide } from "@/src/useWide";
import { Split } from "@/src/admin/split";
import { BookingDetail } from "@/app/admin/booking/[id]";
import { Badge, Card, Chip, Empty, ErrorView, Icon, Input, Loading, T } from "@/src/ui";

const VIEWS = [["today", "Today"], ["attention", "Needs attention"], ["upcoming", "Upcoming"], ["done", "Completed"], ["cancelled", "Cancelled"]] as const;
type Who = "member" | "regular";
const STEPS = [["assigned", "Assigned"], ["on_the_way", "On the way"], ["arrived", "At the door"], ["started", "Started"], ["completed", "Done"]] as const;
const POLL_MS = 20000;

function Count({ label, value, warn }: { label: string; value: string | number; warn?: boolean }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexGrow: 1, minWidth: 96, padding: space.md, borderRadius: radius.lg, borderWidth: 1, borderColor: warn ? colors.error : colors.border, backgroundColor: colors.surfaceSecondary, gap: 2 }}>
      <T v="caption" color={warn ? colors.error : colors.muted}>{label}</T>
      <T v="h2" color={warn ? colors.error : colors.onSurface}>{value}</T>
    </View>
  );
}

function Steps({ no }: { no: number }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", gap: 4, alignItems: "center", flexWrap: "wrap" }}>
      {STEPS.map(([k, l], i) => {
        const on = no >= i + 1;
        return (
          <View key={k} style={{ flexDirection: "row", alignItems: "center", gap: 4 }}>
            <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: on ? colors.brandPrimary : colors.border }} />
            <T v="caption" color={on ? colors.onSurface : colors.muted} weight={no === i + 1 ? "bold" : "regular"}>{l}</T>
            {i < STEPS.length - 1 ? <View style={{ width: 12, height: 1, backgroundColor: colors.border }} /> : null}
          </View>
        );
      })}
    </View>
  );
}

function Stars({ n }: { n: number }) {
  const { colors } = useTheme();
  return <View style={{ flexDirection: "row", gap: 1 }}>{[1, 2, 3, 4, 5].map((i) => <Icon key={i} name="star" size={14} color={i <= n ? colors.brandPrimary : colors.border} />)}</View>;
}

function VisitCard({ v, on, onPress, who }: { v: any; on: boolean; onPress: () => void; who: Who }) {
  const { colors } = useTheme();
  const kind = who === "regular" ? `Paid booking · ${money(v.to_collect)}` : v.kind === "free" ? "Free visit (plan)" : v.kind === "free_plus_paid" ? `Free visit + ${money(v.to_collect)} extras` : `Paid at member rates · ${money(v.to_collect)}`;
  const unpaid = v.to_collect > 0 && v.payment_status !== "paid" && v.amount_paid < v.to_collect;
  const m = v.membership;
  return (
    <Card testID={`visit-${v.id}`} onPress={onPress} style={{ gap: space.sm, borderLeftWidth: 5, borderLeftColor: v.flags.length ? colors.error : colors.brandPrimary, backgroundColor: on ? colors.brandTertiary : undefined }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}>
        <T v="h3" style={{ flex: 1 }}>{v.code} · {v.service_name}</T>
        <Badge status={v.status} />
      </View>
      <T v="small">{fmtDate(v.date)} at {fmtSlot(v.slot)}{v.frequency && v.frequency !== "once" ? ` · repeats ${v.frequency === "weekly" ? "weekly" : "every 2 weeks"}` : ""}</T>
      <T v="small" color={colors.muted}>{v.customer_name} · {v.customer_mobile}{m ? ` · ${m.plan}` : ""}{who === "regular" ? (v.past_completed ? ` · ${v.past_completed} completed before` : " · first booking") : ""}</T>
      {m ? <T v="caption" color={colors.muted}>{m.visits_total ? `${m.visits_remaining} of ${m.visits_total} included visits left` : "Member rates"}{m.addon_credits_per_month ? ` · ${m.addon_credits_left} of ${m.addon_credits_per_month} free add-on left this cycle` : ""}</T> : null}

      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm, alignItems: "center" }}>
        <Badge label={kind} />
        {v.free_addons ? <Badge label={`${v.free_addons} free add-on`} /> : null}
        {v.to_collect > 0 ? <Badge label={unpaid ? "Payment due" : "Paid"} status={unpaid ? "paused" : "completed"} /> : null}
      </View>
      {v.paid_lines.map((l: any) => <T key={l.name} v="caption" color={colors.muted}>{l.name} · {money(l.amount)}</T>)}

      {v.partner ? (
        <View style={{ gap: 4 }}>
          <T v="small" weight="semibold">Partner: {v.partner.name}{v.partner.ack === "pending" ? " (not accepted yet)" : v.partner.ack === "declined" ? " (declined)" : ""}</T>
          <Steps no={v.partner.step_no} />
          {v.partner.step_no >= 3 ? <T v="caption" color={colors.muted}>{v.partner.start_code_used ? "Start code verified" : "Start code not entered yet"} · photos: {v.photos?.before || 0} before, {v.photos?.after || 0} after</T> : null}
        </View>
      ) : v.status === "confirmed" ? <T v="small" color={colors.error} weight="semibold">No partner allocated yet</T> : null}

      {(v.extras || []).map((x: any) => (
        <T key={x.id} v="small" color={x.status === "pending_admin" ? colors.error : colors.muted}>Extra: {x.names.join(", ")} · {money(x.total)} · {({ pending_admin: "needs your OK", pending_customer: "waiting for customer", paid: "paid", declined: "declined", rejected: "rejected", cancelled: "cancelled" } as any)[x.status] || x.status}</T>
      ))}
      {v.review ? (
        <View style={{ gap: 2 }}>
          <Stars n={v.review.rating} />
          {v.review.comment ? <T v="small" color={colors.muted}>“{v.review.comment}”</T> : null}
        </View>
      ) : v.status === "completed" ? <T v="caption" color={colors.muted}>No feedback yet</T> : null}

      {v.flags.length ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
          {v.flags.map((f: string) => <Badge key={f} label={f} status="paused" />)}
        </View>
      ) : null}
      {v.last_event?.event ? <T v="caption" color={colors.muted}>Last: {v.last_event.event}</T> : null}
    </Card>
  );
}

/** Live board of visits: members or regular customers. Refreshes itself every 20 seconds; tap a visit to assign, reschedule or change it in the booking screen. */
export function MemberVisitsSection({ tick }: { tick: number }) { return <VisitsBoard tick={tick} who="member" />; }
export function RegularBookingsSection({ tick }: { tick: number }) { return <VisitsBoard tick={tick} who="regular" />; }

function VisitsBoard({ tick, who }: { tick: number; who: Who }) {
  const { colors } = useTheme();
  const router = useRouter();
  const wide = useWide();
  const [view, setView] = useState<(typeof VIEWS)[number][0]>("today");
  const [q, setQ] = useState("");
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  const [sel, setSel] = useState<any>(null);
  const seq = useRef(0);

  const load = useCallback(async () => {
    const n = ++seq.current;
    try {
      const r = await api(`/admin/${who === "member" ? "member" : "regular"}-visits?view=${view}&q=${encodeURIComponent(q)}`);
      if (n === seq.current) { setData(r); setError(""); }
    } catch (e: any) { if (n === seq.current) setError(e.message); }
  }, [view, q, who]);
  useEffect(() => { load(); }, [load, tick]);
  useEffect(() => { const t = setInterval(load, POLL_MS); return () => clearInterval(t); }, [load]);

  const c = data?.counts;
  const list = (
    <View style={{ gap: space.md }}>
      {(data?.visits || []).map((v: any) => <VisitCard key={v.id} v={v} who={who} on={sel?.id === v.id} onPress={() => (wide ? setSel(v) : router.push(`/admin/booking/${v.id}`))} />)}
    </View>
  );
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: error ? colors.error : colors.brandPrimary }} />
        <T v="caption" color={colors.muted}>{error ? "Offline, retrying" : data ? `Live · updated ${new Date(data.as_of).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", second: "2-digit" })}` : "Loading"}</T>
      </View>
      {c ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
          <Count label="Visits today" value={c.today} />
          <Count label="In progress" value={c.in_progress} />
          <Count label="Extras to approve" value={c.extras_waiting_admin} warn={c.extras_waiting_admin > 0} />
          <Count label="No partner yet" value={c.unassigned} warn={c.unassigned > 0} />
          <Count label="Awaiting accept" value={c.awaiting_accept} warn={c.awaiting_accept > 0} />
          {who === "regular" ? <Count label="Payment due" value={c.payment_due} warn={c.payment_due > 0} /> : null}
          <Count label="Needs attention" value={c.attention} warn={c.attention > 0} />
          <Count label="Avg rating" value={c.avg_rating ?? "–"} />
        </View>
      ) : null}
      <Input testID="admin-visits-search" placeholder="Search booking ID, name or mobile" value={q} onChangeText={setQ} />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        {VIEWS.map(([k, l]) => <Chip key={k} label={l} selected={view === k} onPress={() => { setView(k); setSel(null); }} testID={`admin-visits-view-${k}`} />)}
      </ScrollView>
      {error && !data ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !data.visits.length ? <Empty title={who === "member" ? "No member visits here" : "No bookings here"} /> : wide ? (
        <Split list={list} detail={sel ? <BookingDetail key={sel.id} id={sel.id} embedded /> : null} onClose={() => setSel(null)} title={sel ? `${sel.code} · ${sel.service_name}` : ""} />
      ) : list}
    </View>
  );
}
