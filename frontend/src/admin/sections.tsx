import React, { useEffect, useState } from "react";
import { Alert, Platform, Pressable, ScrollView, View } from "react-native";
import { useRouter } from "expo-router";

import { api, fmtDate, fmtSlot, money } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { useWide } from "@/src/useWide";
import { Split, Table } from "@/src/admin/split";
import { BookingDetail } from "@/app/admin/booking/[id]";
import { CustomerDetail } from "@/app/admin/customer/[id]";
import { Badge, Button, Card, Chip, Empty, ErrorView, Icon, Input, Loading, Row, T, toast } from "@/src/ui";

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
  const wide = useWide();
  return (
    <View testID={testID} style={{ width: wide ? "23.5%" : "48%", padding: space.lg, borderRadius: radius.lg, borderWidth: 1, borderColor: brand ? colors.brandPrimary : colors.border, backgroundColor: brand ? colors.brandPrimary : tone === "sage" ? colors.surfaceTertiary : colors.surfaceSecondary, gap: 2 }}>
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

/** Marks a member so they stand out in lists: a crown pill, plus a coloured edge on the card (see memberEdge). */
export function MemberTag({ plan }: { plan?: string | null }) {
  const { colors } = useTheme();
  return (
    <View testID="member-tag" accessibilityLabel="Member" style={{ flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 8, paddingVertical: 3, borderRadius: radius.pill, backgroundColor: colors.brandPrimary }}>
      <Icon name="crown" size={12} color={colors.onBrandPrimary} />
      <T v="caption" color={colors.onBrandPrimary} weight="bold">{plan ? `Member · ${plan}` : "Member"}</T>
    </View>
  );
}
export const memberEdge = (on: boolean, color: string) => (on ? { borderLeftWidth: 5, borderLeftColor: color } : {});

export function BookingsSection({ tick }: P) {
  const { colors } = useTheme();
  const router = useRouter();
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  const [who, setWho] = useState("");
  const [q, setQ] = useState("");
  const { data, error, load } = useLoad<any[]>(`/admin/bookings?status=${status}&type=${type}&who=${who}&q=${encodeURIComponent(q)}`, [tick, status, type, who, q]);
  const wide = useWide();
  const [sel, setSel] = useState<any>(null);
  const bookingTable = data && data.length ? (
    <Table
      rows={data}
      selectedId={sel?.id}
      onSelect={setSel}
      edge={(b) => b.member}
      cols={[
        { key: "svc", label: "Booking", flex: 1.6, render: (b) => <View style={{ gap: 2 }}><T v="body" weight="semibold">{b.service_name}</T><T v="caption" color={colors.muted}>{b.code}</T></View> },
        { key: "cust", label: "Customer", flex: 1.6, render: (b) => <View style={{ gap: 4, alignItems: "flex-start" }}><T v="body">{b.customer_name}</T>{b.member ? <MemberTag /> : <T v="caption" color={colors.muted}>Regular customer</T>}</View> },
        { key: "when", label: "When", flex: 1.3, render: (b) => <View style={{ gap: 2 }}><T v="small">{fmtDate(b.date)}</T><T v="caption" color={colors.muted}>{fmtSlot(b.slot)}</T></View> },
        { key: "amt", label: "Amount", flex: 0.9, render: (b) => <View style={{ gap: 2 }}><T v="small" weight="semibold">{money(b.total)}</T><T v="caption" color={colors.muted}>{b.type === "membership" ? "Membership" : "Paid"}</T></View> },
        { key: "st", label: "Status", flex: 1, render: (b) => <Badge status={b.status} /> },
      ]}
    />
  ) : null;
  return (
    <View style={{ gap: space.md }}>
      <Input testID="admin-bookings-search" placeholder="Search booking ID, name or mobile" value={q} onChangeText={setQ} />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        {B_STATUS.map((s) => <Chip key={s} label={s ? s.replace("_", " ") : "All"} selected={status === s} onPress={() => setStatus(s)} testID={`admin-bookings-filter-${s || "all"}`} />)}
        <Chip label="One-time" selected={type === "one_time"} onPress={() => setType(type === "one_time" ? "" : "one_time")} testID="admin-bookings-type-one-time" />
        <Chip label="Membership visit" selected={type === "membership"} onPress={() => setType(type === "membership" ? "" : "membership")} testID="admin-bookings-type-membership" />
        <Chip label="Members only" selected={who === "member"} onPress={() => setWho(who === "member" ? "" : "member")} testID="admin-bookings-who-member" />
        <Chip label="Non-members" selected={who === "normal"} onPress={() => setWho(who === "normal" ? "" : "normal")} testID="admin-bookings-who-normal" />
      </ScrollView>
      {error ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !data.length ? <Empty title="No bookings found" /> : wide ? (
        <Split list={bookingTable} detail={sel ? <BookingDetail key={sel.id} id={sel.id} embedded /> : null} onClose={() => setSel(null)} title={sel ? `${sel.code} · ${sel.service_name}` : ""} />
      ) : data.map((b) => (
        <Card key={b.id} testID={`admin-booking-${b.id}`} onPress={() => router.push(`/admin/booking/${b.id}`)} style={{ gap: 4, ...memberEdge(b.member, colors.brandPrimary) }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}>
            <T v="h3" style={{ flex: 1 }}>{b.code} · {b.service_name}</T>
            <Badge status={b.status} />
          </View>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm, flexWrap: "wrap" }}>
            {b.member ? <MemberTag /> : <T v="caption" color={colors.muted} testID="normal-tag">Regular customer</T>}
            {b.frequency && b.frequency !== "once" ? <Badge label={b.frequency === "weekly" ? "Repeats weekly" : "Repeats every 2 wks"} /> : null}
          </View>
          <T v="small" color={colors.muted}>{b.customer_name} · {b.customer_mobile}</T>
          <T v="small">{fmtDate(b.date)} at {fmtSlot(b.slot)} · {b.type === "membership" ? "Covered by membership" : "Paid"} · {money(b.total)}</T>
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
  const [who, setWho] = useState("");
  const { data, error, load } = useLoad<any[]>(`/admin/customers?q=${encodeURIComponent(q)}&status=${status}&who=${who}`, [tick, q, status, who]);
  const wide = useWide();
  const [sel, setSel] = useState<any>(null);
  const customerTable = data && data.length ? (
    <Table
      rows={data}
      selectedId={sel?.id}
      onSelect={setSel}
      edge={(u) => !!u.membership}
      cols={[
        { key: "name", label: "Customer", flex: 1.6, render: (u) => <View style={{ gap: 2 }}><T v="body" weight="semibold">{u.name}</T><T v="caption" color={colors.muted}>{u.mobile}</T></View> },
        { key: "plan", label: "Plan", flex: 2.2, render: (u) => (u.membership ? <MemberTag plan={u.membership.plan} /> : <T v="caption" color={colors.muted}>Regular customer</T>) },
        { key: "src", label: "Source", flex: 1, render: (u) => <T v="small" color={colors.muted}>{u.source || "—"}</T> },
        { key: "st", label: "Status", flex: 1, render: (u) => <Badge status={u.status} /> },
      ]}
    />
  ) : null;
  return (
    <View style={{ gap: space.md }}>
      <Input testID="admin-customers-search" placeholder="Search name or mobile" value={q} onChangeText={setQ} />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        {["", "active", "pending_activation", "inactive"].map((s) => <Chip key={s} label={s ? s.replace("_", " ") : "All"} selected={status === s} onPress={() => setStatus(s)} testID={`admin-customers-filter-${s || "all"}`} />)}
        <Chip label="Members" selected={who === "member"} onPress={() => setWho(who === "member" ? "" : "member")} testID="admin-customers-who-member" />
        <Chip label="Non-members" selected={who === "normal"} onPress={() => setWho(who === "normal" ? "" : "normal")} testID="admin-customers-who-normal" />
      </ScrollView>
      {error ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !data.length ? <Empty icon="users" title="No customers yet" /> : wide ? (
        <Split list={customerTable} detail={sel ? <CustomerDetail key={sel.id} id={sel.id} embedded /> : null} onClose={() => setSel(null)} title={sel?.name || ""} />
      ) : data.map((u) => (
        <Card key={u.id} testID={`admin-customer-${u.id}`} onPress={() => router.push(`/admin/customer/${u.id}`)} style={{ flexDirection: "row", alignItems: "center", gap: space.md, ...memberEdge(!!u.membership, colors.brandPrimary) }}>
          <View style={{ flex: 1, gap: 2 }}>
            <T v="h3">{u.name}</T>
            <T v="small" color={colors.muted}>{u.mobile}{u.source ? ` · via ${u.source}` : ""}</T>
            <View style={{ flexDirection: "row", gap: space.sm }}>
              <Badge status={u.status} />
              {u.membership ? <MemberTag plan={u.membership.plan} /> : null}
            </View>
          </View>
          <Icon name="chevron-right" size={18} color={colors.muted} />
        </Card>
      ))}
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

export function MembershipsSection({ tick, go }: P) {
  const { colors } = useTheme();
  const router = useRouter();
  const [status, setStatus] = useState("");
  const [tab, setTab] = useState<"members" | "plans">("members");
  const { data, error, load } = useLoad<any[]>(`/admin/memberships?status=${status}`, [tick, status]);
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <Chip label="Members" selected={tab === "members"} onPress={() => setTab("members")} testID="admin-memberships-tab-members" />
        <Chip label="Plans" selected={tab === "plans"} onPress={() => setTab("plans")} testID="admin-memberships-tab-plans" />
      </View>
      {tab === "plans" ? <PlansPanel tick={tick} go={go} /> : (<>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        {["", "active", "paused", "expired", "cancelled"].map((s) => <Chip key={s} label={s || "All"} selected={status === s} onPress={() => setStatus(s)} testID={`admin-memberships-filter-${s || "all"}`} />)}
      </ScrollView>
      <T v="caption" color={colors.muted}>To activate a membership manually, open the customer and tap &quot;Add membership&quot;.</T>
      {error ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !data.length ? <Empty icon="badge-check" title="No memberships" /> : data.map((m) => (
        <Card key={m.id} testID={`admin-membership-${m.id}`} style={{ gap: space.sm }}>
          <Pressable onPress={() => router.push(`/admin/customer/${m.user_id}`)} style={{ gap: 2 }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
              <T v="h3">{m.customer_name}</T>
              <Badge status={m.status} />
            </View>
            <T v="small" color={colors.muted}>{m.plan_name} · {m.customer_mobile}{m.source ? ` · via ${m.source}` : ""}</T>
            <T v="small">Since {fmtDate(m.start_date)} · {m.autopay?.status === "active" ? "Renews" : "Due"} {fmtDate(m.end_date)}{m.autopay ? ` · Autopay ${m.autopay.status}` : ""}</T>
            <T v="small" color={colors.muted}>{m.bookings_count} booking(s) · {money(m.paid_total || 0)} paid{m.last_payment ? ` · last ${fmtDate(m.last_payment.slice(0, 10))}` : ""}</T>
          </Pressable>
          <MembershipActions m={m} onDone={load} />
        </Card>
      ))}
      </>)}
    </View>
  );
}

/** The rate card behind plan customisation: members' discount and a discount per visit frequency. Service prices are set on each service. */
function RateCard() {
  const { colors } = useTheme();
  const { data, load } = useLoad<any>("/admin/settings", []);
  const [f, setF] = useState<Record<string, string> | null>(null);
  const [saving, setSaving] = useState(false);
  if (!data) return null;
  const cm = data.custom_membership || {};
  const freqs: any[] = cm.frequencies || [{ key: "monthly", label: "Once a month", visits_per_month: 1 }, { key: "fortnightly", label: "Every 2 weeks", visits_per_month: 2 }, { key: "weekly", label: "Every week", visits_per_month: 4 }];
  const val = (k: string, d: any) => (f && k in f ? f[k] : String(d ?? 0));
  const save = async () => {
    setSaving(true);
    try {
      const next = { ...cm, member_discount_pct: Number(val("member", cm.member_discount_pct ?? 10)) || 0,
        frequencies: freqs.map((x) => ({ ...x, discount_pct: Number(val(`f-${x.key}`, x.discount_pct ?? 0)) || 0 })) };
      await api("/admin/settings", { method: "PUT", body: { custom_membership: next } });
      toast("Rate card saved");
      setF(null);
      load();
    } catch (e: any) { toast(e.message, "error"); } finally { setSaving(false); }
  };
  return (
    <Card style={{ gap: space.sm }} testID="admin-rate-card">
      <T v="h3">Customisation rate card</T>
      <T v="caption" color={colors.muted}>When a member adds units or visits to their plan, each extra unit is priced from the service price (or its member price), less these discounts. Set to 0 for none.</T>
      <Input testID="rate-member-discount" label="Member discount % on extras" value={val("member", cm.member_discount_pct ?? 10)} keyboardType="decimal-pad" onChangeText={(x) => setF({ ...(f || {}), member: x })} />
      {freqs.map((x) => <Input key={x.key} testID={`rate-freq-${x.key}`} label={`${x.label} (${x.visits_per_month} visit/month): extra discount %`} value={val(`f-${x.key}`, x.discount_pct ?? 0)} keyboardType="decimal-pad" onChangeText={(v) => setF({ ...(f || {}), [`f-${x.key}`]: v })} />)}
      {f ? <Button small title="Save rate card" loading={saving} onPress={save} testID="rate-save" /> : null}
    </Card>
  );
}

/** Membership plans: create, edit, publish. Each plan opens the structured editor at /admin/plan. */
function PlansPanel({ tick }: P) {
  const { colors } = useTheme();
  const router = useRouter();
  const { data, error, load } = useLoad<any[]>("/admin/catalog/plans", [tick]);
  const counts = useLoad<any[]>("/admin/memberships?status=active", [tick]).data;
  const toggle = async (x: any) => {
    const msg = x.active ? `Unpublish ${x.name}? Customers won't be able to join it.` : `Publish ${x.name}? Customers will be able to join it right away.`;
    if (Platform.OS === "web" ? !window.confirm(msg) : !(await new Promise((ok) => Alert.alert("Are you sure?", msg, [{ text: "Cancel", style: "cancel", onPress: () => ok(false) }, { text: "Yes", onPress: () => ok(true) }])))) return;
    try { await api(`/admin/catalog/plans/${x.id}`, { method: "PUT", body: { active: !x.active } }); load(); } catch (e: any) { toast(e.message, "error"); }
  };
  return (
    <View style={{ gap: space.md }}>
      <Button icon="plus" title="Create membership plan" onPress={() => router.push("/admin/plan")} testID="admin-plan-create-button" />
      <T v="caption" color={colors.muted}>Published plans appear to customers and are compared side by side. Drafts stay hidden.</T>
      {error ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !data.length ? <Empty icon="badge-check" title="No plans yet" /> : data.map((x) => {
        const members = (counts || []).filter((m) => m.plan_id === x.id).length;
        const tier = x.home?.tier;
        return (
          <Card key={x.id} testID={`admin-plan-${x.id}`} onPress={() => router.push({ pathname: "/admin/plan", params: { id: x.id } })} style={{ gap: 6, ...(tier === "gold" ? { borderWidth: 2, borderColor: colors.warning, backgroundColor: colors.warningSoft } : {}) }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.sm }}>
              <T v="h3" style={{ flex: 1 }}>{x.name}</T>
              <Pressable onPress={() => toggle(x)} hitSlop={12} testID={`admin-plan-toggle-${x.id}`}><Badge label={x.archived ? "Archived" : x.active ? "Published" : "Draft"} status={x.active && !x.archived ? "active" : "inactive"} /></Pressable>
            </View>
            <T v="small">{x.price ? `${money(x.price)} + ${x.gst_rate}% GST / ${x.billing_label || "month"}` : "Price not set"}</T>
            <T v="caption" color={colors.muted}>
              {tier ? `${tier[0].toUpperCase()}${tier.slice(1)} · ` : ""}{(x.items || []).length} service(s) · {x.visits_per_cycle} visit(s)/cycle · {members} active member(s)
            </T>
          </Card>
        );
      })}
      <RateCard />
    </View>
  );
}

export function CatalogSection({ tick }: P) {
  const { colors } = useTheme();
  const router = useRouter();
  const [entity, setEntity] = useState<"services" | "addons">("services");
  const { data, error, load } = useLoad<any[]>(`/admin/catalog/${entity}`, [tick, entity]);
  const toggle = async (x: any) => {
    try { await api(`/admin/catalog/${entity}/${x.id}`, { method: "PUT", body: { active: !x.active } }); load(); } catch (e: any) { toast(e.message, "error"); }
  };
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        {(["services", "addons"] as const).map((e) => <Chip key={e} label={{ services: "Services", addons: "Add-ons" }[e]} selected={entity === e} onPress={() => setEntity(e)} testID={`admin-catalog-${e}`} />)}
      </View>
      <Button small icon="plus" title={`New ${entity === "addons" ? "add-on" : entity.slice(0, -1)}`} onPress={() => router.push({ pathname: "/admin/edit", params: { entity } })} testID="admin-catalog-create-button" />
      {error ? <ErrorView message={error} onRetry={load} /> : !data ? <Loading /> : !data.length ? <Empty title="Nothing here yet" /> : data.map((x) => (
        <Card key={x.id} testID={`admin-${entity}-${x.id}`} onPress={() => router.push({ pathname: "/admin/edit", params: { entity, id: x.id } })} style={{ gap: 4 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
            <T v="h3" style={{ flex: 1 }}>{x.name}</T>
            <Pressable onPress={() => toggle(x)} testID={`admin-toggle-${x.id}`}><Badge label={x.active ? "Enabled" : "Disabled"} status={x.active ? "active" : "inactive"} /></Pressable>
          </View>
          <T v="small" color={colors.muted}>
            {money(x.price)} + {x.gst_rate}% GST{x.duration_mins ? ` · ${x.duration_mins} mins` : ""}{entity === "addons" ? ` · max ${x.max_qty}` : ""}
          </T>
        </Card>
      ))}
    </View>
  );
}
