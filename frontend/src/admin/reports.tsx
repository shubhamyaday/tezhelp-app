import React, { useState } from "react";
import { Platform, View } from "react-native";

import { money } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Empty, ErrorView, Loading, T, toast } from "@/src/ui";
import { MonthNav, monthLabel, ym } from "./monthNav";
import { useLoad } from "./useLoad";

type P = { tick: number; go: (s: string) => void };
const pct = (v: number | null) => (v == null ? "–" : `${v}%`);

function summary(c: any, month: string) {
  return [
    `${c.client_name}: service report for ${monthLabel(month)}`,
    `Service days covered: ${c.service_days - c.missed_days} of ${c.service_days}${c.service_pct != null ? ` (${c.service_pct}%)` : ""}`,
    `Staff shifts verified on site: ${c.verified_shifts} of ${c.shifts}`,
    `Daily checklist tasks completed: ${c.checklist_done} of ${c.checklist_total}${c.checklist_pct != null ? ` (${c.checklist_pct}%)` : ""}`,
    `Repairs reported: ${c.tickets_raised}, fixed: ${c.tickets_fixed}${c.avg_fix_hours != null ? `, average time to fix ${c.avg_fix_hours} hours` : ""}`,
    "Thank you for choosing TezHelp.",
  ].join("\n");
}

function Bar({ value, good = 90 }: { value: number | null; good?: number }) {
  const { colors } = useTheme();
  if (value == null) return null;
  return <View style={{ height: 6, borderRadius: 3, backgroundColor: colors.surfaceTertiary, overflow: "hidden" }}><View style={{ width: `${value}%`, height: 6, backgroundColor: value >= good ? colors.success : colors.warning }} /></View>;
}

function Metric({ label, value, sub }: { label: string; value: string; sub?: string }) {
  const { colors } = useTheme();
  return <View style={{ flex: 1, minWidth: 120, gap: 2 }}><T v="caption" color={colors.muted}>{label}</T><T v="h3">{value}</T>{sub ? <T v="caption" color={colors.muted}>{sub}</T> : null}</View>;
}

/** One month, one card per client: was the site covered, was the work done, were repairs quick, and what was billed. */
export function ReportsSection({ tick }: P) {
  const { colors } = useTheme();
  const [month, setMonth] = useState(ym(new Date()));
  const q = useLoad<any>(`/admin/b2b/reports/monthly?month=${month}`, [month, tick]);
  const copy = async (c: any) => {
    const text = summary(c, month);
    try {
      if (Platform.OS === "web" && navigator.clipboard) { await navigator.clipboard.writeText(text); toast("Summary copied. Paste it into WhatsApp or email."); }
      else toast(text);
    } catch { toast("Could not copy", "error"); }
  };
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  const d = q.data;
  return (
    <View style={{ gap: space.md }}>
      <MonthNav month={month} onChange={setMonth} />
      {!d ? <Loading /> : (
        <>
          <Card tone="sage" style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
            <Metric label="Service days covered" value={pct(d.totals.service_pct)} sub={`${d.totals.missed_days} missed of ${d.totals.service_days}`} />
            <Metric label="Checklists done" value={pct(d.totals.checklist_pct)} sub={`${d.totals.checklist_done} of ${d.totals.checklist_total} tasks`} />
            <Metric label="Repairs fixed" value={`${d.totals.tickets_fixed}/${d.totals.tickets_raised}`} />
            <Metric label="Billed" value={money(d.totals.billed)} />
          </Card>
          {!d.clients.length ? <Empty icon="bar-chart" title="No clients to report on" text="Reports appear once a client is on trial or active with staff on a site." /> : d.clients.map((c: any) => (
            <Card key={c.client_id} style={{ gap: space.sm }} testID={`report-${c.client_id}`}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
                <T v="h3" style={{ flex: 1 }}>{c.client_name}</T>
                {c.invoice ? <Badge label={`${c.invoice.status === "draft" ? "Draft" : c.invoice.status === "paid" ? "Paid" : "Invoiced"} ${money(c.invoice.total)}`} /> : c.monthly_fee ? <Badge label="Not invoiced" /> : null}
              </View>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md }}>
                <Metric label="Service days covered" value={pct(c.service_pct)} sub={c.service_days ? `${c.missed_days} missed of ${c.service_days}` : "No shifts yet"} />
                <Metric label="Staff verified" value={`${c.verified_shifts}/${c.shifts}`} sub={c.late_shifts ? `${c.late_shifts} late` : "None late"} />
                <Metric label="Checklists" value={pct(c.checklist_pct)} sub={c.checklist_total ? `${c.checklist_done} of ${c.checklist_total}` : "No checklist set"} />
                <Metric label="Repairs" value={`${c.tickets_fixed}/${c.tickets_raised}`} sub={c.avg_fix_hours != null ? `avg ${c.avg_fix_hours} h to fix` : c.tickets_open ? `${c.tickets_open} open` : ""} />
              </View>
              <Bar value={c.service_pct} />
              {c.missed_dates.length ? <T v="caption" color={colors.warning}>Missed: {c.missed_dates.map((x: string) => x.slice(8) + "/" + x.slice(5, 7)).join(", ")}</T> : null}
              <View style={{ flexDirection: "row" }}><Button small variant="light" icon="copy" title="Copy summary for the client" onPress={() => copy(c)} /></View>
            </Card>
          ))}
        </>
      )}
    </View>
  );
}
