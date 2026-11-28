import React, { useState } from "react";
import { View } from "react-native";

import { api, money } from "@/src/api";
import { Stars } from "@/src/components/ReviewCard";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Loading, Row, T, toast } from "@/src/ui";
import { useLoad } from "./sections";

type P = { tick: number };

const monthLabel = (k: string) => new Date(`${k}-01T00:00:00`).toLocaleDateString("en-IN", { month: "short", year: "numeric" });

export function RevenueSection({ tick }: P) {
  const { colors } = useTheme();
  const { data, error, load } = useLoad<any>("/admin/revenue?months=6", [tick]);
  if (error) return <ErrorView message={error} onRetry={load} />;
  if (!data) return <Loading />;
  const max = Math.max(1, ...data.months.map((m: any) => m.membership_income + m.booking_income));
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", gap: space.md }}>
        <Card tone="sage" style={{ flex: 1, gap: 2 }} testID="revenue-active-members"><T v="caption" color={colors.muted}>Active members</T><T v="h1">{data.active_members}</T><T v="caption" color={colors.muted}>{data.autopay_members} on autopay</T></Card>
        <Card tone="sage" style={{ flex: 1, gap: 2 }} testID="revenue-total"><T v="caption" color={colors.muted}>6-month income</T><T v="h2">{money(data.total.membership_income + data.total.booking_income)}</T></Card>
      </View>
      <Card style={{ gap: space.sm }} testID="revenue-totals">
        <T v="h3">Last 6 months</T>
        <Row label="Membership income" value={money(data.total.membership_income)} />
        <Row label="Booking income" value={money(data.total.booking_income)} />
        <Row label="Platform fees (excl. GST)" value={money(data.total.platform_fees)} />
        <Row label="Bookings" value={String(data.total.bookings)} />
      </Card>
      {data.months.map((m: any) => (
        <Card key={m.month} testID={`revenue-month-${m.month}`} style={{ gap: space.sm }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
            <T v="h3">{monthLabel(m.month)}</T>
            <T v="h3" color={colors.brandPrimary}>{money(m.membership_income + m.booking_income)}</T>
          </View>
          <View style={{ height: 8, borderRadius: 4, backgroundColor: colors.surfaceTertiary, flexDirection: "row", overflow: "hidden" }}>
            <View style={{ width: `${(m.membership_income / max) * 100}%`, backgroundColor: colors.brandPrimary }} />
            <View style={{ width: `${(m.booking_income / max) * 100}%`, backgroundColor: colors.warning }} />
          </View>
          <Row label={`Memberships (${m.membership_payments} payments)`} value={money(m.membership_income)} />
          <Row label={`Bookings (${m.bookings})`} value={money(m.booking_income)} />
          <Row label="Platform fees" value={money(m.platform_fees)} />
        </Card>
      ))}
    </View>
  );
}

export function ReviewsSection({ tick }: P) {
  const { colors } = useTheme();
  const [filter, setFilter] = useState<"pending" | "approved" | "hidden">("pending");
  const { data, error, load } = useLoad<any[]>("/admin/reviews", [tick]);
  const set = async (id: string, status: string) => {
    try { await api(`/admin/reviews/${id}`, { method: "PUT", body: { status } }); toast(status === "approved" ? "Published" : "Hidden"); load(); } catch (e: any) { toast(e.message, "error"); }
  };
  const list = (data || []).filter((r) => r.status === filter);
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        {(["pending", "approved", "hidden"] as const).map((f) => (
          <Chip key={f} label={`${f[0].toUpperCase()}${f.slice(1)} (${(data || []).filter((r) => r.status === f).length})`} selected={filter === f} onPress={() => setFilter(f)} testID={`admin-reviews-${f}`} />
        ))}
      </View>
      {error ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !list.length ? <Empty icon="star" title="Nothing here" /> : list.map((r) => (
        <Card key={r.id} testID={`admin-review-${r.id}`} style={{ gap: space.sm }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <T v="h3" style={{ flex: 1 }}>{r.service_name} · {r.customer_name}</T>
            <Badge label={r.status} status={r.status === "approved" ? "active" : "inactive"} />
          </View>
          <Stars value={r.rating} />
          {r.comment ? <T v="small">{r.comment}</T> : <T v="caption" color={colors.muted}>No comment</T>}
          <View style={{ flexDirection: "row", gap: space.sm }}>
            {r.status !== "approved" ? <Button small title="Approve" onPress={() => set(r.id, "approved")} testID={`admin-review-approve-${r.id}`} style={{ flex: 1 }} /> : null}
            {r.status !== "hidden" ? <Button small variant="secondary" title="Hide" onPress={() => set(r.id, "hidden")} testID={`admin-review-hide-${r.id}`} style={{ flex: 1 }} /> : null}
          </View>
        </Card>
      ))}
    </View>
  );
}
