import React, { useState } from "react";
import { ScrollView, View } from "react-native";

import { api, fmtDate } from "@/src/api";
import { FloorPlan } from "@/src/components/FloorPlan";
import { ASSET_TYPES, LIFECYCLE_LABEL, labelOf } from "@/src/home/types";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Input, Loading, T, toast } from "@/src/ui";
import { useLoad } from "./sections";

type P = { tick: number; go: (s: string) => void };
const FILTERS = [["", "All"], ["onboarding_incomplete", "Onboarding incomplete"], ["inspection_pending", "Inspection pending"], ["inspection_scheduled", "Inspection scheduled"],
  ["operational", "Operationally ready"], ["active", "Membership active"], ["renewal_due", "Renewal due"], ["expired", "Expired"], ["service_due", "Service due"]];

function Detail({ id, onBack }: { id: string; onBack: () => void }) {
  const { colors } = useTheme();
  const d = useLoad<any>(`/admin/home/households/${id}`, [id]);
  const pros = useLoad<any[]>("/admin/partners", []);
  const [busy, setBusy] = useState("");
  const [reason, setReason] = useState("");
  if (d.error) return <ErrorView message={d.error} onRetry={d.load} />;
  if (!d.data) return <Loading />;
  const h = d.data;
  const insp = (h.inspections || []).find((i: any) => i.status === "scheduled" || i.status === "in_progress");
  const call = async (key: string, path: string, body: any, ok: string) => {
    setBusy(key);
    try { await api(`/admin/home/${path}`, { method: "POST", body }); toast(ok); await d.load(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  return (
    <View style={{ gap: space.lg }} testID="admin-home-detail">
      <Button small variant="ghost" icon="chevron-left" title="All homes" onPress={onBack} testID="admin-home-back" />
      <Card style={{ gap: space.xs }}>
        <T v="h2">{h.household.name || "Home"}</T>
        <T v="small">{h.owner?.name} · {h.owner?.mobile}</T>
        <T v="small" color={colors.muted}>{h.household.flat}, {h.household.society}, {h.household.locality} {h.household.pincode}</T>
        <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
          <Badge label={LIFECYCLE_LABEL[h.lifecycle] || h.lifecycle} />
          <Badge label={`${h.tier} · ${h.score}% profile`} />
        </View>
      </Card>
      <Card style={{ gap: 4 }}>
        <T v="h3">Readiness</T>
        {h.readiness.items.map((i: any) => <T key={i.key} v="small" color={i.ok ? colors.success : colors.muted}>{i.ok ? "✓" : "○"} {i.label}</T>)}
        {h.readiness.forced ? <T v="caption" color={colors.warning}>Marked ready by an admin override.</T> : null}
        {!h.readiness.ready ? (
          <>
            <Input label="Reason (to force it ready)" value={reason} onChangeText={setReason} testID="admin-home-reason" />
            <View style={{ flexDirection: "row", gap: space.sm }}>
              <Button small variant="secondary" title="Mark ready" loading={busy === "ready"} onPress={() => call("ready", `households/${id}/ready`, {}, "Marked ready")} testID="admin-home-ready" />
              <Button small variant="danger" title="Force ready" disabled={reason.trim().length < 5} loading={busy === "force"} onPress={() => call("force", `households/${id}/ready`, { force: true, reason }, "Forced ready (audited)")} testID="admin-home-force" />
            </View>
          </>
        ) : null}
      </Card>
      {h.tier === "gold" ? (
        <Card style={{ gap: space.sm }} testID="admin-home-inspection">
          <T v="h3">Inspection</T>
          <T v="small">Entitlement: {h.inspection_entitlement.available} available · {h.inspection_entitlement.consumed} used</T>
          {insp ? (
            <>
              <T>{fmtDate(insp.date)} {insp.slot} · {insp.status}{insp.pro_name ? ` · ${insp.pro_name}` : " · no professional yet"}</T>
              <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
                {(pros.data || []).filter((p: any) => p.status !== "inactive").slice(0, 8).map((p: any) => (
                  <Chip key={p.id} label={p.name} selected={insp.pro_id === p.id} testID={`assign-${p.id}`} onPress={() => call("assign", `inspections/${insp.id}/assign`, { pro_id: p.id }, `Assigned to ${p.name}`)} />
                ))}
              </View>
            </>
          ) : <T v="small" color={colors.muted}>No open inspection. The customer schedules it from My Home.</T>}
          <Button small variant="secondary" title="Authorize an extra inspection" loading={busy === "extra"} onPress={() => call("extra", `households/${id}/extra-inspection`, { reason: reason.trim().length >= 5 ? reason : "Authorized by admin" }, "Extra inspection authorized")} />
        </Card>
      ) : null}
      <Card style={{ gap: space.sm }}>
        <T v="h3">Floor plan</T>
        {h.rooms.some((r: any) => r.pos) ? <View style={{ alignItems: "center" }}><FloorPlan rooms={h.rooms} assets={h.assets} floor={0} size={320} /></View> : <T v="small" color={colors.muted}>No layout drawn yet.</T>}
        <T v="small">{h.rooms.length} rooms · {h.bathrooms.length} bathrooms · {h.kitchens.length} kitchen(s)</T>
      </Card>
      <Card style={{ gap: 4 }}>
        <T v="h3">Assets</T>
        {h.assets.length === 0 ? <T v="small" color={colors.muted}>None recorded.</T> : h.assets.map((a: any) => <T key={a.id} v="small">• {labelOf(ASSET_TYPES, a.category)} {a.brand} · next {a.next_service_on ? fmtDate(a.next_service_on) : "n/a"} {a.maintenance_state === "overdue" ? "(overdue)" : ""}</T>)}
      </Card>
      <Card style={{ gap: space.sm }}>
        <T v="h3">Care plan</T>
        <T v="small" color={colors.muted}>{h.care_plan ? `Version ${h.care_plan.version} · ${h.care_plan.items.length} items` : "Not generated yet."}</T>
        <Button small variant="secondary" title="Regenerate" loading={busy === "plan"} onPress={() => call("plan", `households/${id}/care-plan/generate`, {}, "Plan regenerated")} />
      </Card>
    </View>
  );
}

export function HomesSection({ tick }: P) {
  const { colors } = useTheme();
  const [flt, setFlt] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState("");
  const list = useLoad<any[]>(`/admin/home/households?flt=${flt}&q=${encodeURIComponent(q)}`, [tick, flt, q, open]);
  const [busy, setBusy] = useState(false);
  if (open) return <Detail id={open} onBack={() => setOpen("")} />;
  return (
    <View style={{ gap: space.md }}>
      <Input label="Search" value={q} onChangeText={setQ} placeholder="Name, mobile, society, PIN" testID="admin-homes-search" />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
        {FILTERS.map(([k, l]) => <Chip key={k || "all"} label={l} selected={flt === k} onPress={() => setFlt(k)} testID={`admin-homes-filter-${k || "all"}`} />)}
      </ScrollView>
      <Button small variant="secondary" title="Run reminders & visit proposals now" loading={busy} testID="admin-homes-run"
        onPress={async () => { setBusy(true); try { const r = await api("/admin/home/reminders/run", { method: "POST", body: {} }); toast(`${r.sent} reminder(s), ${r.visits_proposed} visit proposal(s)`); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); } }} />
      {list.error ? <ErrorView message={list.error} onRetry={list.load} /> : !list.data ? <Loading /> : list.data.length === 0 ? (
        <Empty icon="house" title="No homes match" text="Households appear here once a member's home is created." />
      ) : list.data.map((r) => (
        <Card key={r.household_id} testID={`admin-home-row-${r.household_id}`} onPress={() => setOpen(r.household_id)} style={{ gap: 4 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}>
            <T v="h3" style={{ flex: 1 }}>{r.customer || "Customer"} · {r.household}</T>
            <Badge label={r.tier} />
          </View>
          <T v="small" color={colors.muted}>{LIFECYCLE_LABEL[r.lifecycle] || r.lifecycle} · profile {r.score}% · membership {r.membership_status}{r.inspection ? ` · inspection ${r.inspection}` : ""}</T>
        </Card>
      ))}
    </View>
  );
}
