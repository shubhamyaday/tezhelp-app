import React, { useEffect, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { useRouter } from "expo-router";

import { api, fmtDate, fmtSlot, money } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Icon, Input, Loading, PhoneInput, Row, Sheet, T, toast } from "@/src/ui";

type P = { tick: number; go: (s: string) => void };

export function useLoad<T>(path: string, deps: any[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const load = async () => {
    setError("");
    try { setData(await api(path)); } catch (e: any) { setError(e.message); }
  };
  useEffect(() => { load(); }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  return { data, error, load, setData };
}

function Stat({ label, value, tone, testID }: { label: string; value: string | number; tone?: "brand" | "sage"; testID?: string }) {
  const { colors } = useTheme();
  const brand = tone === "brand";
  return (
    <View testID={testID} style={{ width: "48%", padding: space.lg, borderRadius: radius.lg, borderWidth: 1, borderColor: brand ? colors.brandPrimary : colors.border, backgroundColor: brand ? colors.brandPrimary : tone === "sage" ? colors.surfaceTertiary : colors.surfaceSecondary, gap: 2 }}>
      <T v="caption" color={brand ? colors.onBrand : colors.muted}>{label}</T>
      <T v="h1" color={brand ? colors.onBrand : colors.onSurface}>{value}</T>
    </View>
  );
}

export function Overview({ tick, go }: P) {
  const { colors } = useTheme();
  const { data: s, error, load } = useLoad<any>("/admin/stats", [tick]);
  if (error) return <ErrorView message={error} onRetry={load} />;
  if (!s) return <Loading />;
  return (
    <View style={{ gap: space.lg }}>
      {!s.payments_configured ? (
        <Card tone="sage" testID="admin-payments-warning"><T v="small" color={colors.warning}>Razorpay keys are not set — customers cannot pay online until they are added.</T></Card>
      ) : null}
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md, justifyContent: "space-between" }}>
        <Stat tone="brand" label="Revenue this month" value={money(s.revenue_month)} testID="admin-stat-revenue-month" />
        <Stat tone="sage" label="Total revenue" value={money(s.revenue_total)} />
        <Stat label="Customers" value={s.customers} testID="admin-stat-customers" />
        <Stat label="Active memberships" value={s.active_memberships} testID="admin-stat-active-memberships" />
        <Stat label="Today's visits" value={s.today_bookings} />
        <Stat label="Upcoming bookings" value={s.upcoming_bookings} />
        <Stat label="One-time bookings" value={s.one_time_bookings} />
        <Stat label="Membership bookings" value={s.membership_bookings} />
        <Stat label="Completed" value={s.completed_bookings} />
        <Stat label="Cancelled" value={s.cancelled_bookings} />
        <Stat label="Renewals due (7d)" value={s.renewals_due_7d} />
        <Stat label="Renewed memberships" value={s.renewals_done} />
      </View>
      <Card style={{ gap: space.sm }}>
        <T v="h3">Operational status</T>
        <Row label="Accounts awaiting activation" value={String(s.pending_activation)} />
        <Row label="Paused memberships" value={String(s.paused_memberships)} />
        <Row label="Refunds to process" value={String(s.refunds_pending)} color={s.refunds_pending ? colors.warning : undefined} />
        <Row label="Address changes to approve" value={String(s.household_changes_pending)} color={s.household_changes_pending ? colors.warning : undefined} />
        <Row label="Membership revenue" value={money(s.revenue_membership)} />
        <Row label="Booking revenue" value={money(s.revenue_bookings)} />
      </Card>
      <Card style={{ gap: space.sm }}>
        <T v="h3">Customer acquisition</T>
        {Object.entries(s.acquisition_sources).map(([k, v]) => <Row key={k} label={{ app: "Self-registered in app", admin: "Created by admin", csv: "CSV import" }[k] || k} value={String(v)} />)}
      </Card>
      <View style={{ flexDirection: "row", gap: space.md }}>
        <Button style={{ flex: 1 }} small title="Bookings" onPress={() => go("bookings")} />
        <Button style={{ flex: 1 }} small variant="secondary" title="Import CSV" onPress={() => go("import")} />
      </View>
    </View>
  );
}

const B_STATUS = ["", "confirmed", "pending_payment", "in_progress", "completed", "cancelled"];

export function BookingsSection({ tick }: P) {
  const { colors } = useTheme();
  const router = useRouter();
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  const [q, setQ] = useState("");
  const { data, error, load } = useLoad<any[]>(`/admin/bookings?status=${status}&type=${type}&q=${encodeURIComponent(q)}`, [tick, status, type, q]);
  return (
    <View style={{ gap: space.md }}>
      <Input testID="admin-bookings-search" placeholder="Search booking ID, name or mobile" value={q} onChangeText={setQ} />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        {B_STATUS.map((s) => <Chip key={s} label={s ? s.replace("_", " ") : "All"} selected={status === s} onPress={() => setStatus(s)} testID={`admin-bookings-filter-${s || "all"}`} />)}
        <Chip label="One-time" selected={type === "one_time"} onPress={() => setType(type === "one_time" ? "" : "one_time")} testID="admin-bookings-type-one-time" />
        <Chip label="Membership" selected={type === "membership"} onPress={() => setType(type === "membership" ? "" : "membership")} testID="admin-bookings-type-membership" />
      </ScrollView>
      {error ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !data.length ? <Empty title="No bookings found" /> : data.map((b) => (
        <Card key={b.id} testID={`admin-booking-${b.id}`} onPress={() => router.push(`/admin/booking/${b.id}`)} style={{ gap: 4 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
            <T v="h3">{b.code} · {b.service_name}</T>
            <Badge status={b.status} />
          </View>
          <T v="small" color={colors.muted}>{b.customer_name} · {b.customer_mobile}</T>
          <T v="small">{fmtDate(b.date)} at {fmtSlot(b.slot)} · {b.type === "membership" ? "Membership" : "One-time"} · {money(b.total)}</T>
          {b.assigned_to ? <T v="caption" color={colors.muted}>Assigned: {b.assigned_to}</T> : null}
          {b.refund_status === "requested" ? <Badge label="Refund requested" status="paused" /> : null}
        </Card>
      ))}
    </View>
  );
}

export function CustomersSection({ tick }: P) {
  const { colors } = useTheme();
  const router = useRouter();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ name: "", mobile: "", email: "" });
  const [saving, setSaving] = useState(false);
  const { data, error, load } = useLoad<any[]>(`/admin/customers?q=${encodeURIComponent(q)}&status=${status}`, [tick, q, status]);
  const create = async () => {
    setSaving(true);
    try {
      const u = await api("/admin/customers", { body: { ...f, email: f.email || null } });
      toast("Customer created");
      setOpen(false);
      setF({ name: "", mobile: "", email: "" });
      router.push(`/admin/customer/${u.id}`);
    } catch (e: any) { toast(e.message, "error"); } finally { setSaving(false); }
  };
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
        <View style={{ flex: 1 }}><Input testID="admin-customers-search" placeholder="Search name or mobile" value={q} onChangeText={setQ} /></View>
        <Button small icon="plus" title="New" onPress={() => setOpen(true)} testID="admin-customer-create-button" />
      </View>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        {["", "active", "pending_activation", "inactive"].map((s) => <Chip key={s} label={s ? s.replace("_", " ") : "All"} selected={status === s} onPress={() => setStatus(s)} testID={`admin-customers-filter-${s || "all"}`} />)}
      </ScrollView>
      {error ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !data.length ? <Empty icon="users" title="No customers yet" /> : data.map((u) => (
        <Card key={u.id} testID={`admin-customer-${u.id}`} onPress={() => router.push(`/admin/customer/${u.id}`)} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <View style={{ flex: 1, gap: 2 }}>
            <T v="h3">{u.name}</T>
            <T v="small" color={colors.muted}>{u.mobile} · via {u.source}</T>
            <View style={{ flexDirection: "row", gap: space.sm }}>
              <Badge status={u.status} />
              {u.membership ? <Badge label={u.membership.plan} status="active" /> : null}
            </View>
          </View>
          <Icon name="chevron-right" size={18} color={colors.muted} />
        </Card>
      ))}
      <Sheet visible={open} onClose={() => setOpen(false)} title="New customer" testID="admin-customer-sheet">
        <Input testID="admin-customer-name-input" label="Full name" value={f.name} onChangeText={(v) => setF({ ...f, name: v })} />
        <PhoneInput testID="admin-customer-mobile-input" value={f.mobile} onChangeText={(v) => setF({ ...f, mobile: v })} />
        <Input testID="admin-customer-email-input" label="Email (optional)" value={f.email} onChangeText={(v) => setF({ ...f, email: v })} autoCapitalize="none" />
        <T v="caption" color={colors.muted}>The customer activates the account with a 6-digit code you send them (or Google sign-in with the same email) and sets their own PIN.</T>
        <Button testID="admin-customer-save-button" title="Create customer" loading={saving} onPress={create} />
      </Sheet>
    </View>
  );
}

export function MembershipActions({ m, onDone }: { m: any; onDone: () => void }) {
  const [busy, setBusy] = useState("");
  const act = async (action: string, visits_delta = 0) => {
    setBusy(action + visits_delta);
    try { await api(`/admin/memberships/${m.id}/action`, { body: { action, visits_delta } }); toast("Membership updated"); onDone(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
      {m.status === "active" ? <Button small variant="secondary" title="Pause" loading={busy === "pause0"} onPress={() => act("pause")} testID={`membership-pause-${m.id}`} /> : null}
      {m.status === "paused" ? <Button small variant="secondary" title="Resume" loading={busy === "resume0"} onPress={() => act("resume")} testID={`membership-resume-${m.id}`} /> : null}
      {m.status !== "cancelled" ? <Button small variant="secondary" title="Renew" loading={busy === "renew0"} onPress={() => act("renew")} testID={`membership-renew-${m.id}`} /> : null}
      {m.visits_total > 0 && ["active", "paused"].includes(m.status) ? (
        <>
          <Button small variant="secondary" title="+1 visit" onPress={() => act("adjust_visits", 1)} testID={`membership-add-visit-${m.id}`} />
          <Button small variant="secondary" title="−1 visit" onPress={() => act("adjust_visits", -1)} testID={`membership-remove-visit-${m.id}`} />
        </>
      ) : null}
      {["active", "paused"].includes(m.status) ? <Button small variant="danger" title="Cancel" loading={busy === "cancel0"} onPress={() => act("cancel")} testID={`membership-cancel-${m.id}`} /> : null}
    </View>
  );
}

export function MembershipsSection({ tick }: P) {
  const { colors } = useTheme();
  const router = useRouter();
  const [status, setStatus] = useState("");
  const { data, error, load } = useLoad<any[]>(`/admin/memberships?status=${status}`, [tick, status]);
  return (
    <View style={{ gap: space.md }}>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        {["", "active", "paused", "expired", "cancelled"].map((s) => <Chip key={s} label={s || "All"} selected={status === s} onPress={() => setStatus(s)} testID={`admin-memberships-filter-${s || "all"}`} />)}
      </ScrollView>
      <T v="caption" color={colors.muted}>To activate a membership manually, open the customer and tap "Add membership".</T>
      {error ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !data.length ? <Empty icon="badge-check" title="No memberships" /> : data.map((m) => (
        <Card key={m.id} testID={`admin-membership-${m.id}`} style={{ gap: space.sm }}>
          <Pressable onPress={() => router.push(`/admin/customer/${m.user_id}`)} style={{ gap: 2 }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
              <T v="h3">{m.customer_name}</T>
              <Badge status={m.status} />
            </View>
            <T v="small" color={colors.muted}>{m.plan_name} · {m.customer_mobile} · via {m.source}</T>
            <T v="small">Since {fmtDate(m.start_date)} · {m.autopay?.status === "active" ? "Renews" : "Due"} {fmtDate(m.end_date)}{m.autopay ? ` · Autopay ${m.autopay.status}` : ""}</T>
            <T v="small" color={colors.muted}>{m.bookings_count} booking(s) · {money(m.paid_total || 0)} paid{m.last_payment ? ` · last ${fmtDate(m.last_payment.slice(0, 10))}` : ""}</T>
          </Pressable>
          <MembershipActions m={m} onDone={load} />
        </Card>
      ))}
    </View>
  );
}

export function CatalogSection({ tick }: P) {
  const { colors } = useTheme();
  const router = useRouter();
  const [entity, setEntity] = useState<"services" | "addons" | "plans">("services");
  const { data, error, load } = useLoad<any[]>(`/admin/catalog/${entity}`, [tick, entity]);
  const toggle = async (x: any) => {
    try { await api(`/admin/catalog/${entity}/${x.id}`, { method: "PUT", body: { active: !x.active } }); load(); } catch (e: any) { toast(e.message, "error"); }
  };
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        {(["services", "addons", "plans"] as const).map((e) => <Chip key={e} label={{ services: "Services", addons: "Add-ons", plans: "Membership plans" }[e]} selected={entity === e} onPress={() => setEntity(e)} testID={`admin-catalog-${e}`} />)}
      </View>
      <Button small icon="plus" title={`New ${entity === "addons" ? "add-on" : entity.slice(0, -1)}`} onPress={() => router.push({ pathname: "/admin/edit", params: { entity } })} testID="admin-catalog-create-button" />
      {error ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !data.length ? <Empty title="Nothing here yet" /> : data.map((x) => (
        <Card key={x.id} testID={`admin-${entity}-${x.id}`} onPress={() => router.push({ pathname: "/admin/edit", params: { entity, id: x.id } })} style={{ gap: 4 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
            <T v="h3" style={{ flex: 1 }}>{x.name}</T>
            <Pressable onPress={() => toggle(x)} testID={`admin-toggle-${x.id}`}><Badge label={x.active ? "Enabled" : "Disabled"} status={x.active ? "active" : "inactive"} /></Pressable>
          </View>
          <T v="small" color={colors.muted}>
            {money(x.price)} + {x.gst_rate}% GST{entity === "plans" ? ` · ${x.visits_per_cycle} visit(s) / ${x.duration_days} days` : x.duration_mins ? ` · ${x.duration_mins} mins` : ""}{entity === "addons" ? ` · max ${x.max_qty}` : ""}
          </T>
        </Card>
      ))}
    </View>
  );
}
