import React, { useCallback, useState } from "react";
import { RefreshControl, ScrollView, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate, fmtSlot } from "@/src/api";
import { FloorPlan } from "@/src/components/FloorPlan";
import { ASSET_TYPES, LIFECYCLE_LABEL, Room, ROOM_TYPES, labelOf } from "@/src/home/types";
import { useTabBarSpace } from "@/src/navigation";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Header, Loading, Section, T, toast } from "@/src/ui";

export default function MyHome() {
  const { colors } = useTheme();
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const tab = useTabBarSpace();
  const [d, setD] = useState<any>(null);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [sel, setSel] = useState<Room | null>(null);
  const [floor, setFloor] = useState(0);
  const [hl, setHl] = useState<"bathroom" | "kitchen" | "assets" | null>(null);
  const [w, setW] = useState(340);
  const [slots, setSlots] = useState<any[] | null>(null);
  const [series, setSeries] = useState<any[]>([]);
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    try { setD(await api("/home/overview")); setSeries(await api("/bookings/series").catch(() => [])); setError(""); } catch (e: any) { setError(e.message); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  if (error) return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="My Home" />
      {error === "No household yet" ? <Empty icon="house" title="Your home isn't set up yet" text="Join a membership and we'll build your home profile together." action={<Button title="See memberships" onPress={() => router.push("/(tabs)/membership")} testID="myhome-join" />} /> : <ErrorView message={error} onRetry={load} />}
    </View>
  );
  if (!d) return <Loading />;
  const hid = d.household.id;
  const m = d.membership;
  const insp = d.inspection;
  const ent = d.inspection_entitlement;
  const rooms: Room[] = d.rooms;
  const floors = Math.max(1, ...rooms.map((r) => (r.floor || 0) + 1));
  const act = async (key: string, path: string, body?: any, ok?: string) => {
    setBusy(key);
    try { await api(path, { body, method: "POST" }); if (ok) toast(ok); setSlots(null); await load(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const openSlots = async () => { try { setSlots(await api("/home/inspection/slots")); } catch (e: any) { toast(e.message, "error"); } };
  const roomAssets = sel ? d.assets.filter((a: any) => a.room_id === sel.id) : [];
  const bath = sel?.type === "bathroom" ? d.bathrooms.find((b: any) => b.room_id === sel.id) : null;
  const kit = sel?.type === "kitchen" ? d.kitchens.find((k: any) => k.room_id === sel.id) : null;
  const sorted = [...d.assets].filter((a: any) => a.next_service_on).sort((a: any, b: any) => a.next_service_on.localeCompare(b.next_service_on));

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="My Home" subtitle={d.household.name || "Your home"} />
      <ScrollView testID="myhome-scroll" refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.brandPrimary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
        contentContainerStyle={{ padding: space.lg, gap: space.xl, paddingBottom: tab + insets.bottom + space.xl }}>
        <Card tone="sage" style={{ gap: space.sm, overflow: "hidden", ...(d.tier === "gold" ? { borderWidth: 2, borderColor: colors.warning, backgroundColor: colors.warningSoft } : {}) }} testID="myhome-summary">
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.sm }}>
            <T v="h2" style={{ flex: 1, flexShrink: 1 }} color={d.tier === "gold" ? colors.warning : undefined}>{d.tier === "gold" ? "★ " : ""}{m?.plan_name || "No active membership"}</T>
            <Badge label={LIFECYCLE_LABEL[d.lifecycle] || d.lifecycle} testID="myhome-lifecycle" />
          </View>
          {m ? <T v="small" color={colors.muted}>Renews {fmtDate(m.end_date)} · {m.visits_remaining ?? 0} included visit(s) left</T> : null}
          <View style={{ height: 8, borderRadius: 4, backgroundColor: colors.surface, overflow: "hidden" }}><View style={{ width: `${d.score}%`, height: 8, backgroundColor: colors.brandPrimary }} /></View>
          <T v="small">Home profile {d.score}% complete{d.score < 100 ? ". You can keep using TezHelp while you finish it." : ""}</T>
          <Button small title={d.score < 100 ? "Continue setup" : "Edit my home"} onPress={() => router.push("/home-setup")} testID="myhome-setup" />
        </Card>

        {d.tier === "gold" ? (
          <Card style={{ gap: space.sm }} testID="myhome-inspection">
            <T v="h3">Your home inspection</T>
            <T v="small" color={colors.muted}>Let a TezHelp Home Specialist understand your home and build your personalised home care plan.</T>
            {insp?.status === "completed" ? <T color={colors.success}>✓ Completed {fmtDate(insp.completed_at?.slice(0, 10))}. Your care plan is below.</T>
              : insp ? (
                <>
                  <T>{fmtDate(insp.date)} · {fmtSlot(insp.slot)}{insp.pro_name ? ` · ${insp.pro_name}` : ""}</T>
                  <Badge label={insp.status === "in_progress" ? "In progress" : "Scheduled"} />
                  {insp.status === "scheduled" ? <View style={{ flexDirection: "row", gap: space.sm }}>
                    <Button small variant="secondary" title="Reschedule" onPress={openSlots} testID="insp-reschedule" />
                    <Button small variant="ghost" title="Cancel" loading={busy === "cancel"} onPress={() => act("cancel", `/home/${hid}/inspection/${insp.id}/cancel`, undefined, "Inspection cancelled. Your included inspection is kept.")} />
                  </View> : null}
                </>
              ) : ent.available > 0 ? <Button title="Choose a date & time" onPress={openSlots} testID="insp-choose" /> : <T v="small">No inspection is available. Ask Tez or contact support to arrange an additional one.</T>}
            {slots ? (
              <View style={{ gap: space.sm }} testID="insp-slots">
                {slots.length === 0 ? <T v="small">No times are open right now. Please check again soon.</T> : slots.slice(0, 7).map((s) => (
                  <View key={s.date} style={{ gap: space.xs }}>
                    <T v="label">{fmtDate(s.date)}</T>
                    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                      {s.slots.map((t: any) => <Chip key={t.time} label={fmtSlot(t.time)} testID={`insp-slot-${s.date}-${t.time}`} onPress={() => act("slot", insp ? `/home/${hid}/inspection/${insp.id}/reschedule` : `/home/${hid}/inspection`, { date: s.date, slot: t.time }, "Inspection booked")} />)}
                    </View>
                  </View>
                ))}
              </View>
            ) : null}
          </Card>
        ) : null}

        <Card tone="sage" style={{ gap: space.xs }} testID="home-customise-card">
          <T v="h3">Match your plan to your home</T>
          <T v="small" color={colors.muted}>See what your membership covers against your bathrooms and kitchens, add units or change how often. Changes apply from your next renewal, or add them now.</T>
          <Button small title="Customise my plan" onPress={() => router.push("/customize-plan" as any)} testID="home-customise-button" />
        </Card>

        {d.visit_tasks.length ? (
          <Section title="Next steps">
            {d.visit_tasks.map((t: any) => (
              <Card key={t.id} style={{ gap: space.xs }} testID={`task-${t.id}`}>
                <T v="h3">{t.title}</T>
                <T v="small" color={colors.muted}>{t.status === "proposed" ? `Proposed: ${fmtDate(t.date)} at ${fmtSlot(t.slot)}. Nothing is booked until you confirm.` : t.status === "needs_scheduling" ? "We're finding a time that works for you." : "You asked us to plan this. Nothing has been booked or charged."}</T>
                {t.book_link && t.status !== "needs_scheduling" ? <Button small title={t.status === "proposed" ? "Review & book" : "Book now"} onPress={() => router.push(t.book_link)} /> : null}
                <Button small variant="ghost" title="Not now" onPress={() => act(`x${t.id}`, `/home/${hid}/tasks/${t.id}/dismiss`)} />
              </Card>
            ))}
          </Section>
        ) : null}

        {series.length ? (
          <Section title="Repeating visits">
            {series.map((r) => (
              <Card key={r.id} style={{ gap: space.xs }} testID={`series-${r.id}`}>
                <T v="h3">{r.service_name}</T>
                <T v="small" color={colors.muted}>{r.frequency === "weekly" ? "Every week" : "Every 2 weeks"} · we suggest each next visit a few days ahead</T>
                <Button small variant="ghost" title="Stop repeating" onPress={() => act(`s${r.id}`, `/bookings/series/${r.id}/stop`, undefined, "Repeat stopped")} testID={`series-stop-${r.id}`} />
              </Card>
            ))}
          </Section>
        ) : null}

        <Section title="Your home">
          {rooms.some((r) => r.pos) ? (
            <View style={{ gap: space.sm }} onLayout={(e) => setW(Math.min(e.nativeEvent.layout.width, 520))}>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                <Chip label="Bathrooms" selected={hl === "bathroom"} onPress={() => setHl(hl === "bathroom" ? null : "bathroom")} testID="hl-bath" />
                <Chip label="Kitchen" selected={hl === "kitchen"} onPress={() => setHl(hl === "kitchen" ? null : "kitchen")} testID="hl-kitchen" />
                <Chip label="Assets" selected={hl === "assets"} onPress={() => setHl(hl === "assets" ? null : "assets")} testID="hl-assets" />
                {floors > 1 ? Array.from({ length: floors }).map((_, i) => <Chip key={i} label={i === 0 ? "Ground" : `Floor ${i}`} selected={floor === i} onPress={() => { setFloor(i); setSel(null); }} />) : null}
              </View>
              <View style={{ alignItems: "center" }}><FloorPlan rooms={rooms} assets={d.assets} floor={floor} selectedId={sel?.id} onSelect={setSel} size={w} highlight={hl} /></View>
              <T v="caption" color={colors.muted}>An interactive floor plan of your home. Tap a room. A yellow dot means an asset there needs care.</T>
            </View>
          ) : <Empty icon="layout-grid" title="Draw your floor plan" text="Add your rooms to see an interactive map of your home." action={<Button title="Add rooms" onPress={() => router.push("/home-setup?step=layout")} />} />}
          {sel ? (
            <Card style={{ gap: space.xs }} testID="room-panel">
              <T v="h3">{sel.name} <T v="small">· {labelOf(ROOM_TYPES, sel.type)}{sel.size_sqft ? ` · ${sel.size_sqft} sq ft` : ""}</T></T>
              {bath ? <T v="small">Condition: {bath.condition || "not recorded"} · Tiles: {bath.tiles || "n/a"} · Stains: {bath.water_stains || "n/a"}</T> : null}
              {kit ? <T v="small">Condition: {kit.condition || "not recorded"} · Stove: {kit.stove || "n/a"} · Chimney: {kit.chimney || "n/a"}</T> : null}
              {sel.notes ? <T v="small">{sel.notes}</T> : null}
              {roomAssets.map((a: any) => <T key={a.id} v="small">• {labelOf(ASSET_TYPES, a.category)} {a.brand} {a.maintenance_state === "overdue" ? "(service overdue)" : a.maintenance_state === "soon" ? "(due soon)" : ""}</T>)}
              {!roomAssets.length && !bath && !kit ? <T v="small" color={colors.muted}>Nothing recorded for this room yet.</T> : null}
              {sel.type === "bathroom" ? <Button small title="Book bathroom care" onPress={() => router.push("/(tabs)/book")} /> : null}
            </Card>
          ) : null}
        </Section>

        <Section title="Home care calendar">
          {sorted.length === 0 ? <Card><T v="small" color={colors.muted}>Add your appliances and when they were last serviced, and we&apos;ll keep the calendar for you.</T><Button small variant="secondary" title="Add appliances" onPress={() => router.push("/home-setup?step=assets")} /></Card> : sorted.map((a: any) => (
            <Card key={a.id} style={{ gap: 2 }} testID={`cal-${a.id}`}>
              <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}>
                <T v="h3" style={{ flex: 1 }}>{labelOf(ASSET_TYPES, a.category)}{a.brand ? ` · ${a.brand}` : ""}</T>
                {a.maintenance_state === "overdue" ? <Badge label="Overdue" /> : a.maintenance_state === "soon" ? <Badge label="Due soon" /> : null}
              </View>
              <T v="small" color={colors.muted}>Suggested service: {fmtDate(a.next_service_on)}</T>
            </Card>
          ))}
        </Section>

        {d.care_plan ? (
          <Section title="Home care plan" action={<Button small variant="ghost" title="View all" onPress={() => router.push("/home-setup?step=care_plan")} />}>
            {d.care_plan.items.slice(0, 4).map((it: any, i: number) => <Card key={i}><T v="h3">{it.title}</T>{it.detail ? <T v="small" color={colors.muted}>{it.detail}</T> : null}</Card>)}
          </Section>
        ) : null}

        <Section title="Readiness">
          <Card style={{ gap: 4 }}>
            {d.readiness.items.map((i: any) => <T key={i.key} v="small" color={i.ok ? colors.success : colors.muted}>{i.ok ? "✓" : "○"} {i.label}</T>)}
          </Card>
        </Section>

        <Section title="Upcoming & history">
          {d.upcoming.length === 0 && d.service_history.length === 0 ? <Card><T v="small" color={colors.muted}>No visits yet.</T></Card> : null}
          {d.upcoming.map((b: any) => <Card key={b.id} onPress={() => router.push(`/bookings/${b.id}`)}><T v="h3">{b.service_name}</T><T v="small" color={colors.muted}>{fmtDate(b.date)} · {fmtSlot(b.slot)}</T></Card>)}
          {d.service_history.slice(0, 3).map((b: any) => <Card key={b.id} onPress={() => router.push(`/bookings/${b.id}`)}><T v="h3">{b.service_name}</T><T v="small" color={colors.muted}>Completed {fmtDate(b.date)}</T></Card>)}
        </Section>

        <View style={{ flexDirection: "row", gap: space.sm }}>
          <Button style={{ flex: 1 }} title="Book a service" onPress={() => router.push("/(tabs)/book")} testID="myhome-book" />
          <Button style={{ flex: 1 }} variant="secondary" title="Ask Tez" onPress={() => router.push("/tez")} testID="myhome-desk" />
        </View>
      </ScrollView>
    </View>
  );
}
