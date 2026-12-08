import React, { useState } from "react";
import { ScrollView, View } from "react-native";
import { Image } from "expo-image";

import { api, fileUrl } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Input, Loading, Sheet, T, toast } from "@/src/ui";
import { useLoad } from "./sections";

type P = { tick: number; go: (s: string) => void };
const CATS = ["plumbing", "electrical", "carpentry", "ac", "cleaning", "pest", "other"];
const cap = (s: string) => (s === "ac" ? "AC" : s.charAt(0).toUpperCase() + s.slice(1));
const STATUS: Record<string, string> = { open: "Open", assigned: "Assigned", in_progress: "In progress", resolved: "Fixed, to review", closed: "Closed", cancelled: "Cancelled" };
const when = (iso?: string) => (iso ? new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "");

function NewTicket({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { colors } = useTheme();
  const clients = useLoad<any[]>("/admin/b2b/clients", []);
  const staff = useLoad<any[]>("/admin/b2b/staff", []);
  const [cid, setCid] = useState("");
  const sites = useLoad<any>(cid ? `/admin/b2b/clients/${cid}` : "/admin/b2b/clients", [cid]);
  const [sid, setSid] = useState("");
  const [title, setTitle] = useState("");
  const [desc, setDesc] = useState("");
  const [cat, setCat] = useState("other");
  const [urgent, setUrgent] = useState(false);
  const [by, setBy] = useState("");
  const [assign, setAssign] = useState("");
  const [busy, setBusy] = useState(false);
  const siteList: any[] = cid && sites.data && !Array.isArray(sites.data) ? sites.data.sites || [] : [];
  const send = async () => {
    if (!cid || !sid) return toast("Pick the client and the site.", "error");
    setBusy(true);
    try {
      await api("/admin/b2b/tickets", { body: { client_id: cid, site_id: sid, title, description: desc, category: cat, priority: urgent ? "urgent" : "normal", reported_by: by, assign_to: assign || null } });
      toast("Ticket created"); onDone(); onClose();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      <View style={{ gap: 6 }}><T v="label">Client</T>
        {clients.error ? <ErrorView message={clients.error} onRetry={clients.load} /> : !clients.data ? <Loading /> : <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{clients.data.map((c) => <Chip key={c.id} label={c.name} selected={cid === c.id} onPress={() => { setCid(c.id); setSid(""); }} />)}</View>}
      </View>
      {cid ? <View style={{ gap: 6 }}><T v="label">Site</T>{siteList.length ? <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{siteList.map((s) => <Chip key={s.id} label={s.name} selected={sid === s.id} onPress={() => setSid(s.id)} />)}</View> : <T color={colors.muted}>This client has no sites yet.</T>}</View> : null}
      <Input label="What is wrong? *" value={title} onChangeText={setTitle} placeholder="e.g. Pantry tap leaking" testID="ticket-title" />
      <Input label="Details" value={desc} onChangeText={setDesc} multiline />
      <Input label="Reported by (at the client)" value={by} onChangeText={setBy} />
      <View style={{ gap: 6 }}><T v="label">Type</T><View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{CATS.map((c) => <Chip key={c} label={cap(c)} selected={cat === c} onPress={() => setCat(c)} />)}</View></View>
      <Chip label={urgent ? "Urgent" : "Mark as urgent"} selected={urgent} onPress={() => setUrgent(!urgent)} />
      <View style={{ gap: 6 }}><T v="label">Send to (optional)</T>{staff.data ? <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{staff.data.map((p) => <Chip key={p.id} label={p.name} selected={assign === p.id} onPress={() => setAssign(assign === p.id ? "" : p.id)} />)}</View> : <Loading />}</View>
      <Button title="Create ticket" loading={busy} onPress={send} testID="ticket-create" />
    </ScrollView>
  );
}

function Detail({ id, onClose, onDone }: { id: string; onClose: () => void; onDone: () => void }) {
  const { colors } = useTheme();
  const q = useLoad<any>(`/admin/b2b/tickets/${id}`, [id]);
  const staff = useLoad<any[]>("/admin/b2b/staff", []);
  const [note, setNote] = useState("");
  const [cost, setCost] = useState<string | null>(null);
  const [bill, setBill] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  const t = q.data;
  const patch = async (body: any, msg: string) => {
    setBusy(true);
    try { await api(`/admin/b2b/tickets/${id}`, { method: "PATCH", body }); toast(msg); setNote(""); await q.load(); onDone(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const live = ["open", "assigned", "in_progress"].includes(t.status);
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Badge label={STATUS[t.status] || t.status} />{t.priority === "urgent" ? <Badge label="Urgent" /> : null}{t.overdue ? <Badge label="Over 4 hours" /> : null}
      </View>
      <T v="h2">{t.title}</T>
      <T color={colors.muted}>{t.ticket_no} · {t.client_name} · {t.site_name} · {cap(t.category)}</T>
      {t.description ? <T>{t.description}</T> : null}
      {t.reported_by ? <T v="caption" color={colors.muted}>Reported by {typeof t.reported_by === "string" ? t.reported_by : t.raised_by?.name}</T> : null}
      {t.assigned_name ? <T>Assigned to <T weight="bold">{t.assigned_name}</T></T> : null}
      {(t.photos || []).length ? <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{t.photos.map((p: any, i: number) => <View key={i}><Image source={{ uri: fileUrl(p.url) }} style={{ width: 96, height: 96, borderRadius: 10 }} contentFit="cover" /><T v="caption" color={colors.muted}>{p.kind === "after" ? "After" : "Before"}</T></View>)}</View> : null}

      {live ? (
        <Card style={{ gap: space.sm }}>
          <T v="label">{t.assigned_to ? "Reassign" : "Assign to"}</T>
          {staff.data ? <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{staff.data.map((p) => <Chip key={p.id} label={p.name} selected={t.assigned_to === p.id} onPress={() => patch({ assign_to: p.id }, `Sent to ${p.name}`)} testID={`assign-${p.id}`} />)}</View> : <Loading />}
          <Chip label={t.priority === "urgent" ? "Urgent (tap to make normal)" : "Make urgent"} selected={t.priority === "urgent"} onPress={() => patch({ priority: t.priority === "urgent" ? "normal" : "urgent" }, "Updated")} />
        </Card>
      ) : null}

      <Card style={{ gap: space.sm }}>
        <T v="label">Cost and billing</T>
        <Input label="Cost to us, before GST (₹)" value={cost ?? String(t.cost || "")} onChangeText={setCost} keyboardType="numeric" />
        <Chip label={(bill ?? t.billable) ? "Bill this to the client" : "Not billed (covered by plan)"} selected={bill ?? t.billable} onPress={() => setBill(!(bill ?? t.billable))} />
        <Button small variant="light" title="Save" loading={busy} onPress={() => patch({ cost: Number(cost ?? t.cost ?? 0) || 0, billable: bill ?? t.billable }, "Saved")} />
      </Card>

      <Card style={{ gap: space.sm }}>
        <T v="label">Move this ticket</T>
        <Input label="Note (needed to reopen or cancel)" value={note} onChangeText={setNote} />
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
          {t.status === "resolved" ? <Button small title="Close ticket" loading={busy} onPress={() => patch({ status: "closed", note }, "Closed")} testID="ticket-close" /> : null}
          {["resolved", "closed"].includes(t.status) ? <Button small variant="outline" title="Reopen" onPress={() => patch({ status: "open", note }, "Reopened")} /> : null}
          {live ? <Button small variant="danger" title="Cancel ticket" onPress={() => patch({ status: "cancelled", note }, "Cancelled")} /> : null}
        </View>
      </Card>

      {t.resolution ? <Card tone="sage"><T v="label">Fix note</T><T>{t.resolution}</T></Card> : null}
      <View style={{ gap: 4 }}><T v="label">History</T>{(t.history || []).map((h: any, i: number) => <T key={i} v="caption" color={colors.muted}>{when(h.at)} · {h.by}: {h.event}</T>)}</View>
    </ScrollView>
  );
}

export function TicketsSection({ tick }: P) {
  const { colors } = useTheme();
  const [group, setGroup] = useState<"active" | "done">("active");
  const [open, setOpen] = useState("");
  const [add, setAdd] = useState(false);
  const q = useLoad<any>(`/admin/b2b/tickets?group=${group}`, [group, tick]);
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  const c = q.data.counts;
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm, alignItems: "center" }}>
        <Chip label={`Active · ${c.active}`} selected={group === "active"} onPress={() => setGroup("active")} testID="tix-active" />
        <Chip label={`Done · ${c.done}`} selected={group === "done"} onPress={() => setGroup("done")} testID="tix-done" />
        {c.overdue ? <Badge label={`${c.overdue} waiting over 4 hours`} /> : null}
        <View style={{ flex: 1 }} />
        <Button small icon="plus" title="New ticket" onPress={() => setAdd(true)} testID="tix-new" />
      </View>
      {!q.data.tickets.length ? <Empty icon="wrench" title={group === "active" ? "No open repairs" : "Nothing closed yet"} text="Tickets raised by clients or your staff show up here. You can also log one yourself." /> : q.data.tickets.map((t: any) => (
        <Card key={t.id} onPress={() => setOpen(t.id)} style={{ gap: 4 }} testID={`tix-${t.id}`}>
          <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
            <T v="h3" style={{ flex: 1 }}>{t.title}</T>
            {t.priority === "urgent" ? <Badge label="Urgent" /> : null}
            {t.overdue ? <Badge label="Over 4h" /> : null}
          </View>
          <T v="caption" color={colors.muted}>{t.ticket_no} · {t.client_name} · {t.site_name} · {cap(t.category)}</T>
          <T v="caption" color={colors.muted}>{STATUS[t.status]}{t.assigned_name ? ` · ${t.assigned_name}` : ""} · {when(t.created_at)}</T>
        </Card>
      ))}
      <Sheet visible={add} onClose={() => setAdd(false)} title="New ticket"><NewTicket onClose={() => setAdd(false)} onDone={q.load} /></Sheet>
      <Sheet visible={!!open} onClose={() => setOpen("")} title="Repair ticket">{open ? <Detail id={open} onClose={() => setOpen("")} onDone={q.load} /> : null}</Sheet>
    </View>
  );
}
