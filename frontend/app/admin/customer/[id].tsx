import React, { useCallback, useState } from "react";
import { Linking, ScrollView, View } from "react-native";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate, fmtSlot, money } from "@/src/api";
import { MembershipActions } from "@/src/admin/sections";
import { HouseholdForm, householdLine } from "@/src/components/Household";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, ErrorView, Header, Input, Loading, PhoneInput, Row, Sheet, T, toast } from "@/src/ui";

export default function AdminCustomer() {
  const { id } = useLocalSearchParams<{ id: string }>();
  return <CustomerDetail id={id} />;
}

/** The customer page body. `embedded` drops the screen header so it can sit in the desktop side panel. */
export function CustomerDetail({ id, embedded }: { id: string; embedded?: boolean }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const [d, setD] = useState<any>(null);
  const [error, setError] = useState("");
  const [edit, setEdit] = useState<any>(null);
  const [hh, setHh] = useState<any>(null);
  const [mOpen, setMOpen] = useState(false);
  const [plans, setPlans] = useState<any[]>([]);
  const [mf, setMf] = useState<{ plan_id?: string; household_id?: string; start_date: string; visits_used: string }>({ start_date: "", visits_used: "0" });
  const [busy, setBusy] = useState(false);
  const [codeInfo, setCodeInfo] = useState<any>(null);

  const load = useCallback(async () => {
    setError("");
    try { setD(await api(`/admin/customers/${id}`)); } catch (e: any) { setError(e.message); }
  }, [id]);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const saveCustomer = async () => {
    setBusy(true);
    try { await api(`/admin/customers/${id}`, { method: "PATCH", body: edit }); toast("Customer updated"); setEdit(null); load(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const setStatus = async (status: string) => {
    try { await api(`/admin/customers/${id}`, { method: "PATCH", body: { name: d.customer.name, mobile: d.customer.mobile, email: d.customer.email, status } }); toast("Status updated"); load(); }
    catch (e: any) { toast(e.message, "error"); }
  };
  const invite = async () => {
    try {
      const r = await api(`/admin/customers/${id}/invite`, { method: "POST" });
      setCodeInfo(r);
      load();
    } catch (e: any) { toast(e.message, "error"); }
  };
  const openMembership = async () => {
    setPlans(await api("/admin/catalog/plans"));
    setMf({ start_date: "", visits_used: "0", household_id: d.households[0]?.id });
    setMOpen(true);
  };
  const createMembership = async () => {
    setBusy(true);
    try {
      await api("/admin/memberships", { body: { user_id: id, household_id: mf.household_id, plan_id: mf.plan_id, start_date: mf.start_date || null, visits_used: Number(mf.visits_used) || 0 } });
      toast("Membership activated"); setMOpen(false); load();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const decide = async (hid: string, decision: string) => {
    try { await api(`/admin/households/${hid}/change/${decision}`, { method: "POST" }); toast(`Change ${decision}d`); load(); } catch (e: any) { toast(e.message, "error"); }
  };

  if (error) return <View style={{ flex: 1, backgroundColor: colors.surface }}>{embedded ? null : <Header title="Customer" />}<ErrorView message={error} onRetry={load} /></View>;
  if (!d) return <View style={{ flex: 1, backgroundColor: colors.surface }}>{embedded ? null : <Header title="Customer" />}<Loading /></View>;
  const c = d.customer;

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      {embedded ? null : <Header title={c.name} subtitle={c.mobile} />}
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        <Card style={{ gap: space.sm }} testID="admin-customer-profile">
          <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T v="h3">Profile</T><Badge status={c.status} testID="admin-customer-status" /></View>
          <Row label="Mobile" value={c.mobile} />
          <Row label="Email" value={c.email || "—"} />
          <Row label="Source" value={c.source} />
          <Row label="Joined" value={fmtDate(c.created_at)} />
          {c.invited_at ? <Row label="Last invited" value={fmtDate(c.invited_at)} /> : null}
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm, marginTop: space.sm }}>
            <Button small variant="secondary" icon="pencil" title="Edit" onPress={() => setEdit({ name: c.name, mobile: c.mobile, email: c.email || "" })} testID="admin-customer-edit-button" />
            <Button small icon="message-circle" title={c.status === "pending_activation" ? "Send activation code" : "Send PIN reset code"} onPress={invite} testID="admin-customer-invite-button" />
            {c.status === "active" ? <Button small variant="danger" title="Deactivate" onPress={() => setStatus("inactive")} testID="admin-customer-deactivate-button" /> : null}
            {c.status === "inactive" ? <Button small variant="secondary" title="Reactivate" onPress={() => setStatus("active")} testID="admin-customer-reactivate-button" /> : null}
          </View>
        </Card>

        <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
          <T v="h2">Households</T>
          <Button small icon="plus" title="Add" onPress={() => setHh({})} testID="admin-household-add-button" />
        </View>
        {d.households.map((h: any) => (
          <Card key={h.id} style={{ gap: 4 }} testID={`admin-household-${h.id}`}>
            <T v="h3">{h.name}</T>
            <T v="small" color={colors.muted}>{householdLine(h)} · {h.bathrooms} bathroom(s)</T>
            {h.access_instructions ? <T v="caption">Access: {h.access_instructions}</T> : null}
            {h.pending_change ? (
              <View style={{ gap: space.sm }}>
                <T v="small" color={colors.warning}>Requested change: {Object.entries(h.pending_change).filter(([k]) => k !== "requested_at").map(([k, v]) => `${k}: ${v}`).join(", ")}</T>
                <View style={{ flexDirection: "row", gap: space.sm }}>
                  <Button small title="Approve" onPress={() => decide(h.id, "approve")} testID={`admin-household-approve-${h.id}`} />
                  <Button small variant="danger" title="Decline" onPress={() => decide(h.id, "decline")} testID={`admin-household-decline-${h.id}`} />
                </View>
              </View>
            ) : null}
            <Button small variant="ghost" title="Edit household" onPress={() => setHh(h)} style={{ alignSelf: "flex-start" }} />
          </Card>
        ))}

        <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
          <T v="h2">Memberships</T>
          <Button small icon="plus" title="Add membership" disabled={!d.households.length} onPress={openMembership} testID="admin-membership-add-button" />
        </View>
        {!d.memberships.length ? <T v="small" color={colors.muted}>No membership.</T> : d.memberships.map((m: any) => (
          <Card key={m.id} style={{ gap: space.sm }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T v="h3">{m.plan_snapshot.name}</T><Badge status={m.status} /></View>
            <T v="small" color={colors.muted}>{fmtDate(m.start_date)} → {fmtDate(m.end_date)} · {m.visits_total} visit(s) total · via {m.source}</T>
            <MembershipActions m={m} onDone={load} />
          </Card>
        ))}

        <T v="h2">Bookings</T>
        {!d.bookings.length ? <T v="small" color={colors.muted}>No bookings yet.</T> : d.bookings.map((b: any) => (
          <Card key={b.id} onPress={() => router.push(`/admin/booking/${b.id}`)} style={{ gap: 2 }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T v="h3">{b.code} · {b.service_name}</T><Badge status={b.status} /></View>
            <T v="small" color={colors.muted}>{fmtDate(b.date)} {fmtSlot(b.slot)} · {money(b.total)}</T>
          </Card>
        ))}

        <T v="h2">Payments</T>
        {!d.payments.length ? <T v="small" color={colors.muted}>No payments.</T> : d.payments.map((p: any) => (
          <Card key={p.id} style={{ gap: 2 }}>
            <Row label={p.description} value={money(p.amount)} />
            <T v="caption" color={colors.muted}>{p.status} · {p.razorpay_payment_id || p.razorpay_order_id || ""} · {fmtDate(p.created_at)}</T>
          </Card>
        ))}
      </ScrollView>

      <Sheet visible={!!codeInfo} onClose={() => setCodeInfo(null)} title="Access code ready" testID="admin-code-sheet">
        <T v="display" testID="admin-access-code" style={{ letterSpacing: 6 }}>{codeInfo?.code}</T>
        <T v="small" color={colors.muted}>{codeInfo?.message}</T>
        <Button icon="message-circle" title="Send on WhatsApp" onPress={() => Linking.openURL(codeInfo.whatsapp_url)} testID="admin-code-whatsapp-button" />
        <Button variant="secondary" title="Send by SMS" onPress={() => Linking.openURL(codeInfo.sms_url)} testID="admin-code-sms-button" />
      </Sheet>
      <Sheet visible={!!edit} onClose={() => setEdit(null)} title="Edit customer" testID="admin-customer-edit-sheet">
        {edit ? (
          <>
            <Input label="Full name" value={edit.name} onChangeText={(v) => setEdit({ ...edit, name: v })} testID="admin-edit-name-input" />
            <PhoneInput value={edit.mobile} onChangeText={(v) => setEdit({ ...edit, mobile: v })} />
            <Input label="Email" value={edit.email} onChangeText={(v) => setEdit({ ...edit, email: v })} autoCapitalize="none" />
            <Button title="Save" loading={busy} onPress={saveCustomer} testID="admin-edit-save-button" />
          </>
        ) : null}
      </Sheet>
      <Sheet visible={!!hh} onClose={() => setHh(null)} title={hh?.id ? "Edit household" : "Add household"} testID="admin-household-sheet">
        <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled">
          {hh ? <HouseholdForm initial={hh} adminUserId={id} onSaved={() => { setHh(null); load(); }} /> : null}
        </KeyboardAwareScrollView>
      </Sheet>
      <Sheet visible={mOpen} onClose={() => setMOpen(false)} title="Activate membership" testID="admin-membership-sheet">
        <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled" contentContainerStyle={{ gap: space.md }}>
        <T v="label">Plan</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
          {plans.map((p) => <Chip key={p.id} label={p.name} selected={mf.plan_id === p.id} onPress={() => setMf({ ...mf, plan_id: p.id })} testID={`admin-membership-plan-${p.id}`} />)}
        </View>
        <T v="label">Household</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
          {d.households.map((h: any) => <Chip key={h.id} label={`${h.name} · ${h.flat}`} selected={mf.household_id === h.id} onPress={() => setMf({ ...mf, household_id: h.id })} />)}
        </View>
        <Input label="Start date (YYYY-MM-DD, blank = today)" value={mf.start_date} onChangeText={(v) => setMf({ ...mf, start_date: v })} testID="admin-membership-start-input" />
        <Input label="Visits already used this period" value={mf.visits_used} onChangeText={(v) => setMf({ ...mf, visits_used: v })} keyboardType="number-pad" />
        <Button title="Activate" disabled={!mf.plan_id || !mf.household_id} loading={busy} onPress={createMembership} testID="admin-membership-save-button" />
        </KeyboardAwareScrollView>
      </Sheet>
    </View>
  );
}
