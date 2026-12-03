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

const SRC: Record<string, { label: string; hint: string }> = {
  membership: { label: "Memberships", hint: "Plans, renewals and add-ons" },
  visit: { label: "Home visits", hint: "Our own services, done by our partners" },
  vendor: { label: "Vendor jobs", hint: "Customer pays the vendor's price plus our margin" },
};

function Stat({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: "sage" }) {
  const { colors } = useTheme();
  return (
    <Card tone={tone} style={{ flex: 1, minWidth: 150, gap: 2 }}>
      <T v="caption" color={colors.muted}>{label}</T>
      <T v="h2">{value}</T>
      {sub ? <T v="caption" color={colors.muted}>{sub}</T> : null}
    </Card>
  );
}

function JobRow({ j }: { j: any }) {
  const { colors } = useTheme();
  const [open, setOpen] = useState(false);
  return (
    <Card testID={`revenue-job-${j.id}`} onPress={() => setOpen(!open)} style={{ gap: space.sm }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <View style={{ flex: 1, gap: 2 }}>
          <T weight="semibold" numberOfLines={1}>{j.title}</T>
          <T v="caption" color={colors.muted}>{SRC[j.source]?.label} · {j.customer_name || "Customer"}{j.partner ? ` · ${j.partner}` : ""} · {new Date(j.at).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}</T>
        </View>
        <View style={{ alignItems: "flex-end" }}>
          <T weight="bold">{money(j.gross)}</T>
          <T v="caption" color={colors.muted}>{j.source === "vendor" ? `margin ${money(j.gross - j.partner_cost)}` : `GST ${money(j.gst)}`}</T>
        </View>
        <Icon name={open ? "chevron-up" : "chevron-down"} size={16} color={colors.muted} />
      </View>
      {open ? (
        <View style={{ gap: 4, borderTopWidth: 1, borderTopColor: colors.border, paddingTop: space.sm }}>
          {(j.breakup || []).map((b: any, i: number) => <Row key={i} label={b.name} value={money(b.amount) + (b.gst ? `  +GST ${money(b.gst)}` : "")} />)}
          <Row label="Collected (incl. GST)" value={money(j.gross)} />
          <Row label="GST" value={money(j.gst)} />
          <Row label="Revenue excl. GST" value={money(j.net)} />
          {j.partner_cost ? <Row label="Paid to vendor" value={money(j.partner_cost)} /> : null}
        </View>
      ) : null}
    </Card>
  );
}

export function RevenueSection({ tick }: P) {
  const { colors } = useTheme();
  const [month, setMonth] = useState("");
  const [src, setSrc] = useState("");
  const { data, error, load } = useLoad<any>(`/admin/revenue/overview?months=6${month ? `&month=${month}` : ""}`, [tick, month]);
  if (error) return <ErrorView message={error} onRetry={load} />;
  if (!data) return <Loading />;
  const { summary: s, sources, trend } = data;
  const max = Math.max(1, ...trend.map((m: any) => m.gross));
  const jobs = (data.jobs as any[]).filter((j) => !src || j.source === src);
  return (
    <View style={{ gap: space.lg }} testID="revenue-dashboard">
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        {data.months.map((m: string) => <Chip key={m} label={monthLabel(m)} selected={m === data.month} onPress={() => setMonth(m)} testID={`revenue-pick-${m}`} />)}
      </View>

      <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
        <Stat tone="sage" label="Collected" value={money(s.gross)} sub={`${s.count} payments and jobs`} />
        <Stat label="GST in it" value={money(s.gst)} />
        <Stat label="Revenue excl. GST" value={money(s.net)} />
        <Stat label="Paid to vendors" value={money(sources.vendor.partner_cost)} sub={`${data.active_members} active members`} />
      </View>

      <View style={{ gap: space.sm }}>
        <T v="h3">Where it came from</T>
        {(["membership", "visit", "vendor"] as const).map((k) => {
          const x = sources[k];
          return (
            <Card key={k} testID={`revenue-source-${k}`} onPress={() => setSrc(src === k ? "" : k)} style={{ gap: space.sm, borderColor: src === k ? colors.brandPrimary : colors.border }}>
              <View style={{ flexDirection: "row", alignItems: "center" }}>
                <View style={{ flex: 1 }}><T v="h3">{SRC[k].label}</T><T v="caption" color={colors.muted}>{SRC[k].hint}</T></View>
                <T v="h3" color={colors.brandPrimary}>{money(x.gross)}</T>
              </View>
              <Row label={k === "membership" ? "Payments" : "Jobs"} value={String(x.count)} />
              <Row label="GST" value={money(x.gst)} />
              <Row label="Revenue excl. GST" value={money(x.net)} />
              {k === "visit" ? <><Row label="of which platform fees" value={money(x.platform_fees)} /><Row label="of which extra work on site" value={money(x.extras)} /></> : null}
              {k === "vendor" ? <><Row label="Paid out to vendors" value={money(x.partner_cost)} /><Row label="Our margin (excl. GST)" value={money(x.tez_net)} /></> : null}
            </Card>
          );
        })}
      </View>

      <Card style={{ gap: space.sm }} testID="revenue-trend">
        <T v="h3">Last 6 months</T>
        {trend.map((m: any) => (
          <View key={m.month} style={{ gap: 4 }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T v="small">{monthLabel(m.month)}</T><T v="small" weight="semibold">{money(m.gross)}</T></View>
            <View style={{ height: 8, borderRadius: 4, backgroundColor: colors.surfaceTertiary, flexDirection: "row", overflow: "hidden" }}>
              <View style={{ width: `${(m.membership / max) * 100}%`, backgroundColor: colors.brandPrimary }} />
              <View style={{ width: `${(m.visit / max) * 100}%`, backgroundColor: colors.warning }} />
              <View style={{ width: `${(m.vendor / max) * 100}%`, backgroundColor: colors.success }} />
            </View>
          </View>
        ))}
        <T v="caption" color={colors.muted}>Blue: memberships · Orange: home visits · Green: vendor jobs</T>
      </Card>

      <View style={{ gap: space.sm }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm, flexWrap: "wrap" }}>
          <T v="h3" style={{ flex: 1 }}>Every payment and job</T>
          <Chip label="All" selected={!src} onPress={() => setSrc("")} />
          {Object.keys(SRC).map((k) => <Chip key={k} label={SRC[k].label} selected={src === k} onPress={() => setSrc(src === k ? "" : k)} />)}
        </View>
        {jobs.length ? jobs.map((j) => <JobRow key={`${j.source}-${j.id}`} j={j} />) : <Empty icon="receipt" title="Nothing this month" text="Payments and jobs show here with their full breakup." />}
        {(data.notes as string[]).map((n, i) => <T key={i} v="caption" color={colors.muted}>{n}</T>)}
      </View>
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
