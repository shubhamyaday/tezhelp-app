import React, { useState } from "react";
import { View } from "react-native";

import { fmtDate } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Card, Chip, ErrorView, Loading, T } from "@/src/ui";
import { useLoad } from "./sections";

const rs = (n: any) => (n == null ? "–" : `${n < 0 ? "-" : ""}₹${Math.abs(Math.round(Number(n))).toLocaleString("en-IN")}`);
const monthKey = (back: number) => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - back); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; };
const monthName = (k: string) => new Date(`${k}-01T00:00:00`).toLocaleDateString("en-IN", { month: "short", year: "numeric" });

function Tile({ label, value, sub, good }: { label: string; value: string; sub?: string; good?: boolean | null }) {
  const { colors } = useTheme();
  return (
    <Card style={{ flex: 1, minWidth: 140, gap: 2 }}>
      <T v="caption" color={colors.muted}>{label}</T>
      <T v="h3" color={good == null ? undefined : good ? colors.success : colors.error}>{value}</T>
      {sub ? <T v="caption" color={colors.muted}>{sub}</T> : null}
    </Card>
  );
}

/** One partner's days against what they cost: per-day salary (or job pay for part-time) set against jobs done and revenue earned that day. */
export default function PartnerPerformance({ pid }: { pid: string }) {
  const { colors } = useTheme();
  const [back, setBack] = useState(0);
  const month = monthKey(back);
  const d = useLoad<any>(`/admin/partners/${pid}/performance?month=${month}`, [pid, month]);
  const x = d.data;
  const t = x?.totals;
  const days: any[] = x ? [...x.days].reverse().filter((r) => r.working || r.jobs) : [];
  return (
    <View style={{ gap: space.sm }} testID="partner-performance">
      <T v="h3">Performance vs cost</T>
      <View style={{ flexDirection: "row", gap: space.xs }}>
        {[0, 1, 2].map((i) => <Chip key={i} label={monthName(monthKey(i))} selected={back === i} onPress={() => setBack(i)} />)}
      </View>
      {d.error ? <ErrorView message={d.error} onRetry={d.load} /> : !x ? <Loading /> : (
        <>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
            <Tile label={x.salary ? "Salary cost so far" : "Pay on their jobs"} value={rs(t.cost)} sub={x.salary ? `${rs(x.salary.per_day)} a day × ${t.working_days} working days` : `${t.jobs} jobs`} />
            <Tile label="Revenue from their jobs" value={rs(t.revenue)} sub={`${t.jobs} jobs · ${t.hours} h · ex-GST`} />
            <Tile label="Revenue minus cost" value={rs(t.net)} good={t.cost ? t.net >= 0 : null} sub={t.covers_cost_pct == null ? undefined : `Covers ${t.covers_cost_pct}% of cost`} />
          </View>
          {x.salary ? (
            <Card style={{ gap: 2 }} testID="partner-perf-perday">
              <T v="small">A working day: costs {rs(x.salary.per_day)}, brings {rs(t.revenue_per_working_day)} and {t.jobs_per_working_day} jobs on average.</T>
              <T v="small" color={colors.muted}>
                {t.break_even_jobs_per_day != null ? `Break-even is about ${t.break_even_jobs_per_day} jobs a day at the average job value of ${rs(t.revenue_per_job)}. ` : "No completed jobs yet to work out a break-even. "}
                {t.cost_per_job != null ? `Each job has cost ${rs(t.cost_per_job)} in salary.` : ""}
              </T>
              <T v="small" color={colors.muted}>{t.days_covering_cost} working days covered their cost, {t.days_below_cost} did not.</T>
            </Card>
          ) : null}
          {days.length ? days.map((r) => (
            <Card key={r.date} style={{ flexDirection: "row", alignItems: "center", gap: space.sm }} testID={`partner-perf-${r.date}`}>
              <View style={{ flex: 1 }}>
                <T v="h3">{fmtDate(r.date)} · {r.weekday}</T>
                <T v="small" color={colors.muted}>{r.leave ? "On leave" : r.working ? `${r.jobs} jobs · ${r.hours} h` : `Day off · ${r.jobs} jobs`}</T>
              </View>
              <View style={{ alignItems: "flex-end" }}>
                <T v="small" color={colors.muted}>Cost {rs(r.cost)} · Revenue {rs(r.revenue)}</T>
                <T v="h3" color={r.net >= 0 ? colors.success : colors.error}>{rs(r.net)}</T>
              </View>
            </Card>
          )) : <T v="small" color={colors.muted}>No working days or jobs in this month yet.</T>}
          <T v="caption" color={colors.muted}>{x.note}</T>
        </>
      )}
    </View>
  );
}
