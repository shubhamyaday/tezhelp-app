import React, { useCallback, useEffect, useState } from "react";
import { View } from "react-native";

import { api, fmtDate, fmtDateTime } from "@/src/api";
import MessageThread from "@/src/components/MessageThread";
import SchedulePicker from "@/src/components/SchedulePicker";
import { PhotoStrip } from "@/src/components/Partner";
import { Stars } from "@/src/components/ReviewCard";
import { radius, space, useTheme } from "@/src/theme";
import { usePayment } from "@/src/usePayment";
import { Badge, Button, Card, Chip, Icon, Input, T, toast } from "@/src/ui";

const inr = (n: number) => `₹${Number(n).toLocaleString("en-IN")}`;
const TAGS: [string, string][] = [["punctual", "Punctual"], ["clean_work", "Clean work"], ["fair_price", "Fair price"], ["polite", "Polite"], ["explained_well", "Explained well"], ["needed_follow_up", "Needed follow-up"], ["late", "Late"]];
const fmtWindow = (s: any) => {
  const f = (iso: string) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", hour12: true });
  return `${new Date(s.start_at).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" })}, ${f(s.start_at)} to ${f(s.end_at)}`;
};
const STEPS = [["won", "Booked"], ["started", "Started"], ["work_done", "Done"], ["confirmed", "Confirmed"]] as const;

function Trust({ s }: { s: any }) {
  const { colors } = useTheme();
  const isNew = !s.rating || s.reviews < 3;
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: space.md, flexWrap: "wrap" }}>
      {isNew ? <Badge label={s.reviews ? `${s.rating} · ${s.reviews} review${s.reviews > 1 ? "s" : ""}` : "New on TezHelp"} /> : (
        <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}><Stars value={Math.round(s.rating)} size={14} /><T v="small" weight="bold">{s.rating}</T><T v="caption" color={colors.muted}>({s.reviews})</T></View>
      )}
      <T v="caption" color={colors.muted}>{s.completion_rate != null ? `${s.completion_rate}% jobs completed` : "No jobs yet"}</T>
    </View>
  );
}

function QuoteCard({ q, rec, onPay, busy }: { q: any; rec: boolean; onPay: () => void; busy: boolean }) {
  const { colors } = useTheme();
  return (
    <Card testID={`quote-${q.lead_id}`} style={{ gap: space.sm, borderWidth: rec ? 2 : 1, borderColor: rec ? colors.brandPrimary : colors.border, opacity: q.expired ? 0.55 : 1 }}>
      <View style={{ flexDirection: "row", alignItems: "flex-start", gap: space.sm }}>
        <View style={{ flex: 1, gap: 4 }}>
          <T v="h3">{q.vendor_name}</T>
          <View style={{ flexDirection: "row", gap: 6, flexWrap: "wrap" }}>{(q.tags || []).map((t: string) => <Badge key={t} label={t} status={t === "Recommended" ? "active" : undefined} />)}</View>
        </View>
        <View style={{ alignItems: "flex-end" }}>
          <T v="h2">{inr(q.price_inr)}</T>
          <T v="caption" color={colors.muted}>all-in</T>
        </View>
      </View>
      <Trust s={q.stats} />
      <View style={{ gap: 2 }}>
        <T v="label" color={colors.muted}>INCLUDED</T><T v="small">{q.scope_included}</T>
        {q.scope_excluded ? <><T v="label" color={colors.muted} style={{ marginTop: 4 }}>NOT INCLUDED</T><T v="small">{q.scope_excluded}</T></> : null}
      </View>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
        <Icon name="shield-check" size={14} color={colors.success} /><T v="caption" color={colors.success}>{q.redo_hours}-hour re-do included</T>
        {q.available_from ? <T v="caption" color={colors.muted}>· Can start {q.available_from}</T> : null}
      </View>
      <Button title={q.expired ? "Quote expired" : `Pay ${inr(q.price_inr)} & book`} disabled={q.expired} loading={busy} onPress={onPay} testID={`quote-pay-${q.lead_id}`} />
      {!q.expired && q.valid_until ? <T v="caption" color={colors.muted}>Valid until {fmtDateTime(q.valid_until)}</T> : null}
    </Card>
  );
}

const XLABEL: Record<string, string> = { paid: "Approved and paid", declined: "You declined this", rejected: "Not offered", cancelled: "Cancelled" };

/** Extra work the provider asks for on site. Tez shows how it compares with the original price; the customer decides and pays. */
function JobExtras({ job, reload }: { job: any; reload: () => void }) {
  const { colors } = useTheme();
  const [list, setList] = useState<any[]>([]);
  const [busy, setBusy] = useState("");
  const { pay, element } = usePayment();
  const live = job.status === "started";
  const load = useCallback(async () => { try { setList(await api(`/te/jobs/${job.lead_id}/extras`)); } catch { /* keep what we have */ } }, [job.lead_id]);
  useEffect(() => { load(); if (!live) return; const t = setInterval(load, 15000); return () => clearInterval(t); }, [load, live]);
  const approve = async (xid: string) => {
    setBusy(xid);
    try {
      const r = await api(`/te/jobs/${job.lead_id}/extras/${xid}/approve`, { method: "POST" });
      const out = await pay(r.payment);
      if (out.status === "paid") toast("Paid. Your provider can go ahead."); else if (out.status === "failed") toast(out.reason || "Payment failed", "error");
      await load(); reload();
    } catch (e: any) { toast(e.message, "error"); load(); } finally { setBusy(""); }
  };
  const decline = async (xid: string) => { try { await api(`/te/jobs/${job.lead_id}/extras/${xid}/decline`, { method: "POST", body: { reason: "" } }); toast("Declined"); load(); } catch (e: any) { toast(e.message, "error"); } };
  const shown = list.filter((x) => x.status !== "cancelled");
  if (!shown.length) return null;
  return (
    <>
      {shown.map((x) => {
        const c = x.comparison || {};
        const tone = c.verdict === "fair" ? colors.success : colors.warning;
        return (
          <Card key={x.id} style={{ gap: space.sm, borderColor: x.status === "pending_customer" ? colors.brandPrimary : colors.border }} testID={`job-extra-${x.id}`}>
            <T v="h3">{x.status === "pending_customer" ? "Extra work needs your approval" : "Extra work"}</T>
            <T>{x.title}{x.note ? ` · “${x.note}”` : ""}</T>
            <T v="h3">{inr(x.customer_price_inr)}</T>
            {c.original_inr ? <T v="small" color={colors.muted}>Original job {inr(c.original_inr)}{c.ratio ? ` · this is ${Math.round(c.ratio * 100)}% more` : ""}{c.typical_inr ? ` · similar extras usually ${inr(c.typical_inr)}` : ""}</T> : null}
            {c.text ? <T v="small" color={tone}>Tez: {c.text}</T> : null}
            {c.ai_note ? <T v="small" color={colors.muted}>{c.ai_note}</T> : null}
            {x.status === "pending_customer" ? (
              <View style={{ flexDirection: "row", gap: space.sm }}>
                <Button title={`Approve & pay ${inr(x.customer_price_inr)}`} loading={busy === x.id} onPress={() => approve(x.id)} style={{ flex: 2 }} testID={`job-extra-approve-${x.id}`} />
                <Button variant="outline" title="Decline" onPress={() => decline(x.id)} style={{ flex: 1 }} testID={`job-extra-decline-${x.id}`} />
              </View>
            ) : <T v="small" color={x.status === "paid" ? colors.success : colors.muted}>{XLABEL[x.status] || x.status}</T>}
          </Card>
        );
      })}
      {element}
    </>
  );
}

/** The 24-hour warranty. Tez asks what's wrong and suggests what usually fixes it; only if it's still wrong does a free visit get booked. */
function Warranty({ job, reload }: { job: any; reload: () => void }) {
  const { colors } = useTheme();
  const [info, setInfo] = useState<any>(null);
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState<any>(null);
  const [details, setDetails] = useState("");
  const [done, setDone] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api(`/te/jobs/${job.lead_id}/warranty`).then(setInfo).catch(() => {}); }, [job.lead_id, job.status]);
  const run = async (fn: () => Promise<any>) => { setBusy(true); try { await fn(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); } };
  const pick = (code: string) => run(async () => setStep(await api(`/te/jobs/${job.lead_id}/warranty/start`, { body: { issue: code, details: details.trim() } })));
  const answer = (fixed: boolean) => run(async () => { const r = await api(`/te/jobs/${job.lead_id}/warranty/answer`, { body: { fixed, details: details.trim() } }); setDone(r); if (!fixed) reload(); });
  if (!info?.window?.open && !done) return null;
  if (done?.state === "resolved") return <Card tone="sage"><T>{done.message}</T></Card>;
  if (done?.state === "escalated") return <Card tone="sage" testID="warranty-booked"><T v="h3">Free re-visit arranged</T><T>{done.scheduled ? `${job.vendor_name} will come back ${done.scheduled}.` : "TezHelp will confirm a time with you shortly."}</T></Card>;
  if (!open) return (
    <View style={{ gap: 4 }}>
      <Button small variant="outline" title="Something's not right? Ask Tez" onPress={() => setOpen(true)} testID="job-warranty" />
      <T v="caption" color={colors.muted}>{V_HOURS(info)}-hour warranty · {Math.floor(info.window.hours_left)}h left. If Tez can't fix it, a free re-visit is booked for you.</T>
    </View>
  );
  return (
    <View style={{ gap: space.sm }} testID="job-warranty-flow">
      {!step ? (
        <>
          <T v="h3">What's wrong?</T>
          <Input label="Tell Tez more (optional)" value={details} onChangeText={setDetails} multiline maxLength={400} />
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
            {info.issues.map((i: any) => <Chip key={i.code} label={i.label} onPress={() => pick(i.code)} testID={`warranty-issue-${i.code}`} />)}
          </View>
        </>
      ) : (
        <>
          <T v="h3">Tez suggests</T>
          {step.tips.map((t: string, k: number) => <T key={k} v="small">• {t}</T>)}
          <T weight="semibold">{step.question}</T>
          <View style={{ flexDirection: "row", gap: space.sm }}>
            {step.can_skip ? <Button small title="Book a free re-visit" loading={busy} onPress={() => answer(false)} testID="warranty-revisit" /> : (
              <>
                <Button small variant="secondary" title="Yes, fixed" loading={busy} onPress={() => answer(true)} testID="warranty-fixed" />
                <Button small title="No, still wrong" loading={busy} onPress={() => answer(false)} testID="warranty-not-fixed" />
              </>
            )}
          </View>
        </>
      )}
    </View>
  );
}
const V_HOURS = (i: any) => i?.hours || 24;

function Job({ job, reload }: { job: any; reload: () => void }) {
  const { colors } = useTheme();
  const [busy, setBusy] = useState("");
  const [rating, setRating] = useState(0);
  const [tags, setTags] = useState<string[]>([]);
  const [comment, setComment] = useState("");
  const [redo, setRedo] = useState(false);
  const [reason, setReason] = useState("");
  const [picking, setPicking] = useState(false);
  const [cancel, setCancel] = useState<any>(null);
  const [why, setWhy] = useState("");
  const openCancel = async () => { try { setCancel(await api(`/te/jobs/${job.lead_id}/cancel-terms`)); } catch (e: any) { toast(e.message, "error"); } };
  const call = async (key: string, path: string, body: any, ok: string) => {
    setBusy(key);
    try { await api(`/te/jobs/${job.lead_id}/${path}`, { method: "POST", body }); toast(ok); setPicking(false); setCancel(null); reload(); }
    catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };
  const idx = job.status === "redo_requested" ? 1 : STEPS.findIndex(([k]) => k === job.status);
  return (
    <View style={{ gap: space.md }} testID="vendor-job">
      <Card style={{ gap: space.sm }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
          <T v="h3" style={{ flex: 1 }}>{job.vendor_name}</T>
          <Badge label={job.booking_code} />
        </View>
        <Trust s={job.stats} />
        <View style={{ flexDirection: "row", gap: 4, marginTop: 4 }}>
          {STEPS.map(([k, l], i) => (
            <View key={k} style={{ flex: 1, gap: 4 }}>
              <View style={{ height: 4, borderRadius: 2, backgroundColor: i <= idx ? colors.brandPrimary : colors.border }} />
              <T v="caption" color={i <= idx ? colors.onSurface : colors.muted}>{l}</T>
            </View>
          ))}
        </View>
        {job.status === "redo_requested" ? <T v="small" color={colors.warning}>Warranty visit arranged. {job.vendor_name} has been asked to come back{job.schedule ? `: ${fmtWindow(job.schedule)}` : ", TezHelp will confirm the time"}.</T> : null}
        <T v="small">{job.paid ? `Paid ${inr(job.price_inr)}` : "Booked"} · {job.scope_included}</T>
        {job.crew_name ? <T v="small" testID="job-crew">{job.crew_name} from {job.vendor_name} is doing this job{job.progress && job.progress !== "assigned" ? ` · ${String(job.progress).replace(/_/g, " ")}` : ""}.</T> : null}
      </Card>

      <JobExtras job={job} reload={reload} />
      {(job.photos || []).length ? <PhotoStrip photos={job.photos} testID="job-photos" /> : null}
      {["won", "redo_requested"].includes(job.status) ? (
        <Card style={{ gap: space.sm }} testID="job-schedule">
          <T v="h3">Visit time</T>
          {job.schedule ? <T testID="job-schedule-time" weight="bold">{fmtWindow(job.schedule)}</T> : <T color={colors.warning}>No time agreed yet. Pick one below.</T>}
          {job.proposal ? (
            job.proposal.by === "vendor" ? (
              <View style={{ gap: space.sm }} testID="job-proposal">
                <T>{job.vendor_name} proposed {fmtWindow(job.proposal)}.</T>
                <View style={{ flexDirection: "row", gap: space.sm }}>
                  <Button small title="Accept" loading={busy === "ok"} onPress={() => call("ok", "schedule/respond", { accept: true }, "Time confirmed")} testID="job-proposal-accept" />
                  <Button small variant="outline" title="Can't do it" loading={busy === "no"} onPress={() => call("no", "schedule/respond", { accept: false }, "Declined. Suggest another time.")} testID="job-proposal-decline" />
                </View>
              </View>
            ) : <T color={colors.muted}>You proposed {fmtWindow(job.proposal)}. Waiting for {job.vendor_name} to confirm.</T>
          ) : null}
          {picking ? <SchedulePicker slotsPath={`/te/jobs/${job.lead_id}/slots`} busy={busy === "sch"} onPick={(date, time) => call("sch", "schedule", { date, time }, "Sent to your provider")} /> : <Button small variant="secondary" title={job.schedule ? "Ask to reschedule" : "Suggest a time"} onPress={() => setPicking(true)} testID="job-schedule-open" style={{ alignSelf: "flex-start" }} />}
        </Card>
      ) : null}

      {["won", "started", "redo_requested", "work_done"].includes(job.status) ? <MessageThread path={`/te/leads/${job.lead_id}/messages`} me="customer" title="Message your provider" hint="Tez can also pass your details on for you. Replies show here." /> : null}

      {job.status === "won" ? (
        <Card tone="sage" style={{ gap: space.sm, alignItems: "center" }} testID="job-otp-card">
          <T v="label" color={colors.muted}>YOUR START CODE</T>
          {job.otp ? <T v="h1" testID="job-otp" style={{ letterSpacing: 8, fontSize: 36 }}>{job.otp}</T> : <T color={colors.warning}>{job.otp_locked ? "Locked after too many wrong tries." : "This code has expired."}</T>}
          <T v="small" color={colors.muted} style={{ textAlign: "center" }}>Give this code to {job.vendor_name} only when they arrive at your home. The work starts once they enter it.</T>
          <Button small variant="secondary" title="Get a new code" loading={busy === "otp"} onPress={() => call("otp", "otp/regenerate", {}, "New code ready")} testID="job-otp-new" />
        </Card>
      ) : null}

      {["work_done", "confirmed"].includes(job.status) ? (
        <Card style={{ gap: space.md }}>
          <T v="h3">{job.status === "confirmed" ? "Work confirmed" : "The work is done"}</T>
          {job.can_confirm ? <Button title="Confirm the work is complete" loading={busy === "cf"} onPress={() => call("cf", "confirm", {}, "Thanks for confirming")} testID="job-confirm" /> : null}
          {job.can_feedback ? (
            <View style={{ gap: space.sm }} testID="job-feedback">
              <T v="label" color={colors.muted}>HOW WAS IT?</T>
              <Stars value={rating} size={28} onChange={setRating} testID="job-rating" />
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
                {TAGS.map(([k, l]) => <Chip key={k} label={l} selected={tags.includes(k)} onPress={() => setTags((t) => (t.includes(k) ? t.filter((x) => x !== k) : [...t, k]))} />)}
              </View>
              <Input label="Comment (optional)" value={comment} onChangeText={setComment} multiline maxLength={500} />
              <Button small variant="secondary" title="Send feedback" disabled={!rating} loading={busy === "fb"} onPress={() => call("fb", "feedback", { rating, tags, comment }, "Thanks for your feedback")} testID="job-feedback-send" />
            </View>
          ) : job.feedback ? <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}><Stars value={job.feedback.rating} size={16} /><T v="small" color={colors.muted}>Thanks for your feedback</T></View> : null}
          {job.can_redo ? <Warranty job={job} reload={reload} /> : null}
        </Card>
      ) : null}

      {job.can_cancel ? (
        cancel ? (
          <Card style={{ gap: space.sm }} testID="job-cancel-card">
            <T v="h3">Cancel this booking?</T>
            <T>{cancel.free ? `Free to cancel. You'll get ${inr(cancel.refund_inr)} back.` : `Cancelling this close to the visit has a ${inr(cancel.fee_inr)} fee. You'd get ${inr(cancel.refund_inr)} back.`}</T>
            <T v="caption" color={colors.muted}>Cancellation is free until {cancel.free_until_hours_before} hours before the visit. Refunds are approved by the TezHelp team and go to your original payment method.</T>
            <Input label="Reason" value={why} onChangeText={setWhy} multiline testID="job-cancel-reason" />
            <View style={{ flexDirection: "row", gap: space.sm }}>
              <Button small variant="danger" title="Cancel booking" disabled={why.trim().length < 5} loading={busy === "cx"} onPress={() => call("cx", "cancel", { reason: why.trim() }, "Booking cancelled")} testID="job-cancel-confirm" />
              <Button small variant="ghost" title="Keep it" onPress={() => setCancel(null)} />
            </View>
          </Card>
        ) : <Button small variant="ghost" title="Cancel booking" onPress={openCancel} testID="job-cancel" style={{ alignSelf: "flex-start" }} />
      ) : null}

      {job.events?.length ? (
        <Card style={{ gap: 2 }}>
          <T v="h3">Progress</T>
          {job.events.map((e: any, i: number) => <T key={i} v="caption" color={colors.muted}>{fmtDateTime(e.at)} · {e.summary}</T>)}
        </Card>
      ) : null}
    </View>
  );
}

/** Quotes from vetted providers for a request, side by side; once one is paid, the booked job with its start code, feedback and re-do. */
export default function VendorOffers({ requestId }: { requestId: string }) {
  const { colors } = useTheme();
  const [data, setData] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const { pay, element } = usePayment();
  const load = useCallback(async () => { try { setData(await api(`/te/requests/${requestId}/quotes`)); } catch { setData({ quotes: [], job: null, waiting: 0 }); } }, [requestId]);
  useEffect(() => { load(); }, [load]);
  if (!data || (!data.quotes.length && !data.job && !data.waiting && !(data.closed || []).length)) return null;

  const buy = async (leadId: string) => {
    setBusy(leadId);
    try {
      const r = await api(`/te/quotes/${leadId}/pay`, { method: "POST" });
      const out = await pay(r.payment);
      if (out.status === "paid") { toast("Booked. Your start code is ready."); await load(); }
      else if (out.status === "failed") toast(out.reason || "Payment failed", "error");
    } catch (e: any) { toast(e.message, "error"); await load(); } finally { setBusy(""); }
  };

  if (data.job) return <><Job job={data.job} reload={load} />{element}</>;
  const closed = (data.closed || []) as any[];
  const rec = data.quotes.find((q: any) => q.lead_id === data.recommended);
  return (
    <View style={{ gap: space.md }} testID="vendor-offers">
      {closed.map((c, i) => (
        <Card key={i} tone="sage" style={{ gap: 4 }} testID="job-closed">
          <T v="h3">{c.status === "cancelled" ? "You cancelled this booking" : c.status === "no_show" ? `${c.vendor_name} didn't turn up` : `${c.vendor_name} cancelled`}</T>
          {c.refund && c.refund.status !== "none" ? <T v="small">{c.refund.status === "refunded" ? `Refunded ${inr(c.refund.amount_inr)}.` : `Refund of ${inr(c.refund.due_inr)} is with the TezHelp team for approval.`}{c.refund.fee_inr ? ` (cancellation fee ${inr(c.refund.fee_inr)} kept)` : ""}</T> : null}
          {data.reopened ? <T v="small" color={colors.muted}>Your other quotes are available again below.</T> : null}
        </Card>
      ))}
      {data.quotes.length ? (
      <View style={{ gap: 2 }}>
        <T v="h2">Quotes from verified providers</T>
        <T v="small" color={colors.muted}>Every provider is vetted by TezHelp. Prices include TezHelp's fee, and the work comes with a {data.quotes[0]?.redo_hours || 24}-hour re-do.</T>
      </View>
      ) : null}
      {data.waiting ? <T v="small" color={colors.muted}>{data.waiting} more provider{data.waiting > 1 ? "s are" : " is"} preparing a quote. You can wait or book now.</T> : null}
      {rec ? (
        <Card tone="sage" style={{ flexDirection: "row", gap: space.md }} testID="quote-recommendation">
          <Icon name="sparkles" size={20} color={colors.brandPrimary} />
          <View style={{ flex: 1 }}>
            <T weight="bold">Tez suggests {rec.vendor_name}</T>
            <T v="small" color={colors.muted}>{data.reasons.join(", ")}. It's your call.</T>
          </View>
        </Card>
      ) : null}
      {data.quotes.map((q: any) => <QuoteCard key={q.lead_id} q={q} rec={q.lead_id === data.recommended} busy={busy === q.lead_id} onPay={() => buy(q.lead_id)} />)}
      {element}
    </View>
  );
}
