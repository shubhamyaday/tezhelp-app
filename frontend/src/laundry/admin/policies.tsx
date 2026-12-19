import React, { useEffect, useState } from "react";
import { Linking, Platform, Pressable, View } from "react-native";

import { api, BACKEND_URL } from "@/src/api";
import { Pill, istTime, usePoll } from "@/src/laundry/kit";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Empty, ErrorView, Input, Loading, Sheet, T, toast } from "@/src/ui";

const A = (p: string, method = "GET", body?: any) => api(`/laundry/admin/policies${p}`, { method, body });
const liveUrl = (p: any) => (p.core ? (Platform.OS === "web" ? `/${p.key}.html` : `https://app.tezhelp.com/${p.key}.html`) : `${BACKEND_URL}/api/laundry/policies/${p.key}/page`);
const today = () => new Date(Date.now() + 5.5 * 3600 * 1000).toISOString().slice(0, 10);

const CSS = `.pv{font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;line-height:1.6;color:#2B1B2E}.pv h1{color:#C2335C;margin:0 0 4px}.pv h2{color:#C2335C;margin-top:24px;font-size:1.1rem}.pv h3{color:#C2335C;font-size:1rem}.pv .muted{color:#6B5A6E;font-size:.9rem}.pv a{color:#C2335C}.pv table{border-collapse:collapse;width:100%}.pv td,.pv th{border:1px solid #EBD7DD;padding:8px;text-align:left;vertical-align:top;font-size:.95rem}.pv th{background:#FFF1F4}`;

/** The rendered page. On the web it is the real HTML; on a phone it is plain text. */
function Rendered({ html }: { html: string }) {
  if (Platform.OS === "web") {
    const React_: any = React;
    return React_.createElement("div", { className: "pv", dangerouslySetInnerHTML: { __html: `<style>${CSS}</style>${html}` } });
  }
  return <T>{html.replace(/<br>/g, "\n").replace(/<\/(p|h\d|li|tr)>/g, "\n").replace(/<[^>]+>/g, "")}</T>;
}

const HELP = `## 1. A section heading

A paragraph. Use **bold** and *italic*, and a [link](https://app.tezhelp.com).
A new line inside a paragraph stays on its own line.

- A bullet
- Another bullet

| Situation | What you get |
|---|---|
| Cancel before pickup | Full refund |

Write {{min_weight}} where the minimum order weight belongs, or {{ambassador_benefit}} for the ambassador free kilos and rate. They show the figures set in Settings and change when you change them.`;

function Editor({ pkey, onBack }: { pkey: string; onBack: () => void }) {
  const { colors } = useTheme();
  const { data, error, reload } = usePoll<any>(`/laundry/admin/policies/${pkey}`, [pkey], 3600);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [loaded, setLoaded] = useState("");
  const [busy, setBusy] = useState(false);
  const [prev, setPrev] = useState<string | null>(null);
  const [help, setHelp] = useState(false);
  const [pub, setPub] = useState(false);
  const [note, setNote] = useState("");
  const [eff, setEff] = useState(today());
  useEffect(() => { if (data && loaded !== data.draft_updated_at + data.version + data.draft.length) { setTitle(data.title); setBody(data.draft); setLoaded(data.draft_updated_at + data.version + data.draft.length); } }, [data]); // eslint-disable-line
  if (!data && !error) return <Loading />;
  if (!data) return <ErrorView message={error} onRetry={reload} />;
  const dirty = title !== data.title || body !== data.draft;
  const run = async (fn: () => Promise<any>, ok: string) => { setBusy(true); try { await fn(); toast(ok); await reload(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); } };
  const save = () => run(() => A(`/${pkey}/draft`, "PUT", { title, body }), "Draft saved");
  const add = (s: string) => setBody((b) => `${b.replace(/\s+$/, "")}\n\n${s}\n`);
  const preview = async () => { try { const r = await A("/preview", "POST", { title, body, effective: eff }); setPrev(r.html); } catch (e: any) { toast(e.message, "error"); } };
  const publish = () => run(async () => { if (dirty) await A(`/${pkey}/draft`, "PUT", { title, body }); await A(`/${pkey}/publish`, "POST", { note, effective: eff }); setPub(false); setNote(""); }, "Published. The live page now shows this version");

  return (
    <View style={{ gap: space.lg }}>
      <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center", flexWrap: "wrap" }}>
        <Button small variant="outline" icon="arrow-left" title="All pages" onPress={onBack} testID="policy-back" />
        {data.has_changes || dirty ? <Pill text={dirty ? "Unsaved changes" : "Draft differs from live"} color="#B7791F" /> : <Pill text={`Live: version ${data.version}`} color="#2F7D5B" />}
        {data.published_at ? <T v="caption" color={colors.muted}>Published {istTime(data.published_at)} by {data.published_by}</T> : <T v="caption" color={colors.muted}>Not published yet</T>}
      </View>

      <Input label="Page title" value={title} onChangeText={setTitle} testID="policy-title" />
      <View style={{ gap: space.sm }}>
        <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", alignItems: "center" }}>
          <T v="label" color={colors.onSurfaceTertiary} style={{ flex: 1 }}>PAGE TEXT (DRAFT)</T>
          <Button small variant="secondary" title="+ Heading" onPress={() => add("## New section")} />
          <Button small variant="secondary" title="+ Bullets" onPress={() => add("- First point\n- Second point")} />
          <Button small variant="secondary" title="+ Table" onPress={() => add("| Column 1 | Column 2 |\n|---|---|\n| Cell | Cell |")} />
          <Button small variant="ghost" title={help ? "Hide help" : "Formatting help"} onPress={() => setHelp(!help)} />
        </View>
        {help ? <Card tone="sage" style={{ gap: 4 }}><T v="caption" color={colors.muted}>Type it like this:</T><T style={{ fontFamily: Platform.OS === "web" ? "monospace" : undefined, fontSize: 13 }}>{HELP}</T></Card> : null}
        <Input value={body} onChangeText={setBody} multiline testID="policy-body" autoCapitalize="sentences" style={{ minHeight: 420, textAlignVertical: "top", fontFamily: Platform.OS === "web" ? "monospace" : undefined, fontSize: 14, lineHeight: 21 }} />
        <T v="caption" color={colors.muted}>{body.length.toLocaleString("en-IN")} of 60,000 characters. The title and the “Effective” date are added to the page for you.</T>
      </View>

      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Button testID="policy-save" title="Save draft" disabled={!dirty} loading={busy} onPress={save} />
        <Button testID="policy-preview" variant="outline" icon="eye" title="Preview" onPress={preview} />
        <Button testID="policy-publish" variant="secondary" icon="send" title="Publish…" disabled={(!data.has_changes && !dirty) && !!data.published} onPress={() => setPub(true)} />
        {data.published ? <Button variant="ghost" icon="external-link" title="View live page" onPress={() => Linking.openURL(liveUrl(data))} /> : null}
        {data.has_changes && !dirty ? <Button variant="ghost" title="Discard draft changes" onPress={() => run(async () => { await A(`/${pkey}/discard`, "POST", {}); setLoaded(""); }, "Draft reset to the live version")} /> : null}
      </View>
      {dirty ? <T v="caption" color={colors.warning}>You have changes that are not saved yet. Nothing here is visible to customers until you publish.</T> : <T v="caption" color={colors.muted}>Saving a draft does not change the live page. Only “Publish” does.</T>}

      {data.history.length ? (
        <View style={{ gap: space.sm }}>
          <T v="h3">Earlier versions</T>
          {data.history.map((h: any) => (
            <Card key={h.version} style={{ flexDirection: "row", alignItems: "center", gap: space.md, padding: space.md }}>
              <View style={{ flex: 1 }}>
                <T weight="bold">Version {h.version}</T>
                <T v="caption" color={colors.muted}>Published {istTime(h.at)} by {h.by}{h.note ? ` · ${h.note}` : ""}</T>
              </View>
              <Button small variant="outline" title="Copy to draft" onPress={() => run(async () => { await A(`/${pkey}/restore`, "POST", { version: h.version }); setLoaded(""); }, "Copied into the draft. Review it, then publish")} />
            </Card>
          ))}
        </View>
      ) : null}

      <Sheet visible={prev !== null} onClose={() => setPrev(null)} title="Preview of your draft">{prev !== null ? <Rendered html={prev} /> : null}</Sheet>
      <Sheet visible={pub} onClose={() => setPub(false)} title={`Publish “${title}”`}>
        <T color={colors.muted}>This replaces the live page for everyone. The current live text is kept under “Earlier versions”.</T>
        <Input label="What changed? (for your records)" value={note} onChangeText={setNote} placeholder="e.g. Refunds now reach the bank in 3 days" testID="policy-note" />
        <Input label="Effective date (YYYY-MM-DD)" value={eff} onChangeText={setEff} testID="policy-effective" />
        <Button testID="policy-publish-confirm" title="Publish now" loading={busy} disabled={!/^\d{4}-\d{2}-\d{2}$/.test(eff)} onPress={publish} />
      </Sheet>
    </View>
  );
}

export function PoliciesSection({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const { data, error, reload } = usePoll<any[]>("/laundry/admin/policies", [tick], 3600);
  const [open, setOpen] = useState("");
  const [add, setAdd] = useState(false);
  const [key, setKey] = useState("");
  const [name, setName] = useState("");
  if (open) return <Editor pkey={open} onBack={() => { setOpen(""); reload(); }} />;
  if (!data && !error) return <Loading />;
  if (!data) return <ErrorView message={error} onRetry={reload} />;
  const create = async () => { try { await A("", "POST", { key, title: name }); setAdd(false); setKey(""); setName(""); await reload(); setOpen(key.trim().toLowerCase()); } catch (e: any) { toast(e.message, "error"); } };
  const del = async (k: string) => { try { await A(`/${k}`, "DELETE"); toast("Page deleted"); reload(); } catch (e: any) { toast(e.message, "error"); } };
  return (
    <View style={{ gap: space.lg }}>
      <T color={colors.muted}>Edit the text of your policy pages as a draft, preview it, then publish. Customers and Pros see only what you have published.</T>
      {data.map((p) => (
        <Card key={p.key} testID={`policy-${p.key}`} onPress={() => setOpen(p.key)} style={{ gap: 6 }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm, flexWrap: "wrap" }}>
            <T v="h3" style={{ flex: 1 }}>{p.title}</T>
            {!p.published_at ? <Pill text="Not published" color="#6B5A6E" /> : p.has_changes ? <Pill text="Draft has changes" color="#B7791F" /> : <Pill text={`Live · v${p.version}`} color="#2F7D5B" />}
          </View>
          <T v="caption" color={colors.muted}>{p.published_at ? `Published ${istTime(p.published_at)} by ${p.published_by} · effective ${p.effective}` : "Not live yet"}{p.has_changes && p.draft_updated_at ? ` · draft saved ${istTime(p.draft_updated_at)}` : ""}</T>
          <View style={{ flexDirection: "row", gap: space.sm, alignItems: "center" }}>
            <T v="caption" color={colors.muted} style={{ flex: 1 }}>{p.core ? `/${p.key}.html` : `/api/laundry/policies/${p.key}/page`}</T>
            {!p.core ? <Button small variant="ghost" title="Delete" onPress={() => del(p.key)} /> : null}
          </View>
        </Card>
      ))}
      <Button testID="policy-add" variant="outline" icon="plus" title="Add another page" onPress={() => setAdd(true)} />
      <Sheet visible={add} onClose={() => setAdd(false)} title="Add a page">
        <Input label="Page title" value={name} onChangeText={setName} placeholder="Cancellation Policy" testID="policy-new-title" />
        <Input label="Address (letters, numbers, dashes)" value={key} onChangeText={(v) => setKey(v.toLowerCase().replace(/[^a-z0-9-]/g, ""))} placeholder="cancellation-policy" autoCapitalize="none" testID="policy-new-key" />
        <Button title="Create draft" disabled={name.trim().length < 2 || key.length < 3} onPress={create} />
      </Sheet>
    </View>
  );
}
