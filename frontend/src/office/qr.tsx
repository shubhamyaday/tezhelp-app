import React, { useState } from "react";
import { ScrollView, View } from "react-native";

import { api } from "@/src/api";
import { downloadAuthed } from "@/src/admin/download";
import { Pick } from "@/src/admin/clients";
import { useLoad } from "@/src/admin/useLoad";
import { space, useTheme } from "@/src/theme";
import { Button, Card, ErrorView, Input, Loading, T, toast } from "@/src/ui";

function QrBox({ path, pdfPath, file, note }: { path: string; pdfPath: string; file: string; note: string }) {
  const { colors } = useTheme();
  const q = useLoad<any>(path, [path]);
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  const rows: string[] = q.data.rows;
  const cell = Math.floor(220 / (rows.length + 2));
  return (
    <View style={{ gap: space.sm }}>
      <T color={colors.muted}>{note}</T>
      <View style={{ alignSelf: "center", padding: cell, backgroundColor: "#fff", borderRadius: 12, borderWidth: 1, borderColor: colors.border }}>
        {rows.map((r, y) => <View key={y} style={{ flexDirection: "row" }}>{r.split("").map((c, x) => <View key={x} style={{ width: cell, height: cell, backgroundColor: c === "1" ? "#0B3D2C" : "#fff" }} />)}</View>)}
      </View>
      <Button icon="download" title="Download printable A4 page" onPress={() => downloadAuthed(pdfPath, file)} />
    </View>
  );
}

/** Everything a site prints: the check-in QR, plus one QR per washroom and supply point. */
export function QrSheet({ site }: { site: any }) {
  const { colors } = useTheme();
  const zones = useLoad<any[]>(`/office/sites/${site.id}/zones`, [site.id]);
  const [open, setOpen] = useState<string>("");
  const [kind, setKind] = useState("washroom");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const add = async () => {
    setBusy(true);
    try { const z = await api(`/office/sites/${site.id}/zones`, { body: { kind, name } }); setName(""); await zones.load(); setOpen(z.id); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const remove = async (id: string) => { try { await api(`/office/zones/${id}`, { method: "DELETE" }); setOpen(""); zones.load(); } catch (e: any) { toast(e.message, "error"); } };
  const replace = async (id: string) => { try { await api(`/office/zones/${id}/qr/rotate`, { body: {} }); toast("New code made. Print it and replace the old one."); setOpen(""); setTimeout(() => setOpen(id), 50); } catch (e: any) { toast(e.message, "error"); } };
  const safe = (s: string) => s.replace(/\s+/g, "-");
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      <Card style={{ gap: space.sm }}>
        <T v="h3">Staff check-in</T>
        {open === "site" ? <QrBox path={`/office/sites/${site.id}/qr`} pdfPath={`/office/sites/${site.id}/qr.pdf`} file={`checkin-${safe(site.name)}.pdf`} note="Stick this at the entrance. Staff scan it to check in and out." /> : <View style={{ flexDirection: "row" }}><Button small variant="light" title="Show QR" onPress={() => setOpen("site")} testID="qr-site" /></View>}
      </Card>
      <T v="h3">Washrooms and supplies</T>
      {zones.error ? <ErrorView message={zones.error} onRetry={zones.load} /> : !zones.data ? <Loading /> : zones.data.map((z) => (
        <Card key={z.id} style={{ gap: space.sm }}>
          <T weight="bold">{z.name} <T v="caption" color={colors.muted}>{z.kind === "washroom" ? "washroom cleaning" : "supply restocking"}</T></T>
          {open === z.id ? (
            <>
              <QrBox path={`/office/zones/${z.id}/qr`} pdfPath={`/office/zones/${z.id}/qr.pdf`} file={`${z.kind}-${safe(z.name)}.pdf`} note={z.kind === "washroom" ? "Stick this inside the washroom. Staff scan it, take a selfie and before and after photos." : "Stick this at the pantry or store. Staff scan it, log what they put out, with before and after photos."} />
              <View style={{ flexDirection: "row", gap: space.sm }}><Button small variant="light" title="Replace code" onPress={() => replace(z.id)} /><Button small variant="danger" title="Delete" onPress={() => remove(z.id)} /></View>
            </>
          ) : <View style={{ flexDirection: "row" }}><Button small variant="light" title="Show QR" onPress={() => setOpen(z.id)} testID={`qr-zone-${z.id}`} /></View>}
        </Card>
      ))}
      <Card style={{ gap: space.sm }}>
        <T v="label">Add a QR code</T>
        <Pick label="For" options={["washroom", "supply"]} value={kind} onChange={setKind} />
        <Input label={kind === "washroom" ? "Name (e.g. 3rd floor, gents)" : "Name (e.g. Pantry store)"} value={name} onChangeText={setName} testID="qr-zone-name" />
        <Button title="Add QR code" loading={busy} disabled={name.trim().length < 2} onPress={add} testID="qr-zone-add" />
      </Card>
    </ScrollView>
  );
}

/** Items staff can pick when they restock. A standard list is built in; an office adds its own. */
export function SuppliesSheet({ onClose }: { onClose: () => void }) {
  const { colors } = useTheme();
  const q = useLoad<any>("/office/supplies", []);
  const [name, setName] = useState("");
  const [unit, setUnit] = useState("pcs");
  const [busy, setBusy] = useState(false);
  if (q.error) return <ErrorView message={q.error} onRetry={q.load} />;
  if (!q.data) return <Loading />;
  const save = async (list: any[]) => { setBusy(true); try { await api("/office/supplies", { method: "PUT", body: { items: list } }); await q.load(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); } };
  return (
    <ScrollView contentContainerStyle={{ gap: space.md }} keyboardShouldPersistTaps="handled">
      <T color={colors.muted}>Staff pick from this list when they log a restock. The standard items are always there.</T>
      <T v="label">Your own items</T>
      {!q.data.custom.length ? <T color={colors.muted}>None yet.</T> : q.data.custom.map((c: any, i: number) => (
        <View key={c.item} style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}><T style={{ flex: 1 }}>{c.item} <T v="caption" color={colors.muted}>{c.unit}</T></T><Button small variant="ghost" title="Remove" onPress={() => save(q.data.custom.filter((_: any, j: number) => j !== i))} /></View>
      ))}
      <Input label="New item" value={name} onChangeText={setName} placeholder="e.g. Coffee pods" />
      <Pick label="Usual unit" options={q.data.units} value={unit} onChange={setUnit} />
      <Button title="Add item" loading={busy} disabled={name.trim().length < 2} onPress={async () => { await save([...q.data.custom, { item: name.trim(), unit }]); setName(""); }} />
      <T v="label">Standard items</T>
      <T color={colors.muted}>{q.data.items.filter((i: any) => !q.data.custom.some((c: any) => c.item === i.item)).map((i: any) => i.item).join(", ")}</T>
    </ScrollView>
  );
}
