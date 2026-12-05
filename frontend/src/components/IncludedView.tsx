import React, { useState } from "react";
import { Pressable, View } from "react-native";
import { useRouter } from "expo-router";

import { fmtDate } from "@/src/api";
import { Included } from "@/src/components/MemberHome";
import { RepeatSchedule } from "@/src/components/RepeatSchedule";
import { GOLD } from "@/src/components/TezAiBanner";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Icon, T } from "@/src/ui";

type Item = Included["items"][number] & { visits: { date: string; slot: string; status: string; code?: string | null }[] };
const fmt = (d: string) => fmtDate(d, { day: "numeric", month: "short" });
const fmtLong = (d: string) => fmtDate(d, { weekday: "short", day: "numeric", month: "short" });
const t12 = (t: string) => { const [h, m] = t.split(":").map(Number); return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${h >= 12 ? "PM" : "AM"}`; };

/** One pip per visit the plan includes this month: done (tick), booked (calendar) or still to book (empty). */
function Pips({ it }: { it: Item }) {
  const { colors } = useTheme();
  const total = Math.max(it.planned, it.done + it.booked);
  return (
    <View style={{ flexDirection: "row", gap: 6, flexWrap: "wrap" }} accessibilityLabel={`${it.done} done, ${it.booked} booked, ${it.remaining} to book`}>
      {Array.from({ length: total }, (_, i) => {
        const kind = i < it.done ? "done" : i < it.done + it.booked ? "booked" : "open";
        return (
          <View key={i} style={{ width: 34, height: 34, borderRadius: 17, alignItems: "center", justifyContent: "center",
            backgroundColor: kind === "done" ? colors.success : kind === "booked" ? colors.brandTertiary : "transparent",
            borderWidth: kind === "done" ? 0 : 1.5, borderColor: kind === "booked" ? colors.brandPrimary : colors.border, borderStyle: kind === "open" ? "dashed" : "solid" }}>
            {kind === "done" ? <Icon name="check" size={18} color="#FFFFFF" /> : kind === "booked" ? <Icon name="calendar-check" size={16} color={colors.brandPrimary} /> : null}
          </View>
        );
      })}
    </View>
  );
}

function ServiceCard({ it, inc, onChange }: { it: Item; inc: Included; onChange: () => void }) {
  const { colors } = useTheme();
  const router = useRouter();
  const [showVisits, setShowVisits] = useState(false);
  const status = it.state === "used" ? { label: "Done", bg: colors.success, fg: "#FFFFFF" } : it.booked ? { label: "Booked", bg: colors.brandTertiary, fg: colors.brandPrimary } : { label: "To book", bg: colors.surfaceTertiary, fg: colors.muted };
  const summary = it.state === "used" ? `All ${it.planned} done this month` : `${it.done + it.booked} of ${it.planned} lined up this month`;
  return (
    <Card testID={`included-${it.service_id}`} style={{ gap: space.md, padding: space.lg }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
        <View style={{ width: 48, height: 48, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: colors.brandTertiary }}>
          <Icon name="sparkles" size={24} color={colors.brandPrimary} />
        </View>
        <View style={{ flex: 1 }}>
          <T v="h3">{it.name}</T>
          <T v="small" color={colors.muted}>{it.unit_text} · {it.frequency}</T>
        </View>
        <View style={{ paddingHorizontal: 10, paddingVertical: 4, borderRadius: radius.pill, backgroundColor: status.bg }}>
          <T v="caption" weight="bold" color={status.fg}>{status.label}</T>
        </View>
      </View>

      <View style={{ gap: space.sm }}>
        <Pips it={it} />
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <T v="small" weight="semibold" style={{ flex: 1 }}>{summary}</T>
          <T v="caption" color={colors.muted}>{it.done} done · {it.booked} booked · {it.remaining} to book</T>
        </View>
      </View>

      {it.can_book ? (
        <Button title={it.remaining > 1 ? `Book a visit · ${it.remaining} left` : "Book this month's visit"} icon="calendar-plus"
          onPress={() => router.push({ pathname: "/booking/[serviceId]", params: { serviceId: it.service_id, units: String(it.units) } } as any)} testID={`included-book-${it.service_id}`} />
      ) : it.state === "used" ? (
        <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
          <Icon name="circle-check" size={16} color={colors.success} />
          <T v="small" color={colors.muted} style={{ flex: 1 }}>All done. Your next visit opens after {fmt(inc.cycle_end)}.</T>
        </View>
      ) : null}

      {inc.status === "active" ? <RepeatSchedule serviceId={it.service_id} planned={it.planned} onChange={onChange} /> : null}

      {it.visits.length ? (
        <View>
          <Pressable onPress={() => setShowVisits(!showVisits)} accessibilityRole="button" style={{ flexDirection: "row", alignItems: "center", gap: space.sm, paddingVertical: 4 }}>
            <T v="small" weight="semibold" color={colors.brandPrimary} style={{ flex: 1 }}>{showVisits ? "Hide" : "Show"} this month&apos;s visits ({it.visits.length})</T>
            <Icon name={showVisits ? "chevron-up" : "chevron-down"} size={18} color={colors.brandPrimary} />
          </Pressable>
          {showVisits ? (
            <View style={{ gap: space.sm, paddingTop: space.sm }}>
              {it.visits.map((v, i) => {
                const done = v.status === "completed";
                return (
                  <View key={i} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
                    <View style={{ width: 28, height: 28, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: done ? colors.success : colors.brandTertiary }}>
                      <Icon name={done ? "check" : "clock"} size={15} color={done ? "#FFFFFF" : colors.brandPrimary} />
                    </View>
                    <View style={{ flex: 1 }}>
                      <T weight="semibold">{fmtLong(v.date)}</T>
                      <T v="caption" color={colors.muted}>{t12(v.slot)}{v.code ? ` · ${v.code}` : ""}</T>
                    </View>
                    <T v="caption" weight="bold" color={done ? colors.success : colors.brandPrimary}>{done ? "Completed" : "Upcoming"}</T>
                  </View>
                );
              })}
            </View>
          ) : null}
        </View>
      ) : null}
    </Card>
  );
}

export function IncludedView({ inc, onChange }: { inc: Included; onChange: () => void }) {
  const { colors } = useTheme();
  const router = useRouter();
  const items = inc.items as Item[];
  const planned = items.reduce((a, i) => a + i.planned, 0);
  const done = items.reduce((a, i) => a + i.done, 0);
  const booked = items.reduce((a, i) => a + i.booked, 0);
  const left = Math.max(0, planned - done - booked);
  const pct = planned ? Math.min(100, Math.round(((done + booked) / planned) * 100)) : 0;
  const next = items.flatMap((i) => i.visits.filter((v) => v.status !== "completed").map((v) => ({ ...v, name: i.name }))).sort((a, b) => (a.date + a.slot).localeCompare(b.date + b.slot))[0];
  const stat = (n: number, label: string) => (
    <View key={label} style={{ flex: 1, alignItems: "center", paddingVertical: space.sm, borderRadius: radius.md, backgroundColor: "rgba(255,255,255,0.10)" }}>
      <T v="h2" color="#FFFFFF">{n}</T><T v="caption" color="#FFFFFF" style={{ opacity: 0.75 }}>{label}</T>
    </View>
  );
  return (
    <>
      <View testID="included-cycle" style={{ borderRadius: radius.lg, backgroundColor: "#0F4A36", padding: space.lg, gap: space.md }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
          <Icon name="calendar-days" size={15} color={GOLD} />
          <T v="caption" weight="bold" color={GOLD} style={{ letterSpacing: 1 }}>THIS MONTH · {fmt(inc.cycle_start).toUpperCase()} – {fmt(inc.cycle_end).toUpperCase()}</T>
        </View>
        <T v="h2" color="#FFFFFF">{left > 0 ? `${left} visit${left === 1 ? "" : "s"} still to book` : planned ? "Everything is lined up" : "Your plan"}</T>
        <View style={{ height: 8, borderRadius: 4, backgroundColor: "rgba(255,255,255,0.18)", overflow: "hidden" }}>
          <View style={{ width: `${pct}%`, height: 8, borderRadius: 4, backgroundColor: GOLD }} />
        </View>
        <View style={{ flexDirection: "row", gap: space.sm }}>{[stat(done, "Done"), stat(booked, "Booked"), stat(left, "To book")]}</View>
        <T v="small" color="#FFFFFF" style={{ opacity: 0.8 }}>{inc.days_left_in_cycle} day{inc.days_left_in_cycle === 1 ? "" : "s"} left in this cycle · plan runs until {fmtDate(inc.end_date, { day: "numeric", month: "short", year: "numeric" })}</T>
      </View>

      {next ? (
        <Card testID="included-next" style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <View style={{ width: 44, height: 44, borderRadius: 12, alignItems: "center", justifyContent: "center", backgroundColor: colors.brandTertiary }}><Icon name="calendar-clock" size={22} color={colors.brandPrimary} /></View>
          <View style={{ flex: 1 }}>
            <T v="caption" weight="bold" color={colors.brandPrimary} style={{ letterSpacing: 0.8 }}>NEXT VISIT</T>
            <T weight="semibold">{next.name}</T>
            <T v="small" color={colors.muted}>{fmtLong(next.date)} · {t12(next.slot)}</T>
          </View>
        </Card>
      ) : null}

      <T v="label" color={colors.muted} style={{ marginTop: space.xs }}>YOUR SERVICES</T>
      {items.map((it) => <ServiceCard key={it.service_id} it={it} inc={inc} onChange={onChange} />)}

      <Button variant="outline" title="Customise plan" icon="sliders-horizontal" onPress={() => router.push("/customize-plan" as any)} testID="included-customise" />
    </>
  );
}
