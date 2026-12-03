import React, { useEffect, useState } from "react";
import { Switch, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate, fmtSlot } from "@/src/api";
import ImageField from "@/src/components/ImageField";
import BanCard from "@/src/admin/BanCard";
import PartnerPay from "@/src/admin/PartnerPay";
import PartnerPerformance from "@/src/admin/PartnerPerformance";
import { PROGRESS_LABEL } from "@/src/components/Partner";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, ErrorView, Header, Input, Loading, PhoneInput, T, toast } from "@/src/ui";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const VCHECKS: Record<string, string> = { identity: "Owner ID checked", business: "GST / business registration seen", address: "Premises or address verified", references: "Customer references called", licence: "Trade licence / certification seen", insurance: "Insurance or warranty terms agreed" };
const VENDOR_SERVICES = ["appliance_repair", "ac_repair", "plumbing", "electrical", "painting", "carpentry", "pest_control", "waterproofing", "interior_work", "packers_movers", "water_purifier", "civil_work"];
const blankVendor = () => ({ business_name: "", contact_person: "", gst_no: "", pan_no: "", address: "", areas: "", about: "", years_in_business: "0", commission_pct: "15", checks: {} as Record<string, boolean>, verification_notes: "", verified: false });
const blankWeek = () => Object.fromEntries(DAYS.map((_, i) => [String(i), { on: i < 6, start: "09:00", end: "18:00" }]));

export default function PartnerEditor() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { id, type: typeParam } = useLocalSearchParams<{ id: string; type?: string }>();
  const isNew = id === "new";
  const [f, setF] = useState<any>(isNew ? { type: typeParam === "vendor" ? "vendor" : "human", engagement: "full_time", pay_per_job: "", salary_monthly: "", working_days: "26", tds_pct: "", salary_start: "", pay_cat: {} as Record<string, string>, pay_svc: {} as Record<string, { per_visit: string; per_unit: string }>, name: "", mobile: "", pin: "", photo_url: "", categories: [], weekly: blankWeek(), leave: "", active: true, vendor: blankVendor() } : null);
  const [extraCat, setExtraCat] = useState("");
  const [jobs, setJobs] = useState<any[]>([]);
  const [cats, setCats] = useState<string[]>([]);
  const [services, setServices] = useState<any[]>([]);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  const reload = () => api(`/admin/partners/${id}`).then((p) => setF((x: any) => ({ ...(x || {}), ...p, pin: "", active: p.status === "active", vendor: x?.vendor || blankVendor(), leave: x?.leave || "" }))).catch((e) => setError(e.message));
  useEffect(() => {
    api("/admin/partner-categories").then(setCats).catch(() => {});
    api("/catalog/services").then(setServices).catch(() => {});
    if (!isNew) api(`/admin/partners/${id}`).then((p) => {
      const v = p.vendor ? { ...blankVendor(), ...p.vendor, areas: (p.vendor.service_areas || []).join(", "), years_in_business: String(p.vendor.years_in_business ?? 0), commission_pct: String(p.vendor.commission_pct ?? 15), checks: p.vendor.verification?.checks || {}, verification_notes: p.vendor.verification?.notes || "", verified: p.vendor.verification?.status === "verified" } : blankVendor();
      setF({ ...p, pay_per_job: p.pay?.per_job ? String(p.pay.per_job) : "", salary_monthly: p.salary?.monthly ? String(p.salary.monthly) : "", working_days: String(p.salary?.working_days ?? 26), tds_pct: p.salary?.tds_pct ? String(p.salary.tds_pct) : "", salary_start: p.salary?.start_date || "", pay_cat: Object.fromEntries(Object.entries(p.pay?.by_category || {}).map(([k, v]: any) => [k, String(v)])), pay_svc: Object.fromEntries(Object.entries(p.pay?.by_service || {}).map(([k, v]: any) => [k, { per_visit: v.per_visit ? String(v.per_visit) : "", per_unit: v.per_unit ? String(v.per_unit) : "" }])), pin: "", leave: (p.leave_dates || []).join(", "), areas: (p.areas || []).join(", "), active: p.status === "active", vendor: v });
      setJobs(p.jobs || []);
    }).catch((e) => setError(e.message));
  }, [id, isNew]);

  if (error) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title="Partner" /><ErrorView message={error} /></View>;
  if (!f) return <Loading />;
  const set = (k: string) => (v: any) => setF((p: any) => ({ ...p, [k]: v }));
  const setDay = (d: string, k: string, v: any) => setF((p: any) => ({ ...p, weekly: { ...p.weekly, [d]: { ...p.weekly[d], [k]: v } } }));
  const isVendor = f.type === "vendor";
  if (f.type === "crew") {
    return (
      <View style={{ flex: 1, backgroundColor: colors.surface }}>
        <Header title={f.name} subtitle={`Crew · ${f.vendor_name || "vendor"} · ${f.engagement === "part_time" ? "part-time" : "full-time"}`} />
        <KeyboardAwareScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
          <Card style={{ gap: 4 }}><T v="small" color={colors.muted}>Created and managed by their vendor, {f.vendor_name}. You can see their jobs and suspend them here.</T><T>{f.mobile}</T></Card>
          <BanCard p={f} onDone={reload} />
          <T v="h3">Their jobs</T>
          {(f.leads || []).length ? f.leads.map((l: any) => (
            <Card key={l.id} style={{ gap: 2 }}><T weight="semibold">{l.booking_code || l.id.slice(0, 8)}</T><T v="small" color={colors.muted}>{l.status.replace(/_/g, " ")}{l.progress ? ` · ${String(l.progress).replace(/_/g, " ")}` : ""}</T></Card>
          )) : <T v="small" color={colors.muted}>No jobs yet.</T>}
        </KeyboardAwareScrollView>
      </View>
    );
  }
  const setV = (k: string, v: any) => setF((p: any) => ({ ...p, vendor: { ...p.vendor, [k]: v } }));
  const allChecked = Object.keys(VCHECKS).every((k) => f.vendor.checks[k]);
  const addCat = () => { const c = extraCat.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, ""); if (c && !f.categories.includes(c)) set("categories")([...f.categories, c]); setExtraCat(""); };
  const toggleCat = (c: string) => set("categories")(f.categories.includes(c) ? f.categories.filter((x: string) => x !== c) : [...f.categories, c]);

  const save = async () => {
    if (isNew && !/^\d{4}$/.test(f.pin)) return toast("Set a 4-digit login PIN", "error");
    if (!isVendor && f.engagement === "part_time" && !(Number(f.pay_per_job) > 0) && !Object.values(f.pay_svc || {}).some((r: any) => Number(r.per_visit) > 0 || Number(r.per_unit) > 0)) return toast("Set the pay for a part-time partner: a rate per job, or a per-visit / per-unit rate for their services", "error");
    if (f.type === "human" && f.engagement === "full_time" && (isNew || f.salary) && !(Number(f.salary_monthly) > 0)) return toast("Enter the monthly salary for a full-time partner", "error");
    if (f.type === "human" && f.engagement === "full_time" && (Number(f.working_days) < 1 || Number(f.working_days) > 31)) return toast("Working days a month must be between 1 and 31", "error");
    if (!f.categories.length) return toast(isVendor ? "Add at least one service the vendor provides" : "Assign at least one service category", "error");
    if (isVendor && !f.vendor.business_name.trim()) return toast("Enter the business name", "error");
    setSaving(true);
    try {
      const vd = f.vendor;
      const vendor = isVendor ? { business_name: vd.business_name, contact_person: vd.contact_person, gst_no: vd.gst_no, pan_no: vd.pan_no, address: vd.address, about: vd.about,
        service_areas: vd.areas.split(",").map((x: string) => x.trim()).filter(Boolean), years_in_business: Number(vd.years_in_business) || 0, commission_pct: Number(vd.commission_pct) || 0,
        checks: vd.checks, verification_notes: vd.verification_notes, verified: !!vd.verified } : null;
      const body = { name: f.name, mobile: f.mobile, pin: f.pin || null, photo_url: f.photo_url, categories: f.categories, weekly: f.weekly,
        leave_dates: f.leave.split(",").map((s: string) => s.trim()).filter(Boolean), areas: (f.areas || "").split(",").map((s: string) => s.trim()).filter(Boolean), active: f.active, type: f.type, engagement: f.engagement, vendor,
        pay_per_job: f.engagement === "part_time" ? Number(f.pay_per_job) || 0 : 0,
        salary_monthly: f.engagement === "full_time" ? Number(f.salary_monthly) || 0 : 0, working_days: Number(f.working_days) || 26, tds_pct: Number(f.tds_pct) || 0, salary_start: isNew && /^\d{4}-\d{2}-\d{2}$/.test(f.salary_start) ? f.salary_start : null,
        pay_by_category: f.engagement === "part_time" ? Object.fromEntries(Object.entries(f.pay_cat || {}).filter(([c, v]: any) => f.categories.includes(c) && Number(v) > 0).map(([c, v]: any) => [c, Number(v)])) : {},
        pay_by_service: f.engagement === "part_time" ? Object.fromEntries(Object.entries(f.pay_svc || {}).filter(([sid, r]: any) => services.some((x) => x.id === sid && f.categories.includes(x.category)) && (Number(r.per_visit) > 0 || Number(r.per_unit) > 0)).map(([sid, r]: any) => [sid, { per_visit: Number(r.per_visit) || 0, per_unit: Number(r.per_unit) || 0 }])) : {} };
      await api(isNew ? "/admin/partners" : `/admin/partners/${id}`, { method: isNew ? "POST" : "PUT", body });
      toast(isNew ? (isVendor ? "Vendor added" : "Partner added") : "Saved");
      router.canGoBack() ? router.back() : router.replace("/admin");
    } catch (e: any) { toast(e.message, "error"); } finally { setSaving(false); }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={isNew ? (isVendor ? "New vendor" : "New human partner") : isVendor ? f.vendor.business_name || f.name : f.name} subtitle={!isNew ? (isVendor ? "Vendor" : f.online ? "Human partner · online" : "Human partner · offline") : undefined} />
      <KeyboardAwareScrollView bottomOffset={24} contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        <ImageField label="Profile photo" shape="square" value={f.photo_url} onChange={set("photo_url")} testID="partner-photo" />
        <Input testID="partner-name-input" label={isVendor ? "Contact person (logs in)" : "Full name"} value={f.name} onChangeText={set("name")} />
        <PhoneInput testID="partner-mobile-input" label="Phone number" value={f.mobile} onChangeText={set("mobile")} />
        <Input testID="partner-pin-input" label={isNew ? "Login PIN (4 digits)" : "New login PIN (leave blank to keep)"} value={f.pin} onChangeText={(v: string) => set("pin")(v.replace(/\D/g, "").slice(0, 4))} keyboardType="number-pad" secureTextEntry maxLength={4} />
        {!isVendor ? (
          <View style={{ gap: space.sm }}>
            <T v="label" color={colors.muted}>WORKS WITH TEZHELP</T>
            <View style={{ flexDirection: "row", gap: space.sm }}>
              <Chip label="Full-time" selected={f.engagement === "full_time"} onPress={() => set("engagement")("full_time")} testID="partner-engagement-full" />
              <Chip label="Part-time" selected={f.engagement === "part_time"} onPress={() => set("engagement")("part_time")} testID="partner-engagement-part" />
            </View>
            {f.engagement === "part_time" ? (
              <View style={{ gap: space.sm }} testID="partner-pay-fields">
                <T v="caption" color={colors.muted}>Part-time partners are paid per completed job and can see their earnings in the app. Set what each service pays: a rate per visit plus a rate per unit (for example per bathroom). Full-time partners are on a monthly salary and earn the per-unit incentive set on each service.</T>
                {services.filter((x) => f.categories.includes(x.category)).map((x) => {
                  const r = (f.pay_svc || {})[x.id] || { per_visit: "", per_unit: "" };
                  const setR = (k: string) => (v: string) => set("pay_svc")({ ...(f.pay_svc || {}), [x.id]: { ...r, [k]: v.replace(/[^0-9.]/g, "") } });
                  const unit = String(x.unit_label || "unit").replace(/^per /, "");
                  const visit = Number(r.per_visit) || 0, per = Number(r.per_unit) || 0;
                  return (
                    <View key={x.id} style={{ gap: 4 }} testID={`partner-pay-svc-${x.id}`}>
                      <T weight="semibold">{x.name}</T>
                      <View style={{ flexDirection: "row", gap: space.sm }}>
                        <View style={{ flex: 1 }}><Input label="Per visit ₹" value={r.per_visit} onChangeText={setR("per_visit")} keyboardType="decimal-pad" testID={`partner-pay-visit-${x.id}`} /></View>
                        <View style={{ flex: 1 }}><Input label={`Per ${unit} ₹`} value={r.per_unit} onChangeText={setR("per_unit")} keyboardType="decimal-pad" testID={`partner-pay-unit-${x.id}`} /></View>
                      </View>
                      {visit > 0 || per > 0 ? <T v="caption" color={colors.muted}>{`Example: 3 ${unit}s = ₹${(visit + per * 3).toLocaleString("en-IN")}`}</T> : null}
                    </View>
                  );
                })}
                {!f.categories.length ? <T v="caption" color={colors.muted}>Choose the service categories this partner covers to set pay for each service.</T> : null}
                <Input label="Pay per job ₹ (used for any service without its own rate)" value={f.pay_per_job} onChangeText={(v: string) => set("pay_per_job")(v.replace(/[^0-9.]/g, ""))} keyboardType="decimal-pad" testID="partner-pay-per-job" />
              </View>
            ) : null}
            {f.engagement === "full_time" && f.type === "human" ? (() => {
              const m = Number(f.salary_monthly) || 0, wd = Number(f.working_days) || 26, tds = Number(f.tds_pct) || 0;
              const inr = (n: number) => `₹${n.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
              return (
                <View style={{ gap: space.sm }} testID="partner-salary-fields">
                  <T v="caption" color={colors.muted}>Full-time partners are on a monthly salary. It is saved under Expenses as a recurring monthly cost (Salaries, no GST) and stops if the partner is made inactive or banned. A changed salary applies from next month.</T>
                  <Input label="Monthly salary ₹ (no GST)" value={f.salary_monthly} onChangeText={(v: string) => set("salary_monthly")(v.replace(/[^0-9.]/g, ""))} keyboardType="decimal-pad" testID="partner-salary-monthly" />
                  <Input label="Working days in a month (26 = 4 days off)" value={f.working_days} onChangeText={(v: string) => set("working_days")(v.replace(/\D/g, "").slice(0, 2))} keyboardType="number-pad" testID="partner-salary-days" />
                  <Input label="TDS % to withhold (optional)" value={f.tds_pct} onChangeText={(v: string) => set("tds_pct")(v.replace(/[^0-9.]/g, ""))} keyboardType="decimal-pad" testID="partner-salary-tds" />
                  {isNew ? <Input label="Salary starts on (YYYY-MM-DD, blank = today)" value={f.salary_start} onChangeText={set("salary_start")} maxLength={10} /> : null}
                  {m > 0 ? <T v="small" color={colors.muted} testID="partner-salary-preview">{`Per day ${inr(m / wd)} over ${wd} working days. ${tds ? `TDS ${tds}% = ${inr(m * tds / 100)} withheld, ${inr(m - m * tds / 100)} paid to the partner. ` : ""}Cost to TezHelp: ${inr(m)} a month.`}</T> : null}
                </View>
              );
            })() : null}
          </View>
        ) : (
          <>
            <Card style={{ gap: space.md }} testID="vendor-business">
              <T v="h3">Business</T>
              <Input label="Business name" value={f.vendor.business_name} onChangeText={(v: string) => setV("business_name", v)} testID="vendor-business-name" />
              <Input label="GST number" value={f.vendor.gst_no} onChangeText={(v: string) => setV("gst_no", v)} autoCapitalize="characters" />
              <Input label="PAN" value={f.vendor.pan_no} onChangeText={(v: string) => setV("pan_no", v)} autoCapitalize="characters" />
              <Input label="Business address" value={f.vendor.address} onChangeText={(v: string) => setV("address", v)} multiline />
              <Input label="Areas served (comma separated)" value={f.vendor.areas} onChangeText={(v: string) => setV("areas", v)} placeholder="Vasant Vihar, Gurugram" />
              <Input label="Years in business" value={f.vendor.years_in_business} onChangeText={(v: string) => setV("years_in_business", v.replace(/\D/g, ""))} keyboardType="number-pad" />
              <Input label="About their work" value={f.vendor.about} onChangeText={(v: string) => setV("about", v)} multiline />
            </Card>
            <Card style={{ gap: space.sm }} testID="vendor-verification">
              <T v="h3">Verification</T>
              <T v="caption" color={colors.muted}>Tick each check you have done yourself. Only verified vendors can be sent quote requests.</T>
              {Object.entries(VCHECKS).map(([k, l]) => (
                <View key={k} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
                  <Switch testID={`vendor-check-${k}`} value={!!f.vendor.checks[k]} onValueChange={(v) => setV("checks", { ...f.vendor.checks, [k]: v })} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
                  <T style={{ flex: 1 }}>{l}</T>
                </View>
              ))}
              <Input label="Verification notes" value={f.vendor.verification_notes} onChangeText={(v: string) => setV("verification_notes", v)} multiline />
              <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
                <Switch testID="vendor-verified-switch" disabled={!allChecked} value={!!f.vendor.verified && allChecked} onValueChange={(v) => setV("verified", v)} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
                <T style={{ flex: 1 }}>{allChecked ? (f.vendor.verified ? "Verified: can receive quote requests" : "Mark as verified") : "Tick all checks to verify"}</T>
              </View>
            </Card>
            <Input label="TezHelp margin on their quotes (%)" value={f.vendor.commission_pct} onChangeText={(v: string) => setV("commission_pct", v.replace(/[^\d.]/g, ""))} keyboardType="decimal-pad" testID="vendor-margin" />
          </>
        )}
        <View style={{ gap: space.sm }}>
          <T v="label" color={colors.muted}>{isVendor ? "SERVICES THEY PROVIDE" : "SERVICE CATEGORIES"}</T>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
            {(isVendor ? Array.from(new Set([...VENDOR_SERVICES, ...f.categories.map((c: string) => c.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, ""))])) : cats).map((c: string) => <Chip key={c} label={c.replace(/_/g, " ")} selected={f.categories.includes(c)} onPress={() => toggleCat(c)} testID={`partner-cat-${c}`} />)}
          </View>
          {isVendor ? (
            <View style={{ flexDirection: "row", gap: space.sm, alignItems: "flex-end" }}>
              <View style={{ flex: 1 }}><Input label="Add a service (e.g. AC repair, painting, plumbing)" value={extraCat} onChangeText={setExtraCat} onSubmitEditing={addCat} testID="vendor-add-service" /></View>
              <Button small variant="secondary" title="Add" onPress={addCat} disabled={!extraCat.trim()} />
            </View>
          ) : null}
        </View>
        {!isVendor ? <Card style={{ gap: space.sm }} testID="partner-weekly">
          <T v="h3">Working days & hours</T>
          {DAYS.map((d, i) => {
            const w = f.weekly[String(i)] || { on: false, start: "09:00", end: "18:00" };
            return (
              <View key={d} style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
                <Switch testID={`partner-day-${i}`} value={!!w.on} onValueChange={(v) => setDay(String(i), "on", v)} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
                <T style={{ width: 40 }}>{d}</T>
                {w.on ? (
                  <>
                    <View style={{ flex: 1 }}><Input value={w.start} onChangeText={(v: string) => setDay(String(i), "start", v)} placeholder="09:00" testID={`partner-day-${i}-start`} /></View>
                    <T color={colors.muted}>to</T>
                    <View style={{ flex: 1 }}><Input value={w.end} onChangeText={(v: string) => setDay(String(i), "end", v)} placeholder="18:00" testID={`partner-day-${i}-end`} /></View>
                  </>
                ) : <T color={colors.muted} style={{ flex: 1 }}>Day off</T>}
              </View>
            );
          })}
        </Card> : null}
        {!isVendor ? <Input testID="partner-areas-input" label="Areas they cover (localities or pincodes, comma separated)" value={f.areas || ""} onChangeText={set("areas")} placeholder="Sector 49, 122018, Golf Course Road" /> : null}
        {!isVendor ? <Input testID="partner-leave-input" label="Leave dates (YYYY-MM-DD, comma separated)" value={f.leave} onChangeText={set("leave")} placeholder="2026-12-25, 2026-12-26" /> : null}
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <Switch testID="partner-active-switch" value={f.active} onValueChange={set("active")} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
          <T style={{ flex: 1 }}>{f.active ? (isVendor ? "Active — can log in and quote" : "Active — can log in and get jobs") : "Inactive — signed out, gets nothing new"}</T>
        </View>
        {!isNew && !isVendor && f.shows_earnings ? <PartnerPay pid={String(id)} /> : null}
        {!isNew && !isVendor ? <PartnerPerformance pid={String(id)} /> : null}
        {!isNew ? <BanCard p={f} onDone={reload} /> : null}
        <Button testID="partner-save-button" title={isNew ? (isVendor ? "Add vendor" : "Add partner") : "Save changes"} loading={saving} onPress={save} />
        {!isVendor && jobs.length ? (
          <View style={{ gap: space.sm }}>
            <T v="h3">Jobs</T>
            {jobs.map((b) => (
              <Card key={b.id} onPress={() => router.push(`/admin/booking/${b.id}`)} testID={`partner-admin-job-${b.id}`} style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
                <View style={{ flex: 1 }}>
                  <T v="h3">{b.service_name}</T>
                  <T v="small" color={colors.muted}>{fmtDate(b.date)} · {fmtSlot(b.slot)} · {b.customer_name}</T>
                </View>
                <Badge label={PROGRESS_LABEL[b.progress] || b.status} status={b.status} />
              </Card>
            ))}
          </View>
        ) : null}
      </KeyboardAwareScrollView>
    </View>
  );
}
