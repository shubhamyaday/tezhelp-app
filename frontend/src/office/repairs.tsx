import React, { useState } from "react";
import { ScrollView, View } from "react-native";
import { Image } from "expo-image";

import { api, fileUrl } from "@/src/api";
import { useLoad } from "@/src/admin/useLoad";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Input, Loading, Sheet, T, toast } from "@/src/ui";
import { postForm, takePhoto, Photo } from "@/src/utils/formPost";

const CATS = ["plumbing", "electrical", "carpentry", "ac", "cleaning", "pest", "other"];
const cap = (s: string) => (s === "ac" ? "AC" : s.charAt(0).toUpperCase() + s.slice(1));
const STATUS: Record<string, string> = { open: "Open", assigned: "Assigned", in_progress: "In progress", resolved: "Fixed, to close", closed: "Closed", cancelled: "Cancelled" };
const when = (iso?: string) => (iso ? new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "");

function NewRepair({ sites, onClose, onDone }: { sites: any[]; onClose: () => void; onDone: () => void }) {
  const { colors } = useTheme();
  const [sid, setSid] = useState(sites.length === 1 ? sites[0].id : "");
  const [title, setTitle] = useState("");
  const [desc, setDesc] = useState("");
  const [cat, setCat] = useState("other");
  const [urgent, setUrgent] = useState(false);
  const [photo, setPhoto] = useState<Photo | null>(null);
  const [busy, setBusy] = useState(false);
  const snap = async () => { const r = await takePhoto(); if (r.photo) setPhoto(r.photo); else if (r.denied) toast("Camera access is blocked in settings.", "error"); };
  const send = async () => {
    setBusy(true);
    try { await postForm("/office/tickets", { site_id: sid, title, description: desc, category: cat, priority: urgent ? "urgent" : "normal" }, photo); toast("Reported. Fix it yourself or ask TezHelp."); onDone(); onClose(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      <View style={{ gap: 6 }}><T v="label">Which site?</T>{sites.length ? <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{sites.map((s) => <Chip key={s.id} label={s.name} selected={sid === s.id} onPress={() => setSid(s.id)} />)}</View> : <T color={colors.muted}>Add a site under Team first.</T>}</View>
      <Input label="What is wrong? *" value={title} onChangeText={setTitle} placeholder="e.g. Pantry tap leaking" testID="orepair-title" />
      <Input label="Details" value={desc} onChangeText={setDesc} multiline />
      <View style={{ gap: 6 }}><T v="label">Type</T><View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{CATS.map((c) => <Chip key={c} label={cap(c)} selected={cat === c} onPress={() => setCat(c)} />)}</View></View>
      <Chip label={urgent ? "Urgent" : "Mark as urgent"} selected={urgent} onPress={() => setUrgent(!urgent)} />
      <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
        <Button small variant="light" icon="camera" title={photo ? "Retake photo" : "Add a photo"} onPress={snap} />
        {photo ? <Image source={{ uri: photo.uri }} style={{ width: 44, height: 44, borderRadius: 8 }} contentFit="cover" /> : null}
      </View>
      <Button title="Send request" loading={busy} disabled={!sid || title.trim().length < 3} onPress={send} testID="orepair-send" />
    </ScrollView>
  );
}

function Actions({ t, staff, reload }: { t: any; staff: any[]; reload: () => void }) {
  const [note, setNote] = useState("");
  const [fix, setFix] = useState(false);
  const [pick, setPick] = useState(false);
  const [busy, setBusy] = useState(false);
  const run = async (path: string, body: any, ok: string) => { setBusy(true); try { await api(path, { body }); toast(ok); setFix(false); setPick(false); reload(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); } };
  if (t.handler === "tezhelp") return <T v="caption" color="#5A6A62">{["closed", "cancelled"].includes(t.status) ? "" : "TezHelp is handling this one."}</T>;
  if (["closed", "cancelled"].includes(t.status)) return null;
  if (t.status === "resolved") return <View style={{ flexDirection: "row", gap: space.sm }}><Button small title="Looks good, close it" loading={busy} onPress={() => run(`/office/tickets/${t.id}/close`, {}, "Closed")} /><Button small variant="light" title="Ask TezHelp instead" onPress={() => run(`/office/tickets/${t.id}/ask-tezhelp`, {}, "TezHelp has been asked")} /></View>;
  const techs = staff.filter((p) => p.status === "active" && p.kind === "technician");
  return (
    <View style={{ gap: space.sm }}>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Button small variant="light" title="I fixed it" onPress={() => setFix(!fix)} testID={`orepair-fix-${t.id}`} />
        {techs.length ? <Button small variant="light" title="Give to my technician" onPress={() => setPick(!pick)} /> : null}
        <Button small title="Ask TezHelp to fix" loading={busy} onPress={() => run(`/office/tickets/${t.id}/ask-tezhelp`, {}, "TezHelp has been asked. We respond within 4 hours.")} testID={`orepair-ask-${t.id}`} />
      </View>
      {fix ? <View style={{ gap: space.sm }}><Input label="What was done?" value={note} onChangeText={setNote} /><Button small title="Mark as fixed" disabled={note.trim().length < 3} loading={busy} onPress={() => run(`/office/tickets/${t.id}/fix`, { note }, "Marked as fixed")} /></View> : null}
      {pick ? <View style={{ flexDirection: "row", gap: space.xs, flexWrap: "wrap" }}>{techs.map((p) => <Chip key={p.id} label={p.name} selected={t.assigned_to === p.id} onPress={() => run(`/office/tickets/${t.id}/assign`, { partner_id: p.id }, `Given to ${p.name}`)} />)}</View> : null}
    </View>
  );
}

export function RepairsTab({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const [group, setGroup] = useState<"active" | "done">("active");
  const q = useLoad<any[]>(`/office/tickets?group=${group}`, [group, tick]);
  const me = useLoad<any>("/office/me", [tick]);
  const [add, setAdd] = useState(false);
  const cancel = async (id: string) => { try { await api(`/office/tickets/${id}/cancel`, { body: {} }); toast("Cancelled"); q.load(); } catch (e: any) { toast(e.message, "error"); } };
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
        <Chip label="Open" selected={group === "active"} onPress={() => setGroup("active")} />
        <Chip label="Done" selected={group === "done"} onPress={() => setGroup("done")} />
        <View style={{ flex: 1 }} />
        <Button small icon="plus" title="Report a problem" onPress={() => setAdd(true)} testID="orepair-new" />
      </View>
      {q.error ? <ErrorView message={q.error} onRetry={q.load} /> : !q.data ? <Loading /> : !q.data.length ? <Empty icon="tool" title={group === "active" ? "Nothing open" : "Nothing here yet"} text="Report a leak, a broken light or an AC fault. You can fix it yourself, or ask TezHelp, who respond within 4 hours." /> : q.data.map((t) => (
        <Card key={t.id} style={{ gap: 4 }} testID={`orepair-${t.id}`}>
          <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
            <T v="h3" style={{ flex: 1 }}>{t.title}</T>{t.priority === "urgent" ? <Badge label="Urgent" /> : null}<Badge label={STATUS[t.status] || t.status} />
          </View>
          <T v="small" color={colors.muted}>{t.ticket_no} · {t.site_name} · {cap(t.category)} · {when(t.created_at)}</T>
          {t.description ? <T>{t.description}</T> : null}
          {t.assigned_name ? <T v="small" color={colors.muted}>Technician: {t.assigned_name}</T> : null}
          {t.resolution ? <T v="small">Fixed: {t.resolution}</T> : null}
          <View style={{ flexDirection: "row", gap: space.xs }}>{(t.photos || []).filter((p: any) => p.url).map((p: any, i: number) => <Image key={i} source={{ uri: fileUrl(p.url) }} style={{ width: 56, height: 56, borderRadius: 10 }} contentFit="cover" />)}</View>
          <Actions t={t} staff={me.data?.staff || []} reload={q.load} />
          {t.status === "open" && t.handler !== "tezhelp" ? <View style={{ flexDirection: "row" }}><Button small variant="ghost" title="Cancel" onPress={() => cancel(t.id)} /></View> : null}
        </Card>
      ))}
      <Sheet visible={add} onClose={() => setAdd(false)} title="Report a problem">{add ? <NewRepair sites={(me.data?.sites || []).filter((s: any) => s.status === "active")} onClose={() => setAdd(false)} onDone={q.load} /> : null}</Sheet>
    </View>
  );
}
