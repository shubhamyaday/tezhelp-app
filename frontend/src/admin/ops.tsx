import React, { useEffect, useState } from "react";
import { Pressable, View } from "react-native";
import { useRouter } from "expo-router";

import { api } from "@/src/api";
import { CaseDetail } from "@/src/admin/cases";
import { Split } from "@/src/admin/split";
import { Detail as RequestDetail } from "@/src/admin/te";
import { prettyCategory } from "@/src/te/types";
import { radius, space, useTheme } from "@/src/theme";
import { useWide } from "@/src/useWide";
import { Button, Card, Chip, Empty, ErrorView, Icon, Input, Loading, T, toast } from "@/src/ui";
import { useLoad } from "./sections";

type P = { tick: number; go: (s: string) => void };

const ago = (h: number) => (h < 1 ? `${Math.max(1, Math.round(h * 60))}m` : h < 48 ? `${Math.round(h)}h` : `${Math.round(h / 24)}d`);
const STAGE: Record<string, string> = { new: "New", sourcing: "Finding a vendor", quotes: "Quotes", booked: "Booked", progress: "In progress", confirm: "Awaiting confirmation", problem: "Problem" };
const WHO: Record<string, string> = { you: "You", tez: "Tez", vendor: "Vendor", customer: "Customer", team: "TezHelp team", none: "" };
const KIND: Record<string, { label: string; icon: string }> = {
  draft: { label: "Tez suggests", icon: "sparkles" }, refund: { label: "Refund to approve", icon: "banknote" }, flagged: { label: "Flagged", icon: "flag" },
  extra: { label: "Extra work", icon: "package-plus" }, problem: { label: "Customer problem", icon: "circle-alert" }, unassigned: { label: "Needs a vendor", icon: "store" }, proposal: { label: "Proposal to publish", icon: "message-square" },
};
const ACTION: Record<string, string> = { send_rfq: "Ask vendors for quotes", recommend: "Tell customer quotes are in", escalate: "Alert you when stuck", schedule_help: "Nudge both to settle a time", assign_partner: "Find a partner for a booking" };

function Stat({ label, value, sub, tone, onPress, testID }: { label: string; value: string | number; sub?: string; tone?: "danger" | "warn" | "good"; onPress?: () => void; testID?: string }) {
  const { colors } = useTheme();
  const c = tone === "danger" ? colors.error : tone === "warn" ? colors.warning : tone === "good" ? colors.success : colors.onSurface;
  return (
    <Pressable testID={testID} onPress={onPress} disabled={!onPress} style={{ flex: 1, minWidth: 140, padding: space.md, borderRadius: radius.lg, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: tone === "danger" ? colors.error : colors.border, gap: 2 }}>
      <T v="caption" weight="bold" color={colors.muted} style={{ letterSpacing: 0.6 }}>{label.toUpperCase()}</T>
      <T v="h1" color={c}>{value}</T>
      {sub ? <T v="caption" color={colors.muted}>{sub}</T> : null}
    </Pressable>
  );
}

function WhoChip({ who, late }: { who: string; late?: boolean }) {
  const { colors } = useTheme();
  if (!WHO[who]) return null;
  const bg = who === "you" ? colors.warningSoft : who === "tez" ? colors.brandTertiary : colors.surfaceTertiary;
  const fg = who === "you" ? colors.warning : who === "tez" ? colors.brandPrimary : colors.onSurface;
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 8, paddingVertical: 3, borderRadius: radius.pill, backgroundColor: late ? colors.errorSoft : bg }}>
      <T v="caption" weight="bold" color={late ? colors.error : fg}>Waiting on {WHO[who].toLowerCase() === "you" ? "you" : WHO[who]}</T>
    </View>
  );
}

// ------------------------------------------------------------------ needs you
function NeedCard({ n, onOpen, done }: { n: any; onOpen: (rid: string) => void; done: () => void }) {
  const { colors } = useTheme();
  const router = useRouter();
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<string | undefined>(undefined);
  const k = KIND[n.kind] || { label: n.kind, icon: "bell" };
  const edge = n.priority === "urgent" ? colors.error : n.priority === "high" ? colors.warning : colors.brandPrimary;
  const act = async (which: "approve" | "reject") => {
    setBusy(which);
    try {
      const r = await api(`/admin/agent/drafts/${n.draft_id}/${which}`, { method: "POST", body: which === "approve" && msg !== undefined ? { message: msg } : {} });
      toast(which === "approve" ? r.result || "Done" : "Dismissed");
    } catch (e: any) { toast(e.message, "error"); }
    setBusy(""); done();
  };
  const open = () => (n.scope === "booking" ? router.push(`/admin/booking/${n.rid}` as any) : onOpen(n.rid));
  return (
    <View testID={`ops-need-${n.key}`} style={{ borderRadius: radius.lg, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border, borderLeftWidth: 5, borderLeftColor: edge, padding: space.md, gap: 6 }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
        <Icon name={k.icon as any} size={15} color={edge} />
        <T v="caption" weight="bold" color={edge} style={{ letterSpacing: 0.5 }}>{k.label.toUpperCase()}</T>
        {n.urgent ? <T v="caption" weight="bold" color={colors.error}>· URGENT</T> : null}
        <View style={{ flex: 1 }} />
        <T v="caption" color={colors.muted}>waiting {ago(n.age_h || 0)}</T>
      </View>
      <T weight="semibold">{n.title}</T>
      <T v="small" color={colors.muted}>{n.why}</T>
      {n.customer || n.category ? <T v="caption" color={colors.muted}>{[n.category && prettyCategory(n.category), n.customer, n.rid].filter(Boolean).join(" · ")}</T> : null}
      {n.kind === "draft" && n.customer_message ? <Input label="Message to the customer" value={msg ?? n.customer_message} onChangeText={setMsg} multiline maxLength={300} /> : null}
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", marginTop: 2 }}>
        {n.kind === "draft" ? (
          <>
            <Button small title="Approve" loading={busy === "approve"} onPress={() => act("approve")} testID={`ops-approve-${n.draft_id}`} />
            <Button small variant="ghost" title="Dismiss" disabled={!!busy} onPress={() => act("reject")} />
            {n.scope !== "booking" ? <Button small variant="outline" title="Open case" onPress={open} /> : <Button small variant="outline" title="Open booking" onPress={open} />}
          </>
        ) : <Button small title={n.kind === "refund" ? "Review and approve" : "Open"} onPress={open} testID={`ops-open-${n.key}`} />}
      </View>
    </View>
  );
}

// ------------------------------------------------------------------ jobs
function CaseRow({ c, selected, onPress }: { c: any; selected: boolean; onPress: () => void }) {
  const { colors } = useTheme();
  return (
    <Pressable testID={`ops-case-${c.request_id}`} onPress={onPress} style={{ padding: space.md, gap: 4, borderRadius: radius.lg, borderWidth: 1, borderColor: selected ? colors.brandPrimary : colors.border, backgroundColor: selected ? colors.brandTertiary : colors.surfaceSecondary, borderLeftWidth: 5, borderLeftColor: c.late ? colors.error : c.who === "you" ? colors.warning : colors.border }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <T weight="bold" style={{ flex: 1 }} numberOfLines={1}>{prettyCategory(c.category)}{c.urgent ? " · urgent" : ""}</T>
        <T v="caption" weight="bold" color={colors.muted}>{STAGE[c.stage] || c.stage}</T>
      </View>
      <T v="small" color={colors.muted} numberOfLines={1}>{c.customer}{c.vendor ? ` · ${c.vendor}` : c.vendors ? ` · ${c.quotes}/${c.vendors} quoted` : ""}</T>
      <T v="small" numberOfLines={2}>{c.note}</T>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <WhoChip who={c.who} late={c.late} />
        {c.since_h ? <T v="caption" color={c.late ? colors.error : colors.muted}>{c.late ? "Later than standard · " : ""}{ago(c.since_h)}</T> : null}
      </View>
    </Pressable>
  );
}

function DetailPane({ c }: { c: any }) {
  const [tab, setTab] = useState<"job" | "req">(c.has_vendor_flow ? "job" : "req");
  return (
    <View style={{ gap: space.sm }}>
      {c.has_vendor_flow ? (
        <View style={{ flexDirection: "row", gap: space.sm, paddingHorizontal: space.md, paddingTop: space.sm }}>
          <Chip label="Job and trail" selected={tab === "job"} onPress={() => setTab("job")} testID="ops-detail-job" />
          <Chip label="Request and vendors" selected={tab === "req"} onPress={() => setTab("req")} testID="ops-detail-req" />
        </View>
      ) : null}
      {tab === "job" && c.has_vendor_flow ? <CaseDetail id={c.request_id} /> : <View style={{ padding: space.md }}><RequestDetail id={c.request_id} /></View>}
    </View>
  );
}

// ------------------------------------------------------------------ how Tez works
function Playbook({ s }: { s: Record<string, number> }) {
  const { colors } = useTheme();
  const steps: [string, string, string][] = [
    ["Tez", "Takes the request in chat", "Asks the customer only what it needs, then creates the request."],
    ["Tez", "Asks the best verified vendors for a quote", "Up to 3, ranked by category, area, rating and completion rate. Never anyone unverified or from the web."],
    ["Vendor", `Sends a quote`, `Reminded after ${s.rfq_remind_hours}h. If still silent after ${s.rfq_escalate_hours}h you get a flag and Tez tries other vendors.`],
    ["Tez", "Tells the customer the quotes are in", "With a recommendation from the fixed score (price, rating, completion rate). Sent once 2 quotes are in, or after the wait above."],
    ["Customer", "Chooses a vendor and pays", "Only the customer's own tap books or pays. Neither Tez nor you can do it for them."],
    ["Customer + vendor", "Agree a visit time", `Reminded after ${s.schedule_reply_hours}h. You get a flag after ${s.schedule_escalate_hours}h with no agreed time. Tez can nudge both.`],
    ["Vendor", "Arrives and starts with the customer's code", `Arrival window ${s.arrival_window_mins} min. Pinged ${s.late_ping_mins} min late, flagged to you at ${s.late_escalate_mins} min, no-show suggested at ${s.no_show_mins} min.`],
    ["Customer", "Confirms the work", `If silent, it is confirmed automatically after ${s.auto_confirm_hours}h. A re-do can be asked for within that time.`],
    ["You", "Approve refunds and anything with money", "Cancellations and no-shows only record what is due. A refund is always your approval."],
  ];
  const tint = (w: string) => (w === "Tez" ? colors.brandPrimary : w === "You" ? colors.warning : colors.muted);
  return (
    <Card style={{ gap: 0 }} testID="ops-playbook">
      <T v="h3">How a request moves</T>
      <T v="caption" color={colors.muted} style={{ marginBottom: space.sm }}>Who does what, and the time limits used. Change the limits in Service standards below.</T>
      {steps.map(([who, title, text], i) => (
        <View key={i} style={{ flexDirection: "row", gap: space.md }}>
          <View style={{ alignItems: "center", width: 26 }}>
            <View style={{ width: 26, height: 26, borderRadius: 13, backgroundColor: tint(who), alignItems: "center", justifyContent: "center" }}><T v="caption" weight="bold" color="#FFFFFF">{i + 1}</T></View>
            {i < steps.length - 1 ? <View style={{ flex: 1, width: 2, backgroundColor: colors.border, marginVertical: 2 }} /> : null}
          </View>
          <View style={{ flex: 1, paddingBottom: space.md, gap: 1 }}>
            <T v="caption" weight="bold" color={tint(who)} style={{ letterSpacing: 0.5 }}>{who.toUpperCase()}</T>
            <T weight="semibold">{title}</T>
            <T v="small" color={colors.muted}>{text}</T>
          </View>
        </View>
      ))}
    </Card>
  );
}

function Readiness({ items }: { items: any[] }) {
  const { colors } = useTheme();
  const todo = items.filter((x) => !x.ok).length;
  return (
    <Card style={{ gap: space.sm }} testID="ops-readiness">
      <T v="h3">{todo ? `What Tez needs from you (${todo})` : "Tez has what it needs"}</T>
      <T v="caption" color={colors.muted}>The things that make jobs faster. Fix the amber ones first.</T>
      {items.map((x) => (
        <View key={x.key} style={{ flexDirection: "row", gap: space.sm, paddingVertical: 6, borderTopWidth: 1, borderTopColor: colors.border }}>
          <Icon name={(x.ok ? "circle-check" : "triangle-alert") as any} size={18} color={x.ok ? colors.success : colors.warning} style={{ marginTop: 2 }} />
          <View style={{ flex: 1, gap: 2 }}>
            <T weight="semibold">{x.title}</T>
            {x.detail ? <T v="small" color={colors.muted}>{x.detail}</T> : null}
            {x.fix ? <T v="small" weight="semibold" color={colors.warning}>{x.fix}</T> : null}
          </View>
        </View>
      ))}
    </Card>
  );
}

function Permissions({ a, reload }: { a: any; reload: () => void }) {
  const { colors } = useTheme();
  const on = a.mode !== "off";
  const toggle = async (k: string) => {
    const next = a.autonomy.includes(k) ? a.autonomy.filter((x: string) => x !== k) : [...a.autonomy, k];
    try { await api("/admin/agent/autonomy", { method: "PUT", body: { actions: next } }); toast(next.includes(k) ? "Tez will do this on its own" : "Tez will ask you first"); reload(); } catch (e: any) { toast(e.message, "error"); }
  };
  const mode = async () => { try { await api("/admin/agent/mode", { method: "PUT", body: { mode: on ? "off" : "shadow" } }); toast(on ? "Tez agent paused" : "Tez agent on"); reload(); } catch (e: any) { toast(e.message, "error"); } };
  return (
    <Card style={{ gap: space.sm }} testID="ops-permissions">
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <T v="h3" style={{ flex: 1 }}>What Tez may do on its own</T>
        <Chip label={on ? "Agent on" : "Agent paused"} selected={on} onPress={mode} testID="ops-agent-mode" />
      </View>
      <T v="caption" color={colors.muted}>Steps that are switched on run without waiting for you (at most {a.per_hour_cap} an hour). Steps that are off appear in Needs you for approval. Anything with money always waits for you.</T>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        {a.auto_allowed.map((k: string) => <Chip key={k} label={ACTION[k] || k} selected={a.autonomy.includes(k)} onPress={() => toggle(k)} testID={`ops-auto-${k}`} />)}
      </View>
      <T v="small" color={colors.muted}>Last 24 hours: Tez did {a.auto_24h} step(s) on its own, you approved {a.by_you_24h}, {a.pending} waiting for you.</T>
      {a.activity.length ? <T v="label" color={colors.muted} style={{ marginTop: 4 }}>RECENT</T> : null}
      {a.activity.slice(0, 8).map((x: any) => (
        <View key={x.id} style={{ flexDirection: "row", gap: space.sm, alignItems: "flex-start" }}>
          <Icon name={(x.auto ? "bot" : "user") as any} size={14} color={x.auto ? colors.brandPrimary : colors.muted} style={{ marginTop: 3 }} />
          <T v="small" style={{ flex: 1 }}>{x.title} <T v="caption" color={colors.muted}>· {x.auto ? "Tez" : x.by}{x.at ? ` · ${new Date(x.at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}` : ""}</T></T>
        </View>
      ))}
    </Card>
  );
}

function Standards({ rows, reload }: { rows: any[]; reload: () => void }) {
  const { colors } = useTheme();
  const [vals, setVals] = useState<Record<string, number>>({});
  const [busy, setBusy] = useState(false);
  const sig = rows.map((r) => r.value).join(",");
  useEffect(() => { setVals({}); }, [sig]);
  const cur = (r: any) => (vals[r.key] ?? r.value) as number;
  const step = (r: any, d: number) => setVals((v) => ({ ...v, [r.key]: Math.min(r.max, Math.max(r.min, cur(r) + d * (r.unit === "minutes" || r.unit === "%" ? 5 : 1))) }));
  const dirty = rows.filter((r) => cur(r) !== r.value);
  const save = async () => {
    setBusy(true);
    try { await api("/admin/ops/standards", { method: "PUT", body: { values: Object.fromEntries(dirty.map((r) => [r.key, cur(r)])) } }); toast("Standards saved. They apply from now on."); reload(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const Btn = ({ icon, onPress, label }: { icon: string; onPress: () => void; label: string }) => (
    <Pressable accessibilityLabel={label} onPress={onPress} style={{ width: 34, height: 34, borderRadius: 17, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}><Icon name={icon as any} size={16} color={colors.onSurface} /></Pressable>
  );
  return (
    <Card style={{ gap: space.sm }} testID="ops-standards">
      <T v="h3">Service standards</T>
      <T v="caption" color={colors.muted}>The time limits Tez and the job timers work to. Shorter limits make jobs move faster but send more reminders and flags.</T>
      {rows.map((r) => (
        <View key={r.key} style={{ flexDirection: "row", alignItems: "center", gap: space.sm, paddingVertical: 8, borderTopWidth: 1, borderTopColor: colors.border }}>
          <View style={{ flex: 1, gap: 1 }}>
            <T weight="semibold">{r.label}</T>
            <T v="caption" color={colors.muted}>{r.help}{cur(r) !== r.default ? ` Default ${r.default}.` : ""}</T>
          </View>
          <Btn icon="minus" label={`Decrease ${r.label}`} onPress={() => step(r, -1)} />
          <View style={{ minWidth: 74, alignItems: "center" }}>
            <T weight="bold" color={cur(r) !== r.value ? colors.brandPrimary : colors.onSurface}>{cur(r)}</T>
            <T v="caption" color={colors.muted}>{r.unit}</T>
          </View>
          <Btn icon="plus" label={`Increase ${r.label}`} onPress={() => step(r, 1)} />
        </View>
      ))}
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <Button small title={dirty.length ? `Save ${dirty.length} change(s)` : "No changes"} disabled={!dirty.length} loading={busy} onPress={save} testID="ops-standards-save" />
        {dirty.length ? <Button small variant="ghost" title="Undo" onPress={() => setVals({})} /> : null}
      </View>
    </Card>
  );
}

// ------------------------------------------------------------------ section
export function OpsSection({ tick }: P) {
  const { colors } = useTheme();
  const wide = useWide();
  const [n, setN] = useState(0);
  const d = useLoad<any>("/admin/ops/summary", [tick, n]);
  const [tab, setTab] = useState<"needs" | "jobs" | "how">("needs");
  const [stage, setStage] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  useEffect(() => { const t = setInterval(() => setN((x) => x + 1), 60000); return () => clearInterval(t); }, []);
  const reload = () => setN((x) => x + 1);

  if (d.error && !d.data) return <ErrorView message={d.error} onRetry={d.load} />;
  if (!d.data) return <Loading />;
  const s = d.data;
  const cases: any[] = s.cases || [];
  const selCase = cases.find((c) => c.request_id === sel) || (sel ? { request_id: sel, category: "", has_vendor_flow: false } : null);
  const shown = cases.filter((c) => !stage || c.stage === stage);
  const standards: Record<string, number> = Object.fromEntries((s.standards || []).map((r: any) => [r.key, r.value]));
  const needsUrgent = s.counts.urgent > 0;

  const needsList = (
    <View style={{ gap: space.sm }}>
      {s.needs_you.length ? s.needs_you.map((x: any) => <NeedCard key={x.key} n={x} onOpen={setSel} done={reload} />) : (
        <Empty icon="circle-check" title="All clear" text="Nothing needs you right now. Tez is handling the rest. Check In progress to see where each job is." />
      )}
    </View>
  );
  const jobsList = (
    <View style={{ gap: space.sm }}>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Chip label={`All (${cases.length})`} selected={!stage} onPress={() => setStage("")} testID="ops-stage-all" />
        {s.pipeline.filter((p: any) => p.count).map((p: any) => <Chip key={p.stage} label={`${STAGE[p.stage]} (${p.count})${p.late ? ` · ${p.late} late` : ""}`} selected={stage === p.stage} onPress={() => setStage(p.stage)} testID={`ops-stage-${p.stage}`} />)}
      </View>
      {shown.length ? shown.map((c) => <CaseRow key={c.request_id} c={c} selected={sel === c.request_id} onPress={() => setSel(c.request_id)} />) : <Empty icon="inbox" title="No active jobs" text="New Tez requests and vendor jobs appear here." />}
    </View>
  );
  const body = tab === "how" ? (
    <View style={{ gap: space.md }}>
      <Readiness items={s.readiness} />
      <Permissions a={s.agent} reload={reload} />
      <Playbook s={standards} />
      <Standards rows={s.standards} reload={reload} />
    </View>
  ) : null;

  const list = tab === "needs" ? needsList : jobsList;
  const detail = selCase ? <DetailPane key={selCase.request_id} c={selCase} /> : null;

  return (
    <View style={{ gap: space.md }} testID="admin-ops">
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Stat label="Needs you" value={s.counts.needs_you} sub={needsUrgent ? `${s.counts.urgent} urgent` : "nothing urgent"} tone={needsUrgent ? "danger" : s.counts.needs_you ? "warn" : "good"} onPress={() => setTab("needs")} testID="ops-stat-needs" />
        <Stat label="Active jobs" value={s.counts.active} sub={s.counts.tez_on_it ? `${s.counts.tez_on_it} Tez is on` : undefined} onPress={() => { setTab("jobs"); setStage(""); }} />
        <Stat label="Later than standard" value={s.counts.late} sub="waiting longer than the limits" tone={s.counts.late ? "warn" : "good"} onPress={() => setTab("jobs")} />
        <Stat label="Done this week" value={s.counts.done_7d} tone="good" />
      </View>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8, padding: space.sm, paddingHorizontal: space.md, borderRadius: radius.md, backgroundColor: s.agent.mode === "off" ? colors.warningSoft : colors.brandTertiary }}>
        <Icon name={(s.agent.mode === "off" ? "pause" : "bot") as any} size={16} color={s.agent.mode === "off" ? colors.warning : colors.brandPrimary} />
        <T v="small" style={{ flex: 1 }}>{s.agent.mode === "off" ? "Tez agent is paused. Nothing is being checked or suggested." : `Tez is on. In the last 24 hours it did ${s.agent.auto_24h} step(s) on its own${s.agent.pending ? `, and ${s.agent.pending} are waiting for you` : ""}.`}</T>
        <Pressable onPress={() => setTab("how")}><T v="small" weight="bold" color={colors.brandPrimary}>How Tez works</T></Pressable>
      </View>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        <Chip label={`Needs you (${s.counts.needs_you})`} selected={tab === "needs"} onPress={() => setTab("needs")} testID="ops-tab-needs" />
        <Chip label={`In progress (${cases.length})`} selected={tab === "jobs"} onPress={() => setTab("jobs")} testID="ops-tab-jobs" />
        <Chip label="How Tez works" selected={tab === "how"} onPress={() => setTab("how")} testID="ops-tab-how" />
      </View>
      {tab === "how" ? body : wide ? (
        <Split list={list} detail={detail} onClose={() => setSel(null)} title={selCase ? (selCase.category ? prettyCategory(selCase.category) : "Request") : ""} />
      ) : selCase ? (
        <View style={{ gap: space.sm }}><Button small variant="ghost" icon="chevron-left" title="Back" onPress={() => setSel(null)} style={{ alignSelf: "flex-start" }} testID="ops-back" />{detail}</View>
      ) : list}
    </View>
  );
}
