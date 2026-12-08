import React, { useState } from "react";
import { Linking, View } from "react-native";

import { api } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Input, Loading, T, toast } from "@/src/ui";
import { useLoad } from "./useLoad";

type P = { tick: number; go: (s: string) => void };

const NEED_LABEL: Record<string, string> = { daily_cleaning: "Daily cleaning", washrooms: "Washrooms", pantry: "Pantry", deep_clean: "Deep clean", pest: "Pest control", helpers: "Helpers", not_sure: "Not sure" };

export function OfficeLeadsSection({ tick, go }: P) {
  const { colors } = useTheme();
  const q = useLoad<{ leads: any[]; statuses: string[] }>("/admin/office-leads", [tick]);
  const [note, setNote] = useState<Record<string, string>>({});
  const convert = async (id: string) => {
    try { const r = await api<{ created: boolean }>(`/admin/office-leads/${id}/convert`, { method: "POST", body: {} }); toast(r.created ? "Client created. Find it under Clients & sites." : "Already a client. Find it under Clients & sites."); q.load(); go("clients"); }
    catch (e: any) { toast(e.message, "error"); }
  };
  const save = async (id: string, body: any) => {
    try { await api(`/admin/office-leads/${id}`, { body }); setNote((n) => ({ ...n, [id]: "" })); q.load(); }
    catch (e: any) { toast(e.message, "error"); }
  };
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  if (!q.data.leads.length) return <Empty icon="building" title="No office enquiries yet" text="Enquiries from the TezHelp for offices page appear here." />;
  return (
    <View style={{ gap: space.md }}>
      {q.data.leads.map((l) => (
        <Card key={l.id} style={{ gap: space.sm }} testID={`office-lead-${l.id}`}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm }}>
            <T v="h3" style={{ flex: 1 }}>{l.company}</T>
            <Badge label={l.status.replace("_", " ")} />
          </View>
          <T color={colors.muted}>{l.contact_name} · {l.mobile} · {l.area} · team {l.size}</T>
          {l.segment && l.segment !== "Office" ? <T v="small" weight="bold">{l.segment}</T> : null}
          {l.plan ? <T v="small">Interested in: {l.plan}</T> : null}
          {l.estimate ? <T v="caption" color={colors.muted}>Calculator: {l.estimate}</T> : null}
          {l.email ? <T v="caption" color={colors.muted}>{l.email}</T> : null}
          {l.needs?.length ? <T v="small">{l.needs.map((n: string) => NEED_LABEL[n] || n).join(", ")}</T> : null}
          {l.note ? <T v="small" color={colors.muted}>“{l.note}”</T> : null}
          <T v="caption" color={colors.muted}>{new Date(l.created_at).toLocaleString("en-IN")}</T>
          {(l.notes || []).map((n: any, i: number) => <T key={i} v="caption" color={colors.muted}>{n.by}: {n.text}</T>)}
          <View style={{ flexDirection: "row", gap: space.xs, flexWrap: "wrap" }}>
            <Button small icon="building" title={l.client_id ? "Open client" : "Make client"} onPress={() => convert(l.id)} testID={`office-lead-${l.id}-convert`} />
            <Button small variant="light" icon="phone" title="Call" onPress={() => Linking.openURL(`tel:+91${l.mobile}`)} />
            <Button small variant="light" icon="message-circle" title="WhatsApp" onPress={() => Linking.openURL(`https://wa.me/91${l.mobile}`)} />
            {q.data!.statuses.filter((s) => s !== l.status).map((s) => <Chip key={s} label={s.replace("_", " ")} onPress={() => save(l.id, { status: s })} testID={`office-lead-${l.id}-${s}`} />)}
          </View>
          <Input placeholder="Add a note" value={note[l.id] || ""} onChangeText={(v) => setNote((n) => ({ ...n, [l.id]: v }))} onSubmitEditing={() => note[l.id]?.trim() && save(l.id, { note: note[l.id] })} />
          {note[l.id]?.trim() ? <Button small title="Save note" onPress={() => save(l.id, { note: note[l.id] })} /> : null}
        </Card>
      ))}
    </View>
  );
}
