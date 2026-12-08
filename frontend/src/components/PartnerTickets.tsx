import React, { useState } from "react";
import { Linking, ScrollView, View } from "react-native";
import { Image } from "expo-image";

import { fileUrl } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { postForm, takePhoto, type Photo } from "@/src/utils/formPost";
import { Badge, Button, Card, Chip, Input, Section, Sheet, T, toast } from "@/src/ui";

const CATS = ["plumbing", "electrical", "carpentry", "ac", "cleaning", "pest", "other"];
const LABEL: Record<string, string> = { open: "Waiting", assigned: "Assigned to you", in_progress: "In progress", resolved: "Fixed" };
const cap = (s: string) => (s === "ac" ? "AC" : s.charAt(0).toUpperCase() + s.slice(1));

function PhotoPick({ photo, onPick, label }: { photo: Photo | null; onPick: (p: Photo) => void; label: string }) {
  return (
    <View style={{ gap: space.sm }}>
      {photo ? <Image source={{ uri: photo.uri }} style={{ width: 120, height: 120, borderRadius: 12 }} contentFit="cover" /> : null}
      <Button small variant="light" icon="camera" title={photo ? "Retake photo" : label} onPress={async () => { const r = await takePhoto(); if (r.denied) toast("Allow camera access in Settings.", "error"); else if (r.photo) onPick(r.photo); }} />
    </View>
  );
}

function ReportSheet({ sites, onClose, onDone }: { sites: any[]; onClose: () => void; onDone: () => void }) {
  const [site, setSite] = useState(sites[0]?.id || "");
  const [cat, setCat] = useState("other");
  const [title, setTitle] = useState("");
  const [desc, setDesc] = useState("");
  const [urgent, setUrgent] = useState(false);
  const [photo, setPhoto] = useState<Photo | null>(null);
  const [busy, setBusy] = useState(false);
  const send = async () => {
    if (title.trim().length < 3) return toast("Add a short title, like 'Tap leaking in pantry'.", "error");
    setBusy(true);
    try {
      await postForm("/partner/tickets", { site_id: site, title, description: desc, category: cat, priority: urgent ? "urgent" : "normal" }, photo);
      toast("Reported. The office has been told.");
      onDone(); onClose();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      {sites.length > 1 ? (
        <View style={{ gap: 6 }}><T v="label">Which office?</T><View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{sites.map((s) => <Chip key={s.id} label={`${s.client_name} · ${s.name}`} selected={site === s.id} onPress={() => setSite(s.id)} />)}</View></View>
      ) : null}
      <View style={{ gap: 6 }}><T v="label">What kind of problem?</T><View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>{CATS.map((c) => <Chip key={c} label={cap(c)} selected={cat === c} onPress={() => setCat(c)} />)}</View></View>
      <Input label="What is wrong? *" value={title} onChangeText={setTitle} placeholder="e.g. Tap leaking in pantry" testID="report-title" />
      <Input label="More details" value={desc} onChangeText={setDesc} multiline />
      <Chip label={urgent ? "Urgent: needs fixing today" : "Mark as urgent"} selected={urgent} onPress={() => setUrgent(!urgent)} />
      <PhotoPick photo={photo} onPick={setPhoto} label="Add a photo" />
      <Button title="Send to the office" loading={busy} onPress={send} testID="report-send" />
    </ScrollView>
  );
}

function FixSheet({ t, onClose, onDone }: { t: any; onClose: () => void; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [photo, setPhoto] = useState<Photo | null>(null);
  const [busy, setBusy] = useState(false);
  const send = async () => {
    if (!photo) return toast("Take a photo of the finished work.", "error");
    if (note.trim().length < 3) return toast("Write a short note about what you did.", "error");
    setBusy(true);
    try { await postForm(`/partner/tickets/${t.id}/resolve`, { note }, photo); toast("Marked as fixed. The office will review it."); onDone(); onClose(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      <T>{t.ticket_no}: {t.title}</T>
      <Input label="What did you do? *" value={note} onChangeText={setNote} multiline testID="fix-note" />
      <PhotoPick photo={photo} onPick={setPhoto} label="Photo of finished work *" />
      <Button title="Mark as fixed" loading={busy} onPress={send} testID="fix-send" />
    </ScrollView>
  );
}

/** Repair jobs assigned to you or raised by you, and a button to report a new problem at one of your sites. */
export default function PartnerTickets({ tickets, sites, reload }: { tickets: any[] | null; sites: any[] | null; reload: () => void }) {
  const { colors } = useTheme();
  const [report, setReport] = useState(false);
  const [fix, setFix] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const canReport = !!sites?.length;
  if (!canReport && !tickets?.length) return null;

  const start = async (t: any) => {
    setBusy(t.id);
    try { await postForm(`/partner/tickets/${t.id}/start`); reload(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };

  return (
    <Section title="Repairs and problems">
      {canReport ? <Button icon="alert-triangle" variant="outline" title="Report a problem" onPress={() => setReport(true)} testID="report-open" /> : null}
      {(tickets || []).map((t) => {
        const mine = t.assigned_to != null;
        return (
          <Card key={t.id} style={{ gap: space.xs }} testID={`ticket-${t.id}`}>
            <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
              <T v="h3" style={{ flex: 1 }}>{t.title}</T>
              {t.priority === "urgent" ? <Badge label="Urgent" /> : null}
              <Badge label={mine ? LABEL[t.status] || t.status : "Reported"} />
            </View>
            <T v="caption" color={colors.muted}>{t.ticket_no} · {t.client_name} · {t.site_name} · {cap(t.category)}</T>
            {t.description ? <T v="small">{t.description}</T> : null}
            {mine ? <T v="small" color={colors.muted}>{t.site?.address}{t.site?.city ? `, ${t.site.city}` : ""}{t.site?.access_instructions ? `. ${t.site.access_instructions}` : ""}</T> : null}
            {(t.photos || []).filter((p: any) => p.url).slice(0, 3).length ? <View style={{ flexDirection: "row", gap: space.sm }}>{t.photos.filter((p: any) => p.url).slice(0, 3).map((p: any, i: number) => <Image key={i} source={{ uri: fileUrl(p.url) }} style={{ width: 64, height: 64, borderRadius: 10 }} contentFit="cover" />)}</View> : null}
            {mine && t.status === "assigned" ? <Button small title="Start work" loading={busy === t.id} onPress={() => start(t)} testID={`ticket-start-${t.id}`} /> : null}
            {mine && (t.status === "assigned" || t.status === "in_progress") ? <Button small variant="outline" icon="check" title="Mark fixed" onPress={() => setFix(t)} testID={`ticket-fix-${t.id}`} /> : null}
            {mine && t.site?.on_site?.mobile ? <Button small variant="light" icon="phone" title={`Call ${t.site.on_site.name || "office"}`} onPress={() => Linking.openURL(`tel:+91${t.site.on_site.mobile}`)} /> : null}
            {mine && t.status === "resolved" ? <T v="caption" color={colors.success}>Fixed. Waiting for the office to close it.</T> : null}
            {!mine ? <T v="caption" color={colors.muted}>The office has been told and will send someone.</T> : null}
          </Card>
        );
      })}
      <Sheet visible={report} onClose={() => setReport(false)} title="Report a problem">{sites ? <ReportSheet sites={sites} onClose={() => setReport(false)} onDone={reload} /> : null}</Sheet>
      <Sheet visible={!!fix} onClose={() => setFix(null)} title="Mark as fixed">{fix ? <FixSheet t={fix} onClose={() => setFix(null)} onDone={reload} /> : null}</Sheet>
    </Section>
  );
}
