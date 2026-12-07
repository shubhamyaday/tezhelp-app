import React, { useEffect, useRef, useState } from "react";
import { Animated, Platform, Pressable, ScrollView, Text, useWindowDimensions, View } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { font } from "@/src/theme";
import { Icon, Input } from "@/src/ui";

// Page palette: calm sage and stone with one green accent.
const C = { bg: "#F8F9F7", ink: "#26332D", mute: "#66716B", rule: "#E2E8E4", teal: "#3C7A5E", tealx: "#2F6A50", mint: "#EDF3EF", sky: "#F4F6F4", peach: "#F5F1EA", card: "#FFFFFF", warn: "#8A5A2B", dark: "#14201A" };
const inr = (n: number) => "₹" + Math.round(n).toLocaleString("en-IN");

// ---------------------------------------------------------------- content
const DAY: [string, string, string, boolean?][] = [
  ["8:52", "Meena checked in by selfie at the office door", "Verified"],
  ["10:30", "Men's and women's washrooms cleaned, soap and tissue refilled", "QR round 2 of 5"],
  ["12:15", "Pantry cleaned and trash cleared", "Photo added"],
  ["14:00", "AC 3 in the conference room serviced, filters washed", "Next due 14 Mar"],
  ["16:20", "Leaking tap in the pantry reported by the admin", "Plumber assigned", true],
  ["17:35", "Tap washer replaced, no extra charge", "Fixed in 75 min"],
];
const OLD: [string, string, string][] = [
  ["Daily cleaning", "An office boy or agency worker. No backup on leave days, attendance on paper.", "Trained cleaner with selfie check-in and a replacement within 4 hours."],
  ["Washrooms", "Cleaned when someone complains. Soap and tissue run out.", "QR-checked rounds through the day and supplies refilled on schedule."],
  ["ACs", "Serviced when one breaks in May. No record of which unit was done.", "Every AC tagged, serviced three times a year, history in the app."],
  ["Repairs", "Hunt for the usual electrician's number and haggle each time.", "Raise it on WhatsApp. A technician arrives within 4 hours at fixed rates."],
  ["Billing and compliance", "Five vendors, five bills, often no GST. PF risk sits with you.", "One GST invoice with staff PF and ESIC proof attached."],
];
const SERVICES: [string, string, string, string][] = [
  ["sparkles", "Daily office cleaning", "Desks, floors, cabins, meeting rooms and reception, every working day.", "Shared or full-time cleaner"],
  ["droplets", "Washroom care", "Scheduled rounds, deep scrubbing, and soap, tissue, fresheners and sanitary bins.", "Checked by QR every round"],
  ["coffee", "Pantry upkeep", "Dishes, counters, fridge and coffee machine wiped, waste cleared and segregated.", "Supplies on the same bill"],
  ["wind", "AC servicing", "Filter and coil cleaning three times a year, gas checks and quick fault calls.", "Service history per unit"],
  ["wrench", "Electrician, plumber, carpenter", "Lights, switches, leaks, chairs, locks and small fixes on call.", "4-hour response"],
  ["bug", "Deep cleaning and pest control", "Carpet and chair shampooing, glass, and monthly pest treatment.", "Scheduled, never forgotten"],
];
const STEPS: [string, string][] = [
  ["Free office audit", "We walk your office, count ACs and washrooms, and check what your current vendors miss."],
  ["A plan with a fixed price", "One monthly price covering staff, supplies, AC care and technician visits. No surprise bills."],
  ["Trained, verified staff", "Police-verified cleaners start within days, with a supervisor assigned to your building."],
  ["Proof every day", "Check-ins, washroom rounds and repairs show up live on WhatsApp and in the app."],
];
const PLANS: { name: string; price: string; who: string; items: string[]; best?: boolean }[] = [
  { name: "Basic", price: "₹14,500", who: "For offices of 5 to 20 people", items: ["Shared cleaner, 4 hours a day, 6 days a week", "Washroom supplies included", "Replacement within 4 hours", "One GST invoice"] },
  { name: "Standard", price: "₹32,000", who: "For offices of 20 to 60 people", best: true, items: ["Full-time 8-hour cleaner", "Washroom and pantry supplies", "AC service three times a year, all units", "Quarterly deep clean", "Live day log on WhatsApp"] },
  { name: "Pro", price: "₹39,000", who: "For offices that want zero admin", items: ["Everything in Standard", "4 technician visits a month", "Monthly pest control", "Monthly quality audit and report"] },
];
const NEXT: [string, string][] = [
  ["Offices", "Live in our launch area. Cleaning, washrooms, ACs and repairs."],
  ["Housing societies", "Housekeeping with verified attendance and resident add-ons."],
  ["Malls and retail", "Common areas, washrooms and food courts kept to an audited standard."],
  ["Commercial buildings", "One team for lobbies, washrooms, ACs and tenant requests across floors."],
];
const PROMISES: [string, string][] = [
  ["Replacement in 4 hours", "If your cleaner is absent and we can't replace them, that day is free."],
  ["Pay only for verified shifts", "Every shift is logged by selfie and location. No check-in, no charge."],
  ["Compliance you can see", "Staff PF, ESIC and wage proof is attached to every invoice."],
  ["Fixed technician rates", "A published rate card. No haggling and no surprise bills."],
  ["Cancel with 30 days' notice", "No lock-in after the first three months."],
];
const FAQ: [string, string][] = [
  ["What does a shared cleaner mean?", "One trained cleaner covers two to four small offices in the same building, spending a fixed slot in each. You get daily cleaning without paying a full salary."],
  ["Are your staff police-verified?", "Yes. Every staff member is police-verified, trained and in uniform, and carries a TezHelp ID card."],
  ["Who supplies the cleaning materials?", "We do. Chemicals and equipment are included. Washroom and pantry consumables are included in plans that list them."],
  ["Can we keep our current cleaner?", "Often, yes. If they are good, we can bring them onto our payroll with PF, ESIC and training, so you keep the person and lose the paperwork."],
  ["Which areas do you serve?", "We are starting in Gurgaon and expanding building by building. Tell us your area in the form and we will confirm."],
];
const SEGMENTS = ["Office", "Housing society or apartment", "Mall or retail", "Commercial building", "Clinic, school or other"];
const PLAN_OPTS = ["Not sure yet", "Basic", "Standard", "Pro", "Custom estimate from calculator"];
const PAINS = ["Cleaner absent with no backup", "Dirty washrooms or no supplies", "ACs not serviced on time", "Hard to get an electrician or plumber", "Too many vendors and bills", "No proof work was done", "PF and ESIC compliance worries", "Cost is too high"];
const SIZES = ["1-10", "11-25", "26-60", "60+"];

// ---------------------------------------------------------------- small pieces
const Txt = ({ children, s, w = "regular", c = C.ink, style, testID }: { children: React.ReactNode; s?: number; w?: keyof typeof font; c?: string; style?: any; testID?: string }) => (
  <Text testID={testID} style={[{ fontFamily: font[w], fontSize: s ?? 15, lineHeight: Math.round((s ?? 15) * 1.5), color: c }, style]}>{children}</Text>
);

function Head({ children, wide, c = C.ink }: { children: React.ReactNode; wide: boolean; c?: string }) {
  return <Txt w="extrabold" c={c} s={wide ? 38 : 27} style={{ lineHeight: wide ? 44 : 33, letterSpacing: -0.6 }}>{children}</Txt>;
}

function Pill({ title, onPress, variant = "pri", testID, disabled }: { title: string; onPress?: () => void; variant?: "pri" | "ghost" | "dark"; testID?: string; disabled?: boolean }) {
  const bg = variant === "pri" ? C.teal : variant === "dark" ? C.dark : C.card;
  const fg = variant === "ghost" ? C.tealx : "#fff";
  return (
    <Pressable onPress={onPress} disabled={disabled} testID={testID} accessibilityRole="button" style={({ pressed }) => ({ minHeight: 46, paddingHorizontal: 22, borderRadius: 999, alignItems: "center", justifyContent: "center", backgroundColor: bg, borderWidth: 1.5, borderColor: variant === "ghost" ? C.rule : bg, opacity: disabled ? 0.6 : pressed ? 0.88 : 1 })}>
      <Txt w="bold" c={fg}>{title}</Txt>
    </Pressable>
  );
}

function Band({ bg = C.bg, children, onLayout, wide }: { bg?: string; children: React.ReactNode; onLayout?: (y: number) => void; wide: boolean }) {
  return (
    <View onLayout={(e) => onLayout?.(e.nativeEvent.layout.y)} style={{ backgroundColor: bg, paddingVertical: wide ? 72 : 40 }}>
      <View style={{ width: "100%", maxWidth: 1180, alignSelf: "center", paddingHorizontal: wide ? 32 : 18, gap: 24 }}>{children}</View>
    </View>
  );
}

function Grid({ cols, gap = 16, children }: { cols: number; gap?: number; children: React.ReactNode[] }) {
  const items = React.Children.toArray(children);
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap }}>
      {items.map((c, i) => <View key={i} style={{ flexGrow: 1, flexBasis: cols === 1 ? "100%" : `${Math.floor(100 / cols) - 3}%`, minWidth: 0 }}>{c}</View>)}
    </View>
  );
}

const card = { backgroundColor: C.card, borderWidth: 1, borderColor: C.rule, borderRadius: 18, padding: 20, gap: 8 } as const;

function LiveDot() {
  const o = useRef(new Animated.Value(1)).current;
  useEffect(() => {
    const a = Animated.loop(Animated.sequence([Animated.timing(o, { toValue: 0.25, duration: 1000, useNativeDriver: Platform.OS !== "web" }), Animated.timing(o, { toValue: 1, duration: 1000, useNativeDriver: Platform.OS !== "web" })]));
    a.start();
    return () => a.stop();
  }, [o]);
  return <Animated.View style={{ width: 9, height: 9, borderRadius: 5, backgroundColor: "#1FA37A", opacity: o }} />;
}

function Stepper({ label, value, text, onChange, min, max, step }: { label: string; value: number; text: string; onChange: (v: number) => void; min: number; max: number; step: number }) {
  const btn = (sym: string, d: number, id: string) => (
    <Pressable onPress={() => onChange(Math.min(max, Math.max(min, value + d)))} accessibilityLabel={`${sym === "+" ? "More" : "Less"} ${label}`} testID={id} style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: C.mint, alignItems: "center", justifyContent: "center" }}>
      <Txt w="bold" c={C.tealx} s={20}>{sym}</Txt>
    </Pressable>
  );
  return (
    <View style={{ gap: 6 }}>
      <Txt w="semibold">{label}</Txt>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
        {btn("−", -step, `calc-${label}-minus`)}
        <View style={{ flex: 1, height: 44, borderRadius: 12, borderWidth: 1, borderColor: C.rule, backgroundColor: C.card, alignItems: "center", justifyContent: "center" }}><Txt w="bold" c={C.tealx}>{text}</Txt></View>
        {btn("+", step, `calc-${label}-plus`)}
      </View>
    </View>
  );
}

function Check({ label, on, onPress }: { label: string; on: boolean; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="checkbox" accessibilityState={{ checked: on }} style={{ flexDirection: "row", gap: 10, alignItems: "center", minHeight: 34 }}>
      <View style={{ width: 22, height: 22, borderRadius: 6, borderWidth: 1.5, borderColor: on ? C.teal : "#B9C5BE", backgroundColor: on ? C.teal : C.card, alignItems: "center", justifyContent: "center" }}>
        {on ? <Icon name="check" size={14} color="#fff" /> : null}
      </View>
      <Txt s={14} style={{ flex: 1 }}>{label}</Txt>
    </Pressable>
  );
}

function Opt({ label, on, onPress, testID }: { label: string; on: boolean; onPress: () => void; testID?: string }) {
  return (
    <Pressable onPress={onPress} testID={testID} style={{ minHeight: 40, paddingHorizontal: 14, borderRadius: 999, borderWidth: 1, borderColor: on ? C.teal : C.rule, backgroundColor: on ? C.teal : C.card, justifyContent: "center" }}>
      <Txt s={14} w="medium" c={on ? "#fff" : C.ink}>{label}</Txt>
    </Pressable>
  );
}

function Faq({ q, a }: { q: string; a: string }) {
  const [open, setOpen] = useState(false);
  return (
    <Pressable onPress={() => setOpen(!open)} style={{ borderBottomWidth: 1, borderColor: C.rule, paddingVertical: 14, gap: 6 }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 10 }}>
        <Txt w="semibold" style={{ flex: 1 }}>{q}</Txt>
        <Icon name={open ? "minus" : "plus"} size={18} color={C.tealx} />
      </View>
      {open ? <Txt c={C.mute} s={14}>{a}</Txt> : null}
    </Pressable>
  );
}

// ---------------------------------------------------------------- page
export default function Offices() {
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { width } = useWindowDimensions();
  const wide = width >= 900;
  const mid = width >= 600;
  const scroll = useRef<any>(null);
  const ys = useRef<Record<string, number>>({});
  const go = (k: string) => scroll.current?.scrollTo({ y: Math.max(0, (ys.current[k] ?? 0) - 64), animated: true });
  const at = (k: string) => (y: number) => { ys.current[k] = y; };

  // calculator
  const [ppl, setPpl] = useState(25);
  const [area, setArea] = useState(2000);
  const [acs, setAcs] = useState(6);
  const [tech, setTech] = useState(2);
  const [hrs, setHrs] = useState(8);
  const [deep, setDeep] = useState(true);
  const [pest, setPest] = useState(false);
  const [sup, setSup] = useState(true);
  const hourCost: Record<number, number> = { 2: 7500, 4: 13000, 8: 24000, 16: 48000 };
  const rows: [string, number][] = [["Cleaning staff", hourCost[hrs]]];
  if (sup) rows.push(["Washroom and pantry supplies", Math.max(1000, ppl * 90)]);
  if (acs) rows.push([`AC care, ${acs} units`, (acs * 600 * 3) / 12]);
  if (deep) rows.push(["Quarterly deep clean", (area * 6) / 3]);
  if (tech) rows.push([`Technician visits, ${tech}`, tech * 500]);
  if (pest) rows.push(["Pest control", Math.max(1200, area * 0.5)]);
  const sub = rows.reduce((a, r) => a + r[1], 0);
  const estimate = `${inr(sub)}/month before GST; ${ppl} people, ${area} sq ft, ${acs} ACs, ${hrs} cleaner hrs/day, ${tech} tech visits`;

  // form
  const [f, setF] = useState({ company: "", contact_name: "", mobile: "", email: "", area: "", note: "" });
  const [segment, setSegment] = useState("Office");
  const [plan, setPlan] = useState("Not sure yet");
  const [size, setSize] = useState("11-25");
  const [pains, setPains] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [done, setDone] = useState("");
  const set = (k: keyof typeof f) => (v: string) => setF((p) => ({ ...p, [k]: v }));

  const submit = async () => {
    setErr("");
    if (f.company.trim().length < 2 || f.contact_name.trim().length < 2 || f.area.trim().length < 2) return setErr("Please fill in your name, company and the area of your office.");
    setBusy(true);
    try {
      const note = [pains.length ? `Headaches: ${pains.join("; ")}` : "", f.note.trim()].filter(Boolean).join("\n").slice(0, 400);
      const r = await api<{ message: string }>("/offices/enquiry", { auth: false, body: { ...f, note, size, segment, plan, estimate: plan.startsWith("Custom") ? estimate : "" } });
      setDone(r.message);
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };

  const fromCalc = () => { setPlan("Custom estimate from calculator"); setSize(ppl <= 10 ? "1-10" : ppl <= 25 ? "11-25" : ppl <= 60 ? "26-60" : "60+"); go("audit"); };
  const choose = (p: string) => { setPlan(p); go("audit"); };
  const cols = wide ? 3 : mid ? 2 : 1;

  return (
    <ScrollView ref={scroll} style={{ flex: 1, backgroundColor: C.bg }} stickyHeaderIndices={[0]} keyboardShouldPersistTaps="handled" testID="offices-page" contentContainerStyle={{ paddingBottom: insets.bottom }}>
      {/* nav */}
      <View style={{ backgroundColor: "#F8F9F7", borderBottomWidth: 1, borderColor: C.rule, paddingTop: insets.top + 10, paddingBottom: 10 }}>
        <View style={{ width: "100%", maxWidth: 1180, alignSelf: "center", paddingHorizontal: wide ? 32 : 18, flexDirection: "row", alignItems: "center", gap: 18 }}>
          <Pressable onPress={() => scroll.current?.scrollTo({ y: 0, animated: true })} style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
            <View style={{ width: 32, height: 32, borderRadius: 16, backgroundColor: C.teal, alignItems: "center", justifyContent: "center" }}><Txt w="extrabold" c="#fff" s={16}>T</Txt></View>
            <Txt w="extrabold" c={C.tealx} s={21}>TezHelp</Txt>
          </Pressable>
          <View style={{ flex: 1 }} />
          {wide ? (["how:How it works", "plans:Plans", "calc:Price calculator", "next:Apartments & malls"] as const).map((x) => (
            <Pressable key={x} onPress={() => go(x.split(":")[0])}><Txt w="medium" s={14}>{x.split(":")[1]}</Txt></Pressable>
          )) : null}
          <Pressable onPress={() => router.push("/auth/login")} testID="offices-signin"><Txt w="medium" s={14} c={C.mute}>Sign in</Txt></Pressable>
          <Pill title={mid ? "Book free audit" : "Free audit"} onPress={() => go("audit")} testID="offices-quote-top" />
        </View>
      </View>

      {/* hero */}
      <View style={{ backgroundColor: C.mint, paddingTop: wide ? 72 : 36, paddingBottom: wide ? 64 : 32 }}>
        <View style={{ width: "100%", maxWidth: 1180, alignSelf: "center", paddingHorizontal: wide ? 32 : 18, gap: 32 }}>
          <View style={{ flexDirection: wide ? "row" : "column", gap: 32, alignItems: wide ? "flex-end" : "stretch" }}>
            <View style={{ flex: wide ? 1.5 : undefined, gap: 16 }}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: 8, alignSelf: "flex-start", backgroundColor: C.card, borderRadius: 999, borderWidth: 1, borderColor: C.rule, paddingHorizontal: 12, paddingVertical: 6 }}>
                <LiveDot /><Txt s={13} w="semibold" c={C.tealx}>Now serving offices in Gurgaon</Txt>
              </View>
              <Txt w="extrabold" s={wide ? 54 : 33} style={{ lineHeight: wide ? 58 : 38, letterSpacing: -1.2 }}>
                Your office cleaned, serviced and fixed by one team, <Text style={{ color: C.tealx }}>with proof of every visit</Text>
              </Txt>
              <Txt c={C.mute} s={wide ? 18 : 16} style={{ maxWidth: 620 }}>Daily cleaning, washroom care, AC servicing and on-call electricians and plumbers on one monthly plan. Every visit is checked in and photographed, and you get one GST invoice.</Txt>
              <View style={{ flexDirection: "row", gap: 12, flexWrap: "wrap" }}>
                <Pill title="Book a free office audit" onPress={() => go("audit")} testID="offices-hero-cta" />
                <Pill title="Estimate my monthly cost" variant="ghost" onPress={() => go("calc")} testID="offices-hero-calc" />
              </View>
            </View>
            <View style={{ flex: wide ? 1 : undefined, gap: 12 }}>
              {[["4 hours", "replacement if your cleaner is absent"], ["1 invoice", "for cleaning, ACs, repairs and supplies"], ["100%", "staff PF and ESIC proof sent every month"]].map(([b, t]) => (
                <View key={b} style={{ backgroundColor: C.card, borderWidth: 1, borderColor: C.rule, borderRadius: 14, paddingHorizontal: 16, paddingVertical: 12 }}>
                  <Txt w="extrabold" c={C.tealx} s={24}>{b}</Txt><Txt c={C.mute} s={14}>{t}</Txt>
                </View>
              ))}
            </View>
          </View>

          {/* live day log */}
          <View style={{ backgroundColor: C.card, borderWidth: 1, borderColor: C.rule, borderRadius: 20, padding: wide ? 28 : 18, gap: 18 }} testID="offices-daylog">
            <View style={{ flexDirection: "row", justifyContent: "space-between", flexWrap: "wrap", gap: 8, borderBottomWidth: 1, borderColor: C.rule, paddingBottom: 12 }}>
              <Txt w="bold" s={15}>Today at Sharma &amp; Rao Associates, 3rd floor</Txt>
              <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}><LiveDot /><Txt s={13} w="semibold" c={C.tealx}>Live day log, example</Txt></View>
            </View>
            <View style={{ flexDirection: wide ? "row" : "column", gap: wide ? 14 : 18 }}>
              {DAY.map(([t, text, tag, warn]) => (
                <View key={t} style={{ flex: wide ? 1 : undefined, flexDirection: wide ? "column" : "row", gap: wide ? 8 : 12 }}>
                  <View style={{ flexDirection: wide ? "row" : "column", alignItems: "center", gap: 0 }}>
                    <View style={{ width: 12, height: 12, borderRadius: 6, borderWidth: 3, borderColor: warn ? C.warn : C.tealx, backgroundColor: C.card }} />
                    {wide ? <View style={{ flex: 1, height: 2, backgroundColor: C.rule }} /> : <View style={{ flex: 1, width: 2, backgroundColor: C.rule, marginTop: 2 }} />}
                  </View>
                  <View style={{ flex: 1, gap: 4 }}>
                    <Txt w="bold" s={17}>{t}</Txt>
                    <Txt s={14} style={{ lineHeight: 19 }}>{text}</Txt>
                    <View style={{ alignSelf: "flex-start", backgroundColor: warn ? C.peach : C.mint, borderRadius: 99, paddingHorizontal: 10, paddingVertical: 3 }}><Txt s={12} w="semibold" c={warn ? C.warn : C.tealx}>{tag}</Txt></View>
                  </View>
                </View>
              ))}
            </View>
          </View>
        </View>
      </View>

      {/* today vs TezHelp */}
      <Band wide={wide}>
        <Head wide={wide}>Office upkeep still runs on phone calls and a paper register</Head>
        <Txt c={C.mute} s={wide ? 18 : 16} style={{ maxWidth: 700 }}>Most offices juggle five or six vendors found by word of mouth. Nobody owns the result, and nobody can show you what was done.</Txt>
        <View style={{ gap: wide ? 0 : 12 }}>
          {wide ? (
            <View style={{ flexDirection: "row", borderBottomWidth: 1, borderColor: C.rule, paddingBottom: 10 }}>
              <Txt w="semibold" c={C.mute} s={14} style={{ flex: 0.7 }}>Need</Txt><Txt w="semibold" c={C.mute} s={14} style={{ flex: 1.4 }}>How it works today</Txt><Txt w="semibold" c={C.mute} s={14} style={{ flex: 1.4 }}>With TezHelp</Txt>
            </View>
          ) : null}
          {OLD.map(([n, a, b]) => wide ? (
            <View key={n} style={{ flexDirection: "row", gap: 12, paddingVertical: 14, borderBottomWidth: 1, borderColor: C.rule }}>
              <Txt w="semibold" style={{ flex: 0.7 }}>{n}</Txt><Txt style={{ flex: 1.4 }}>{a}</Txt><Txt w="medium" c={C.tealx} style={{ flex: 1.4 }}>{b}</Txt>
            </View>
          ) : (
            <View key={n} style={{ ...card, gap: 4 }}>
              <Txt w="bold">{n}</Txt><Txt c={C.mute} s={14}>Today: {a}</Txt><Txt c={C.tealx} w="medium" s={14}>TezHelp: {b}</Txt>
            </View>
          ))}
        </View>
      </Band>

      {/* services */}
      <Band bg={C.sky} wide={wide} onLayout={at("services")}>
        <Head wide={wide}>Everything your office needs, on one plan</Head>
        <Grid cols={cols}>
          {SERVICES.map(([ic, t, d, k]) => (
            <View key={t} style={card}>
              <View style={{ width: 40, height: 40, borderRadius: 12, backgroundColor: C.mint, alignItems: "center", justifyContent: "center" }}><Icon name={ic as any} size={20} color={C.tealx} /></View>
              <Txt w="bold" s={18}>{t}</Txt><Txt c={C.mute} s={14}>{d}</Txt><Txt w="semibold" c={C.tealx} s={13}>{k}</Txt>
            </View>
          ))}
        </Grid>
      </Band>

      {/* how */}
      <Band wide={wide} onLayout={at("how")}>
        <Head wide={wide}>Up and running in a week</Head>
        <View style={{ flexDirection: wide ? "row" : "column", gap: 22 }}>
          {STEPS.map(([t, d], i) => (
            <View key={t} style={{ flex: wide ? 1 : undefined, borderTopWidth: 3, borderColor: C.tealx, paddingTop: 14, gap: 6 }}>
              <Txt w="semibold" c={C.tealx} s={14}>Step {i + 1}</Txt><Txt w="bold" s={18}>{t}</Txt><Txt c={C.mute} s={14}>{d}</Txt>
            </View>
          ))}
        </View>
      </Band>

      {/* plans */}
      <Band bg={C.mint} wide={wide} onLayout={at("plans")}>
        <Head wide={wide}>Simple monthly plans</Head>
        <Txt c={C.mute} s={wide ? 18 : 16} style={{ maxWidth: 700 }}>Prices are for a typical 25-person office of about 2,000 sq ft with 6 ACs, before 18% GST. Use the calculator for your own office.</Txt>
        <Grid cols={wide ? 3 : 1}>
          {PLANS.map((p) => (
            <View key={p.name} style={{ ...card, flex: 1, borderWidth: p.best ? 2 : 1, borderColor: p.best ? C.tealx : C.rule, gap: 10 }}>
              {p.best ? <View style={{ alignSelf: "flex-start", backgroundColor: C.peach, borderRadius: 99, paddingHorizontal: 10, paddingVertical: 3 }}><Txt s={12} w="semibold" c={C.warn}>Most offices pick this</Txt></View> : null}
              <Txt w="bold" s={20}>{p.name}</Txt>
              <Txt w="extrabold" c={C.tealx} s={30}>{p.price} <Txt s={14} c={C.mute} w="medium">a month + GST</Txt></Txt>
              <Txt c={C.mute} s={14}>{p.who}</Txt>
              <View style={{ gap: 6, flex: 1, marginBottom: 6 }}>{p.items.map((x) => <View key={x} style={{ flexDirection: "row", gap: 8 }}><Icon name="check" size={16} color={C.tealx} style={{ marginTop: 2 }} /><Txt s={14} c={C.mute} style={{ flex: 1 }}>{x}</Txt></View>)}</View>
              <Pill title={`Choose ${p.name}`} variant={p.best ? "pri" : "ghost"} onPress={() => choose(p.name)} testID={`offices-plan-${p.name.toLowerCase()}`} />
            </View>
          ))}
        </Grid>
        <Txt s={13} c={C.mute}>Indicative launch pricing. Your final quote comes after the free audit.</Txt>
      </Band>

      {/* calculator */}
      <Band wide={wide} onLayout={at("calc")}>
        <Head wide={wide}>What would your office cost?</Head>
        <Txt c={C.mute} s={wide ? 18 : 16} style={{ maxWidth: 700 }}>Adjust the numbers to match your office. Small offices can share a cleaner with neighbours in the same building and pay only for the hours they need.</Txt>
        <View style={{ flexDirection: wide ? "row" : "column", gap: 28, alignItems: "flex-start" }}>
          <View style={{ flex: wide ? 1 : undefined, width: wide ? undefined : "100%", gap: 18 }}>
            <Stepper label="Team size" value={ppl} text={`${ppl} people`} onChange={setPpl} min={5} max={200} step={5} />
            <Stepper label="Office area" value={area} text={`${area.toLocaleString("en-IN")} sq ft`} onChange={setArea} min={500} max={15000} step={250} />
            <Stepper label="Number of ACs" value={acs} text={`${acs} ${acs === 1 ? "AC" : "ACs"}`} onChange={setAcs} min={0} max={40} step={1} />
            <Stepper label="Technician visits a month" value={tech} text={`${tech} ${tech === 1 ? "visit" : "visits"}`} onChange={setTech} min={0} max={12} step={1} />
            <View style={{ gap: 8 }}>
              <Txt w="semibold">Cleaner hours each working day</Txt>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                {([[2, "2 hrs, shared"], [4, "4 hrs, shared"], [8, "8 hrs, full-time"], [16, "2 full-time"]] as const).map(([h, l]) => <Opt key={h} label={l} on={hrs === h} onPress={() => setHrs(h)} testID={`calc-hours-${h}`} />)}
              </View>
            </View>
            <View style={{ gap: 4 }}>
              <Txt w="semibold">Add-ons</Txt>
              <Check label="Quarterly deep clean of carpets, chairs and glass" on={deep} onPress={() => setDeep(!deep)} />
              <Check label="Monthly pest control" on={pest} onPress={() => setPest(!pest)} />
              <Check label="Washroom and pantry supplies refilled" on={sup} onPress={() => setSup(!sup)} />
            </View>
          </View>
          <View style={{ flex: wide ? 1 : undefined, width: wide ? undefined : "100%", backgroundColor: C.mint, borderRadius: 20, borderWidth: 1, borderColor: C.rule, padding: 24, gap: 6 }} testID="calc-result">
            <Txt c={C.mute} s={14}>Estimated monthly cost</Txt>
            <Txt w="extrabold" c={C.tealx} s={wide ? 54 : 44} style={{ lineHeight: wide ? 60 : 50 }}>{inr(sub)}</Txt>
            <Txt c={C.mute} s={14}>+ {inr(sub * 0.18)} GST = {inr(sub * 1.18)} a month{hrs <= 4 && ppl > 40 ? ". Tip: offices over 40 people usually need a full-time cleaner." : ""}</Txt>
            <View style={{ marginVertical: 12 }}>
              {rows.map(([n, v]) => (
                <View key={n} style={{ flexDirection: "row", justifyContent: "space-between", gap: 10, paddingVertical: 7, borderBottomWidth: 1, borderColor: C.rule }}>
                  <Txt s={14} style={{ flex: 1 }}>{n}</Txt><Txt s={14} style={{ fontVariant: ["tabular-nums"] }}>{inr(v)}</Txt>
                </View>
              ))}
            </View>
            <Pill title="Get this as a firm quote" onPress={fromCalc} testID="calc-quote" />
          </View>
        </View>
        <Txt s={13} c={C.mute}>Estimate based on launch rates: AC service three times a year at ₹600 per unit, deep cleaning at ₹6 per sq ft per quarter, technician visits at ₹500 each.</Txt>
      </Band>

      {/* next */}
      <Band bg={C.peach} wide={wide} onLayout={at("next")}>
        <Head wide={wide}>Starting with offices. Next: apartments, malls and whole buildings.</Head>
        <Txt c={C.mute} s={wide ? 18 : 16} style={{ maxWidth: 700 }}>Run a housing society, a mall or a commercial building? Join the early list and help shape the service.</Txt>
        <Grid cols={wide ? 4 : mid ? 2 : 1}>
          {NEXT.map(([t, d], i) => (
            <View key={t} style={{ ...card, backgroundColor: i === 0 ? C.mint : C.card }}>
              <Txt w="bold" s={18}>{t}</Txt><Txt c={C.mute} s={14}>{d}</Txt>
              <View style={{ marginTop: 6, alignSelf: "flex-start" }}><Pill title={i === 0 ? "Book free audit" : "Join the early list"} variant="ghost" onPress={() => { setSegment(SEGMENTS[i]); go("audit"); }} testID={`offices-next-${i}`} /></View>
            </View>
          ))}
        </Grid>
      </Band>

      {/* promises and faq */}
      <Band wide={wide}>
        <View style={{ flexDirection: wide ? "row" : "column", gap: 40, alignItems: "flex-start" }}>
          <View style={{ flex: wide ? 1 : undefined, width: wide ? undefined : "100%", gap: 18 }}>
            <Head wide={wide}>Our promises, in writing</Head>
            {PROMISES.map(([t, d]) => <View key={t} style={{ borderLeftWidth: 3, borderColor: C.tealx, paddingLeft: 14 }}><Txt w="bold">{t}</Txt><Txt c={C.mute} s={14}>{d}</Txt></View>)}
          </View>
          <View style={{ flex: wide ? 1.3 : undefined, width: wide ? undefined : "100%", gap: 8 }}>
            <Head wide={wide}>Questions offices ask</Head>
            <View style={{ marginTop: 8 }}>{FAQ.map(([q, a]) => <Faq key={q} q={q} a={a} />)}</View>
          </View>
        </View>
      </Band>

      {/* audit form */}
      <Band bg={C.sky} wide={wide} onLayout={at("audit")}>
        <View style={{ flexDirection: wide ? "row" : "column", gap: 36, alignItems: "flex-start" }}>
          <View style={{ flex: wide ? 0.8 : undefined, gap: 14 }}>
            <Head wide={wide}>Book a free office audit</Head>
            <Txt c={C.mute} s={wide ? 18 : 16}>We visit for 30 minutes, check your washrooms, ACs and cleaning routine, and send a written plan and quote within 48 hours. No obligation.</Txt>
            <Txt c={C.mute} s={wide ? 18 : 16}>Pilot offer for the first 20 offices: your first AC service for every unit is free.</Txt>
          </View>
          <View style={{ flex: wide ? 1.2 : undefined, width: wide ? undefined : "100%", backgroundColor: C.card, borderWidth: 1, borderColor: C.rule, borderRadius: 20, padding: wide ? 28 : 18, gap: 16 }}>
            {done ? (
              <View style={{ gap: 10 }} testID="offices-done">
                <Icon name="check-circle" size={30} color="#2D7A5D" />
                <Txt w="bold" s={22}>Thank you, your audit request is in</Txt>
                <Txt c={C.mute}>{done}</Txt>
              </View>
            ) : (
              <>
                <View style={{ flexDirection: mid ? "row" : "column", gap: 14 }}>
                  <View style={{ flex: 1 }}><Input label="Your name *" value={f.contact_name} onChangeText={set("contact_name")} testID="offices-name" /></View>
                  <View style={{ flex: 1 }}><Input label="Company *" value={f.company} onChangeText={set("company")} testID="offices-company" /></View>
                </View>
                <View style={{ flexDirection: mid ? "row" : "column", gap: 14 }}>
                  <View style={{ flex: 1 }}><Input label="Phone or WhatsApp *" value={f.mobile} onChangeText={set("mobile")} keyboardType="phone-pad" maxLength={14} testID="offices-mobile" /></View>
                  <View style={{ flex: 1 }}><Input label="Work email" value={f.email} onChangeText={set("email")} keyboardType="email-address" autoCapitalize="none" testID="offices-email" /></View>
                </View>
                <Input label="City and area *" value={f.area} onChangeText={set("area")} placeholder="e.g. Cyber City, Gurgaon" testID="offices-area" />
                <View style={{ gap: 8 }}><Txt w="semibold" s={14}>Property type</Txt><View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>{SEGMENTS.map((s) => <Opt key={s} label={s} on={segment === s} onPress={() => setSegment(s)} testID={`offices-seg-${s.split(" ")[0]}`} />)}</View></View>
                <View style={{ gap: 8 }}><Txt w="semibold" s={14}>Team size</Txt><View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>{SIZES.map((s) => <Opt key={s} label={s} on={size === s} onPress={() => setSize(s)} testID={`offices-size-${s}`} />)}</View></View>
                <View style={{ gap: 8 }}><Txt w="semibold" s={14}>Interested in</Txt><View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>{PLAN_OPTS.map((s) => <Opt key={s} label={s} on={plan === s} onPress={() => setPlan(s)} />)}</View></View>
                <View style={{ gap: 4 }}><Txt w="semibold" s={14}>Biggest headaches today</Txt>{PAINS.map((p) => <Check key={p} label={p} on={pains.includes(p)} onPress={() => setPains((x) => (x.includes(p) ? x.filter((y) => y !== p) : [...x, p]))} />)}</View>
                <Input label="Anything else?" value={f.note} onChangeText={set("note")} multiline maxLength={300} testID="offices-note" />
                {err ? <Txt c="#C0392B" s={14} testID="offices-error">{err}</Txt> : null}
                <Pill title={busy ? "Sending..." : "Request my free audit"} onPress={submit} disabled={busy} testID="offices-submit" />
                <Txt s={13} c={C.mute}>We will call or WhatsApp you within one working day. We never share your details.</Txt>
              </>
            )}
          </View>
        </View>
      </Band>

      <View style={{ backgroundColor: C.mint, borderTopWidth: 1, borderColor: C.rule, paddingVertical: 28 }}>
        <View style={{ width: "100%", maxWidth: 1180, alignSelf: "center", paddingHorizontal: wide ? 32 : 18, flexDirection: wide ? "row" : "column", justifyContent: "space-between", gap: 12 }}>
          <View><Txt w="bold">TezHelp</Txt><Txt c={C.mute} s={14}>Office care: cleaning, washrooms, ACs and repairs on one plan.</Txt></View>
          <View style={{ flexDirection: "row", gap: 16, alignItems: "center" }}>
            <Pressable onPress={() => router.push("/support")}><Txt s={14} c={C.mute}>Terms &amp; privacy</Txt></Pressable>
            <Pressable onPress={() => router.push("/auth/login")}><Txt s={14} c={C.mute}>Partner or admin sign in</Txt></Pressable>
            <Txt s={14} c={C.mute}>© 2026 TezHelp</Txt>
          </View>
        </View>
      </View>
    </ScrollView>
  );
}
