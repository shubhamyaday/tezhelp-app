import React, { useEffect, useState } from "react";
import { View } from "react-native";

import { api } from "@/src/api";
import { PIECE_GRAMS, SERVICE, SPEED, isPiece, speedsOf, istTime, kgText, rupees, usePoll } from "@/src/laundry/kit";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Chip, ErrorView, Input, Loading, T, toast } from "@/src/ui";

const TABS: [string, string][] = [["slots", "Pickup slots"], ["cancel", "Cancellation"], ["reschedule", "Reschedule"], ["refunds", "Refunds & claims"], ["ambassadors", "Ambassadors"], ["ordering", "Ordering"], ["reviews", "Reviews & social"]];
const rs = (v: string) => Math.round(Number(v || 0) * 100);
const inRs = (p: any) => String(Math.round(Number(p || 0)) / 100);

/** Save part of the config. Every change is written to the audit log by the server. */
async function save(body: any, ok = "Saved") {
  try { await api("/laundry/admin/config", { method: "PUT", body }); toast(ok); return true; } catch (e: any) { toast(e.message, "error"); return false; }
}

function Field({ label, value, set, hint, id, unit, wide }: { label: string; value: string; set: (v: string) => void; hint?: string; id: string; unit?: string; wide?: boolean }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexGrow: 1, flexBasis: wide ? 260 : 150, gap: 2 }}>
      <Input label={unit ? `${label} (${unit})` : label} value={value} onChangeText={set} keyboardType="numeric" testID={id} />
      {hint ? <T v="caption" color={colors.muted}>{hint}</T> : null}
    </View>
  );
}

function Rules({ title, rows }: { title: string; rows: [string, string][] }) {
  const { colors } = useTheme();
  return (
    <Card style={{ gap: space.sm }}>
      <T v="h3">{title}</T>
      {rows.map(([a, b]) => (
        <View key={a} style={{ gap: 1 }}><T weight="bold">{a}</T><T color={colors.muted}>{b}</T></View>
      ))}
    </Card>
  );
}

// ---------------------------------------------------------------- pickup & drop charge
function MinWeightCard({ cfg, reload }: { cfg: any; reload: () => void }) {
  const { colors } = useTheme();
  const [kg, setKg] = useState<Record<string, string>>(() => {
    const o: Record<string, string> = {};
    for (const sv of ["wash_fold", "wash_iron", "iron_piece"]) for (const sp of speedsOf(sv)) o[`${sv}.${sp}`] = String((cfg.min_order_grams?.[sv]?.[sp] ?? 5000) / (isPiece(sv) ? PIECE_GRAMS : 1000));
    return o;
  });
  const body = () => {
    const f: any = { wash_fold: {}, wash_iron: {}, iron_piece: {} };
    for (const k of Object.keys(kg)) { const [sv, sp] = k.split("."); f[sv][sp] = isPiece(sv) ? Math.round(Number(kg[k] || 0)) * PIECE_GRAMS : Math.round(Number(kg[k] || 0) * 1000); }
    return { min_order_grams: f };
  };
  return (
    <Card style={{ gap: space.md }} testID="min-weight-card">
      <T v="h3">Minimum order</T>
      <T color={colors.muted}>Pickup and delivery are free on every order. Customers cannot book below the weight set here for each service and speed, and the booking screen starts at it. A load that weighs less when the Pro weighs it is billed at this weight. Ironing is counted in pieces.</T>
      <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
        {Object.keys(kg).map((k) => {
          const [sv, sp] = k.split(".");
          return <Field key={k} id={`min-kg-${sv}-${sp}`} label={`${(SERVICE as any)[sv]} · ${(SPEED as any)[sp]}`} unit={isPiece(sv) ? "minimum pieces" : "minimum kg"} value={kg[k]} set={(v) => setKg({ ...kg, [k]: v })} wide />;
        })}
      </View>
      <Button testID="min-save" title="Save minimums" onPress={async () => { if (await save(body(), "Minimums saved")) reload(); }} />
    </Card>
  );
}

// ---------------------------------------------------------------- pickup slots
function SlotsTab({ cfg, reload }: { cfg: any; reload: () => void }) {
  const { colors } = useTheme();
  const off: Record<string, string[]> = cfg.slots_off || { next_day: [], express: [] };
  const [busy, setBusy] = useState("");
  const [f, setF] = useState({ advance: String(cfg.advance_days), lead: String(cfg.dispatch_lead_hours), nd: cfg.cutoff.next_day, ex: cfg.cutoff.express });
  const toggle = async (speed: string, start: string) => {
    const cur = off[speed] || [];
    setBusy(speed + start);
    if (await save({ slots_off: { ...off, [speed]: cur.includes(start) ? cur.filter((x) => x !== start) : [...cur, start] } }, cur.includes(start) ? "Slot switched on" : "Slot switched off")) reload();
    setBusy("");
  };
  return (
    <View style={{ gap: space.lg }} testID="slots-card">
      <T color={colors.muted}>Switch a slot off when you cannot cover it, for example when too few Pros are free. Customers still see it, greyed out as "Not available", and nobody can book it. A switch applies to that time on every day until you switch it back on.</T>
      {Object.entries(cfg.slots as Record<string, string[][]>).map(([speed, list]) => (
        <Card key={speed} style={{ gap: space.sm }}>
          <T v="h3">{(SPEED as any)[speed] || speed}</T>
          <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
            {list.map(([s, e]) => {
              const on = !(off[speed] || []).includes(s);
              return <Chip key={s} testID={`slot-${speed}-${s}`} label={`${s} – ${e}  ${on ? "ON" : "OFF"}`} selected={on} onPress={() => (busy ? undefined : toggle(speed, s))} />;
            })}
          </View>
        </Card>
      ))}
      <MinWeightCard cfg={cfg} reload={reload} />
      <Card style={{ gap: space.md }}>
        <T v="h3">Booking window</T>
        <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
          <Field id="set-advance" label="Book up to" unit="days ahead" value={f.advance} set={(v) => setF({ ...f, advance: v })} hint="Today plus this many days" />
          <Field id="set-lead" label="Pros see an order" unit="hours before pickup" value={f.lead} set={(v) => setF({ ...f, lead: v })} hint="Orders booked further ahead wait until then" wide />
        </View>
        <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
          <View style={{ flexGrow: 1, flexBasis: 200 }}><Input label="Next-day: book tomorrow's pickup until (24 h)" value={f.nd} onChangeText={(v) => setF({ ...f, nd: v })} placeholder="23:55" testID="set-cut-nd" /></View>
          <View style={{ flexGrow: 1, flexBasis: 200 }}><Input label="Express: book today's pickup until (24 h)" value={f.ex} onChangeText={(v) => setF({ ...f, ex: v })} placeholder="11:00" testID="set-cut-ex" /></View>
        </View>
        <Button testID="set-save-window" title="Save booking window" onPress={async () => { if (await save({ advance_days: Number(f.advance), dispatch_lead_hours: Number(f.lead), cutoff: { next_day: f.nd.trim(), express: f.ex.trim() } }, "Booking window saved")) reload(); }} />
      </Card>
    </View>
  );
}

// ---------------------------------------------------------------- cancellation
function CancelTab({ cfg, reload }: { cfg: any; reload: () => void }) {
  const { colors } = useTheme();
  const c = cfg.cancel;
  const [until, setUntil] = useState<string>(c.until);
  const [hours, setHours] = useState(String(c.free_hours));
  const [fee, setFee] = useState(inRs(c.fee));
  const feeP = rs(fee);
  const sentence = `A customer can cancel ${until === "booked" ? "until a Pro accepts the order" : "until the pickup starts"}. ` +
    (feeP > 0 ? `Cancelling less than ${Number(hours) || 0} hours before pickup costs ${rupees(feeP)}, taken from the refund. Earlier than that it is free.` : "It is free. Everything the customer paid goes back to their wallet.");
  return (
    <View style={{ gap: space.lg }}>
      <Card style={{ gap: space.md }}>
        <T v="h3">When a customer can cancel</T>
        <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
          <Chip testID="cancel-until-booked" label="Until a Pro accepts" selected={until === "booked"} onPress={() => setUntil("booked")} />
          <Chip testID="cancel-until-assigned" label="Until pickup starts" selected={until === "assigned"} onPress={() => setUntil("assigned")} />
        </View>
        <T v="h3">Cancellation fee</T>
        <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
          <Field id="cancel-fee" label="Fee" unit="₹, 0 = none" value={fee} set={setFee} hint="Taken from the refund, never more than was paid" />
          <Field id="cancel-hours" label="Free until" unit="hours before pickup" value={hours} set={setHours} hint="Closer to pickup than this, the fee applies" wide />
        </View>
        <Card tone="sage" style={{ gap: 2 }}><T v="caption" weight="bold" color={colors.muted}>WHAT CUSTOMERS GET</T><T testID="cancel-sentence">{sentence}</T></Card>
        <Button testID="cancel-save" title="Save cancellation rules" onPress={async () => { if (await save({ cancel: { until, free_hours: Number(hours) || 0, fee: feeP } }, "Cancellation rules saved")) reload(); }} />
        {feeP > 0 ? <T v="caption" color={colors.muted}>A cancellation fee is not charged GST in the books. Check with your CA before turning this on, and update the refund policy text under Policies so it matches.</T> : null}
      </Card>
      <Rules title="What happens when an order is cancelled" rows={[
        ["Money", "What the customer paid, including the Trust & Safety Fee and any pickup & drop charge, goes back to their wallet, less any cancellation fee above. Wallet money can be used on the next order."],
        ["Coupon", "A coupon used on the order is given back, so it counts as unused."],
        ["Pro", "An assigned Pro is told the job is cancelled. Any open job offers are withdrawn."],
        ["After pickup", "The customer cannot cancel in the app. They contact support, and you can cancel or refund from the order in Orders & dispatch. Admin cancellations never charge a fee."],
      ]} />
    </View>
  );
}

// ---------------------------------------------------------------- reschedule
function RescheduleTab({ cfg, reload }: { cfg: any; reload: () => void }) {
  const { colors } = useTheme();
  const r = cfg.reschedule;
  const [on, setOn] = useState<boolean>(r.enabled);
  const [times, setTimes] = useState(String(r.max_times));
  const [hours, setHours] = useState(String(r.min_hours));
  return (
    <View style={{ gap: space.lg }}>
      <Card style={{ gap: space.md }}>
        <T v="h3">Customers changing their pickup time</T>
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <Chip testID="resched-on" label="Allowed" selected={on} onPress={() => setOn(true)} />
          <Chip testID="resched-off" label="Not allowed" selected={!on} onPress={() => setOn(false)} />
        </View>
        <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
          <Field id="resched-times" label="Up to" unit="times per order" value={times} set={setTimes} />
          <Field id="resched-hours" label="Allowed until" unit="hours before pickup" value={hours} set={setHours} hint="Closer to pickup than this, the time cannot change" wide />
        </View>
        <Card tone="sage" style={{ gap: 2 }}>
          <T v="caption" weight="bold" color={colors.muted}>WHAT CUSTOMERS GET</T>
          <T>{on ? `A "Change pickup time" button on their order, up to ${Number(times) || 0} times, until ${Number(hours) || 0} hours before pickup.` : "No change button. They would need to cancel and book again."}</T>
        </Card>
        <Button testID="resched-save" title="Save reschedule rules" onPress={async () => { if (await save({ reschedule: { enabled: on, max_times: Number(times) || 0, min_hours: Number(hours) || 0 } }, "Reschedule rules saved")) reload(); }} />
      </Card>
      <Rules title="What happens when a pickup is rescheduled" rows={[
        ["New time", "The customer can only pick an open slot, the same ones they see when booking. Slots you switched off cannot be chosen."],
        ["Pro", "If a Pro had already accepted, the job is released, they are told, and the order is offered again for the new time."],
        ["Price", "Nothing changes in the price or payment. Delivery moves with the new pickup."],
        ["Alert", "You get an email each time a customer reschedules, and it shows in the order history."],
      ]} />
    </View>
  );
}

// ---------------------------------------------------------------- refunds and claims
function RefundsTab({ cfg, reload }: { cfg: any; reload: () => void }) {
  const [f, setF] = useState({ window: String(cfg.problem_window_hours), cap: inRs(cfg.claim_order_cap), mult: String(cfg.claim_item_multiple), late: inRs(cfg.late_credit), ref: inRs(cfg.referral_credit) });
  return (
    <View style={{ gap: space.lg }}>
      <Card style={{ gap: space.md }}>
        <T v="h3">Problems, claims and credits</T>
        <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
          <Field id="ref-window" label="Customer can report a problem for" unit="hours after delivery" value={f.window} set={(v) => setF({ ...f, window: v })} wide />
          <Field id="ref-cap" label="Most a claim can pay per order" unit="₹" value={f.cap} set={(v) => setF({ ...f, cap: v })} wide />
        </View>
        <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
          <Field id="ref-mult" label="Item claim: up to" unit="× its wash price" value={f.mult} set={(v) => setF({ ...f, mult: v })} hint="Cap for one damaged or lost item" wide />
          <Field id="ref-late" label="Credit if delivery is late" unit="₹" value={f.late} set={(v) => setF({ ...f, late: v })} />
          <Field id="ref-referral" label="Referral credit" unit="₹" value={f.ref} set={(v) => setF({ ...f, ref: v })} />
        </View>
        <Button testID="ref-save" title="Save" onPress={async () => { if (await save({ problem_window_hours: Number(f.window), claim_order_cap: rs(f.cap), claim_item_multiple: Number(f.mult), late_credit: rs(f.late), referral_credit: rs(f.ref) }, "Saved")) reload(); }} />
      </Card>
      <Rules title="How refunds work" rows={[
        ["Where refunds go", "Always to the customer's TezHelp wallet, never back to the card or UPI. The customer can spend it on the next order."],
        ["Cancelled before pickup", "Everything paid, less any cancellation fee (see Cancellation)."],
        ["Delivered late", "An automatic wallet credit, plus the express premium back on late express orders."],
        ["Damage or loss", "The customer reports it in the app with photos. You review it under Claims, and an upheld claim is paid within the cap above."],
        ["Anything else", "Give a credit or a refund from the order in Orders & dispatch. Both go to the wallet and are written to the money ledger and audit log."],
      ]} />
    </View>
  );
}

// ---------------------------------------------------------------- ambassadors
const SVCS = ["wash_fold", "wash_iron"];

function AmbassadorsTab({ cfg, reload }: { cfg: any; reload: () => void }) {
  const { colors } = useTheme();
  // The app can be live a few minutes before the server update that adds the program: say so instead of failing.
  if (!cfg.ambassador) return <Card style={{ gap: space.sm }} testID="ambassadors-waiting"><T v="h3">Ambassador program</T><T color={colors.muted}>The server is still updating to the version with the Ambassador program. Wait a few minutes, then reload this page.</T><Button title="Reload" onPress={reload} /></Card>;
  return <AmbassadorsBody cfg={cfg} reload={reload} />;
}

function AmbassadorsBody({ cfg, reload }: { cfg: any; reload: () => void }) {
  const { colors } = useTheme();
  const pa = cfg.ambassador;
  const list = usePoll<any>("/laundry/admin/ambassadors", [cfg], 30);
  const [on, setOn] = useState<boolean>(pa.enabled);
  const [days, setDays] = useState(String(pa.valid_days));
  const [kg, setKg] = useState<Record<string, string>>({ wash_fold: String(pa.free_grams.wash_fold / 1000), wash_iron: String(pa.free_grams.wash_iron / 1000) });
  const [rate, setRate] = useState<Record<string, string>>({ wash_fold: inRs(pa.rate.wash_fold), wash_iron: inRs(pa.rate.wash_iron) });
  const [mobile, setMobile] = useState("");
  const [addDays, setAddDays] = useState("");
  const [busy, setBusy] = useState("");
  const act = async (path: string, body: any, ok: string) => {
    setBusy(path);
    try { await api(path, { method: "POST", body }); toast(ok); await list.reload(); return true; } catch (e: any) { toast(e.message, "error"); return false; } finally { setBusy(""); }
  };
  const rows: any[] = list.data?.ambassadors || [];
  return (
    <View style={{ gap: space.lg }} testID="ambassadors-tab">
      <Card style={{ gap: space.md }}>
        <T v="h3">Ambassador program</T>
        <T color={colors.muted}>Selected customers get free next-day kilos every calendar month, then a lower price per kilo. It covers next-day orders only; express is charged at the regular price. It cannot be combined with a coupon. The free kilos and the price cut are TezHelp's cost and show under Discount spend. The Pro is paid on the full regular price.</T>
        <View style={{ flexDirection: "row", gap: space.sm }}>
          <Chip testID="amb-on" label="Program ON" selected={on} onPress={() => setOn(true)} />
          <Chip testID="amb-off" label="Program OFF" selected={!on} onPress={() => setOn(false)} />
        </View>
        <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
          {SVCS.map((sv) => <Field key={`f${sv}`} id={`amb-kg-${sv}`} label={`Free each month · ${(SERVICE as any)[sv]}`} unit="kg" value={kg[sv]} set={(v) => setKg({ ...kg, [sv]: v })} wide />)}
        </View>
        <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
          {SVCS.map((sv) => <Field key={`r${sv}`} id={`amb-rate-${sv}`} label={`After the free kilos · ${(SERVICE as any)[sv]}`} unit="₹ per kg" value={rate[sv]} set={(v) => setRate({ ...rate, [sv]: v })} wide />)}
        </View>
        <Field id="amb-days" label="A new ambassador stays one for" unit="days" value={days} set={setDays} hint="You can set a different length when you add someone, and extend later" wide />
        <Button testID="amb-save" title="Save program" onPress={async () => { if (await save({ ambassador: { enabled: on, valid_days: Number(days), free_grams: Object.fromEntries(SVCS.map((s) => [s, Math.round(Number(kg[s] || 0) * 1000)])), rate: Object.fromEntries(SVCS.map((s) => [s, rs(rate[s])])) } }, "Ambassador program saved")) reload(); }} />
        {!pa.enabled ? <T v="caption" color={colors.error}>The program is off. Ambassadors you add below get nothing until you switch it on and save.</T> : null}
      </Card>
      <Card style={{ gap: space.md }}>
        <T v="h3">Add an ambassador</T>
        <View style={{ flexDirection: "row", gap: space.md, flexWrap: "wrap" }}>
          <View style={{ flexGrow: 1, flexBasis: 220 }}><Input label="Customer mobile number" value={mobile} onChangeText={setMobile} keyboardType="phone-pad" placeholder="10 digit number" testID="amb-mobile" /></View>
          <Field id="amb-add-days" label="Valid for" unit={`days, blank = ${pa.valid_days}`} value={addDays} set={setAddDays} />
        </View>
        <Button testID="amb-add" title="Make ambassador" loading={busy === "/laundry/admin/ambassadors"} onPress={async () => { if (await act("/laundry/admin/ambassadors", { mobile: mobile.trim(), ...(addDays.trim() ? { valid_days: Number(addDays) } : {}) }, "Ambassador added")) { setMobile(""); setAddDays(""); } }} />
      </Card>
      <Card style={{ gap: space.md }}>
        <T v="h3">{`Ambassadors (${rows.length})`}</T>
        {list.error ? <ErrorView message={list.error} onRetry={list.reload} /> : null}
        {!rows.length && !list.error ? <T color={colors.muted}>No ambassadors yet.</T> : null}
        {rows.map((r) => (
          <Card key={r.id} tone="sage" style={{ gap: space.sm }} testID={`amb-row-${r.mobile.slice(-10)}`}>
            <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.sm, flexWrap: "wrap" }}>
              <T weight="bold">{r.name || "Customer"} · {r.mobile}</T>
              <T weight="bold" color={r.status === "on" ? colors.success : colors.error}>{r.status === "on" ? "Active" : r.status === "paused" ? "Paused" : "Expired"}</T>
            </View>
            <T color={colors.muted}>{`Valid until ${istTime(r.expires_at)} (started ${istTime(r.starts_at)})`}</T>
            {SVCS.map((sv) => <T key={sv}>{`${(SERVICE as any)[sv]}: ${kgText(r.used_grams[sv] || 0)} used, ${kgText(r.left_grams[sv] || 0)} left this month`}</T>)}
            <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
              <Button small variant="light" testID={`amb-extend-${r.mobile.slice(-10)}`} title={`Extend ${pa.valid_days} days`} onPress={() => act(`/laundry/admin/ambassadors/${r.id}`, { add_days: pa.valid_days }, "Extended")} />
              <Button small variant={r.active ? "outline" : "light"} testID={`amb-toggle-${r.mobile.slice(-10)}`} title={r.active ? "Pause" : "Resume"} onPress={() => act(`/laundry/admin/ambassadors/${r.id}`, { active: !r.active }, r.active ? "Paused" : "Resumed")} />
            </View>
          </Card>
        ))}
      </Card>
    </View>
  );
}

/** One place for the rules of the app: pickup slots, cancelling, rescheduling and refunds. */
// ---------------------------------------------------------------- ordering mode
function OrderingTab({ cfg, reload }: { cfg: any; reload: () => void }) {
  const { colors } = useTheme();
  const [mode, setMode] = useState<string>(cfg.pilot?.mode || "login");
  const set = async () => { if (await save({ pilot: { mode } }, "Website updated")) reload(); };
  const opts: [string, string, string][] = [
    ["pilot", "Pilot flow (WhatsApp)", "Every Start your order button opens the no-login order form, the hero Log in button is hidden and Order on WhatsApp is shown. Orders are assigned and paid by hand from the Pilot section."],
    ["login", "Full login flow", "Customers create an account, book in the app, pay online and are matched to Pros automatically."],
  ];
  return (
    <Card style={{ gap: space.md }} testID="ordering-card">
      <T v="h3">How customers order</T>
      <T color={colors.muted}>Switch this when you are ready to move from WhatsApp orders to the full app. Orders already placed keep working either way. Pros and admins can always log in from the Log in link at the top of the website.</T>
      {opts.map(([k, l, d]) => (
        <Card key={k} tone={mode === k ? "sage" : "white"} onPress={() => setMode(k)} testID={`mode-${k}`} style={{ gap: 2 }}>
          <T weight="bold">{mode === k ? "● " : "○ "}{l}</T>
          <T color={colors.muted}>{d}</T>
        </Card>
      ))}
      {mode === "pilot" && !cfg.pilot?.whatsapp ? <T color="#B7791F">Add your WhatsApp number and UPI ID in the Pilot section first, or customers will see no WhatsApp button.</T> : null}
      <Button title="Save" onPress={set} testID="ordering-save" />
    </Card>
  );
}

function ReviewsTab({ cfg, reload }: { cfg: any; reload: () => void }) {
  const { colors } = useTheme();
  const [f, setF] = useState({ google_url: cfg.reviews?.google_url || "", instagram_url: cfg.reviews?.instagram_url || "", facebook_url: cfg.reviews?.facebook_url || "", youtube_url: cfg.reviews?.youtube_url || "" });
  const [ap, setAp] = useState({ android_url: cfg.apps?.android_url || "", ios_url: cfg.apps?.ios_url || "" });
  const rows: [keyof typeof f, string, string][] = [
    ["google_url", "Google review link", "From Google Business Profile: Get more reviews, then copy the link (it starts with https://g.page or https://search.google.com)."],
    ["instagram_url", "Instagram page", "https://instagram.com/yourpage"],
    ["facebook_url", "Facebook page", "https://facebook.com/yourpage"],
    ["youtube_url", "YouTube channel (optional)", "https://youtube.com/@yourchannel"],
  ];
  return (
    <Card style={{ gap: space.md }} testID="reviews-card">
      <T v="h3">Reviews and social links</T>
      <T color={colors.muted}>After an order is delivered, open it in Orders and tap the review button. WhatsApp opens with a message to the customer that carries these links. Leave a link empty to leave it out.</T>
      {rows.map(([k, label, hint]) => <Input key={k} label={label} value={f[k]} onChangeText={(v) => setF({ ...f, [k]: v })} placeholder={hint} autoCapitalize="none" testID={`reviews-${k}`} />)}
      <Button title="Save" testID="reviews-save" onPress={async () => { if (await save({ reviews: f }, "Links saved")) reload(); }} />
      <View style={{ height: 1, backgroundColor: colors.border }} />
      <T v="h3">Customer app links</T>
      <T color={colors.muted}>Shown on the website and the order page so customers install the app, log in and track their orders there. A store left empty shows "Coming soon".</T>
      <Input label="Google Play link (Android)" value={ap.android_url} onChangeText={(v) => setAp({ ...ap, android_url: v })} placeholder="https://play.google.com/store/apps/details?id=..." autoCapitalize="none" testID="apps-android" />
      <Input label="App Store link (iPhone)" value={ap.ios_url} onChangeText={(v) => setAp({ ...ap, ios_url: v })} placeholder="https://apps.apple.com/app/..." autoCapitalize="none" testID="apps-ios" />
      <Button title="Save app links" testID="apps-save" onPress={async () => { if (await save({ apps: ap }, "App links saved")) reload(); }} />
    </Card>
  );
}

export function SettingsSection({ tick }: { tick: number }) {
  const [tab, setTab] = useState("slots");
  const { data, error, reload } = usePoll<any>("/laundry/admin/config", [tick], 600);
  const [ver, setVer] = useState(0);
  useEffect(() => { setVer((v) => v + 1); }, [data]);
  if (!data) return error ? <ErrorView message={error} onRetry={reload} /> : <Loading />;
  const props = { cfg: data, reload };
  return (
    <View style={{ gap: space.lg }}>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>{TABS.map(([k, l]) => <Chip key={k} label={l} selected={tab === k} onPress={() => setTab(k)} testID={`settings-${k}`} />)}</View>
      <View key={`${tab}-${ver}`}>
        {tab === "slots" ? <SlotsTab {...props} /> : null}
        {tab === "cancel" ? <CancelTab {...props} /> : null}
        {tab === "reschedule" ? <RescheduleTab {...props} /> : null}
        {tab === "refunds" ? <RefundsTab {...props} /> : null}
        {tab === "ordering" ? <OrderingTab {...props} /> : null}
        {tab === "ambassadors" ? <AmbassadorsTab {...props} /> : null}
        {tab === "reviews" ? <ReviewsTab {...props} /> : null}
      </View>
    </View>
  );
}
