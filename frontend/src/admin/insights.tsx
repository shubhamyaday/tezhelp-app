import React, { useState } from "react";
import { View } from "react-native";
import { useRouter } from "expo-router";

import { api, money } from "@/src/api";
import { Stars } from "@/src/components/ReviewCard";
import { Avatar } from "@/src/components/Partner";
import { radius, space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Icon, Loading, Row, Sheet, T, toast } from "@/src/ui";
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

const ENGAGEMENT: Record<string, string> = { full_time: "Full-time", part_time: "Part-time" };

export function PartnerTypeTag({ p }: { p: any }) {
  const { colors } = useTheme();
  const vendor = p.type === "vendor";
  return (
    <View style={{ alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 8, paddingVertical: 3, borderRadius: radius.pill, backgroundColor: vendor ? colors.warningSoft : colors.brandTertiary }}>
      <Icon name={vendor ? "building-2" : "user-round"} size={12} color={vendor ? colors.warning : colors.brandPrimary} />
      <T v="caption" weight="bold" color={vendor ? colors.warning : colors.brandPrimary}>{vendor ? "Vendor" : p.type === "crew" ? `Crew · ${ENGAGEMENT[p.engagement] || "Full-time"}` : `Human · ${ENGAGEMENT[p.engagement] || "Full-time"}`}</T>
    </View>
  );
}

export function PartnersSection({ tick }: P) {
  const { colors } = useTheme();
  const router = useRouter();
  const [type, setType] = useState("");
  const [pick, setPick] = useState(false);
  const { data, error, load } = useLoad<any[]>(`/admin/partners?type=${type}`, [tick, type]);
  const all = useLoad<any[]>("/admin/partners", [tick]);
  const count = (t: string) => (all.data || []).filter((p) => (t === "vendor" ? p.type === "vendor" : t === "crew" ? p.type === "crew" : p.type !== "vendor" && p.type !== "crew")).length;
  return (
    <View style={{ gap: space.md }}>
      <Button small icon="plus" title="Add partner" onPress={() => setPick(true)} testID="admin-partner-create" />
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Chip label={`All${all.data ? ` (${all.data.length})` : ""}`} selected={!type} onPress={() => setType("")} testID="admin-partners-all" />
        <Chip label={`Human${all.data ? ` (${count("human")})` : ""}`} selected={type === "human"} onPress={() => setType("human")} testID="admin-partners-human" />
        <Chip label={`Vendors${all.data ? ` (${count("vendor")})` : ""}`} selected={type === "vendor"} onPress={() => setType("vendor")} testID="admin-partners-vendor" />
        <Chip label={`Crew${all.data ? ` (${count("crew")})` : ""}`} selected={type === "crew"} onPress={() => setType("crew")} testID="admin-partners-crew" />
      </View>
      <T v="caption" color={colors.muted}>
        {type === "vendor"
          ? "Vendors are vetted service businesses. They quote for requests the membership doesn't cover, and only verified vendors get quote requests."
          : type === "human"
          ? "Human partners work directly with TezHelp, full-time or part-time. Booking slots open only when one of them is working and free."
          : "Human partners do your booked visits. Vendors quote for work outside the membership. Everyone signs in with their phone number and the PIN you set."}
      </T>
      {error ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !data.length ? <Empty icon="users" title={type === "vendor" ? "No vendors yet" : "No partners yet"} text={type === "vendor" ? "Add a service business, tick off its verification checks, and it can start quoting." : "Until you add human partners, slots use the capacity in Settings."} /> : data.map((p) => {
        const vendor = p.type === "vendor";
        const ver = p.vendor?.verification?.status;
        return (
          <Card key={p.id} testID={`admin-partner-${p.id}`} onPress={() => router.push(`/admin/partner/${p.id}`)} style={{ flexDirection: "row", alignItems: "center", gap: space.md, borderLeftWidth: 4, borderLeftColor: vendor ? colors.warning : colors.brandPrimary }}>
            <Avatar url={p.photo_url} />
            <View style={{ flex: 1, gap: 3 }}>
              <T v="h3">{vendor ? p.vendor?.business_name || p.name : p.name}</T>
              <PartnerTypeTag p={p} />
              <T v="small" color={colors.muted}>{vendor ? `${p.name} · ` : ""}{(p.categories || []).map((c: string) => c.replace(/_/g, " ")).join(", ") || "No category"} · {p.mobile}</T>
              <T v="caption" color={colors.muted}>{vendor ? `${p.open_leads || 0} active lead(s)` : `${p.jobs_today} job(s) today`}</T>
            </View>
            {vendor ? <Badge label={p.status !== "active" ? "inactive" : ver === "verified" ? "verified" : "pending check"} status={p.status === "active" && ver === "verified" ? "active" : "paused"} /> : <Badge label={p.status === "banned" ? "suspended" : p.status !== "active" ? "inactive" : p.online ? "online" : "offline"} status={p.status === "active" && p.online ? "active" : "inactive"} />}
          </Card>
        );
      })}
      <Sheet visible={pick} onClose={() => setPick(false)} title="Add a partner" testID="admin-partner-type-sheet">
        {([["human", "user-round", "Human partner", "A person who works directly with TezHelp, full-time or part-time. Gets your booked visits automatically."], ["vendor", "building-2", "Vendor", "A vetted service business. Quotes for requests outside the membership, like repairs, painting or installations."]] as const).map(([k, icon, title, text]) => (
          <Card key={k} testID={`admin-partner-type-${k}`} onPress={() => { setPick(false); router.push({ pathname: "/admin/partner/[id]", params: { id: "new", type: k } }); }} style={{ flexDirection: "row", gap: space.md, alignItems: "center" }}>
            <Icon name={icon} size={26} color={colors.brandPrimary} />
            <View style={{ flex: 1, gap: 2 }}><T v="h3">{title}</T><T v="small" color={colors.muted}>{text}</T></View>
            <Icon name="chevron-right" size={18} color={colors.muted} />
          </Card>
        ))}
      </Sheet>
    </View>
  );
}
