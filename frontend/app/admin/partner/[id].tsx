import React, { useEffect, useState } from "react";
import { Switch, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, fmtDate, fmtSlot } from "@/src/api";
import ImageField from "@/src/components/ImageField";
import { PROGRESS_LABEL } from "@/src/components/Partner";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, ErrorView, Header, Input, Loading, PhoneInput, T, toast } from "@/src/ui";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const blankWeek = () => Object.fromEntries(DAYS.map((_, i) => [String(i), { on: i < 6, start: "09:00", end: "18:00" }]));

export default function PartnerEditor() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  const isNew = id === "new";
  const [f, setF] = useState<any>(isNew ? { name: "", mobile: "", pin: "", photo_url: "", categories: [], weekly: blankWeek(), leave: "", active: true } : null);
  const [jobs, setJobs] = useState<any[]>([]);
  const [cats, setCats] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api("/admin/partner-categories").then(setCats).catch(() => {});
    if (!isNew) api(`/admin/partners/${id}`).then((p) => {
      setF({ ...p, pin: "", leave: (p.leave_dates || []).join(", "), active: p.status === "active" });
      setJobs(p.jobs || []);
    }).catch((e) => setError(e.message));
  }, [id, isNew]);

  if (error) return <View style={{ flex: 1, backgroundColor: colors.surface }}><Header title="Partner" /><ErrorView message={error} /></View>;
  if (!f) return <Loading />;
  const set = (k: string) => (v: any) => setF((p: any) => ({ ...p, [k]: v }));
  const setDay = (d: string, k: string, v: any) => setF((p: any) => ({ ...p, weekly: { ...p.weekly, [d]: { ...p.weekly[d], [k]: v } } }));
  const toggleCat = (c: string) => set("categories")(f.categories.includes(c) ? f.categories.filter((x: string) => x !== c) : [...f.categories, c]);

  const save = async () => {
    if (isNew && !/^\d{4}$/.test(f.pin)) return toast("Set a 4-digit login PIN", "error");
    if (!f.categories.length) return toast("Assign at least one service category", "error");
    setSaving(true);
    try {
      const body = { name: f.name, mobile: f.mobile, pin: f.pin || null, photo_url: f.photo_url, categories: f.categories, weekly: f.weekly,
        leave_dates: f.leave.split(",").map((s: string) => s.trim()).filter(Boolean), active: f.active };
      await api(isNew ? "/admin/partners" : `/admin/partners/${id}`, { method: isNew ? "POST" : "PUT", body });
      toast(isNew ? "Partner added" : "Partner updated");
      router.canGoBack() ? router.back() : router.replace("/admin");
    } catch (e: any) { toast(e.message, "error"); } finally { setSaving(false); }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={isNew ? "New service partner" : f.name} subtitle={!isNew ? (f.online ? "Online" : "Offline") : undefined} />
      <KeyboardAwareScrollView bottomOffset={24} contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        <ImageField label="Profile photo" shape="square" value={f.photo_url} onChange={set("photo_url")} testID="partner-photo" />
        <Input testID="partner-name-input" label="Full name" value={f.name} onChangeText={set("name")} />
        <PhoneInput testID="partner-mobile-input" label="Phone number" value={f.mobile} onChangeText={set("mobile")} />
        <Input testID="partner-pin-input" label={isNew ? "Login PIN (4 digits)" : "New login PIN (leave blank to keep)"} value={f.pin} onChangeText={(v: string) => set("pin")(v.replace(/\D/g, "").slice(0, 4))} keyboardType="number-pad" secureTextEntry maxLength={4} />
        <View style={{ gap: space.sm }}>
          <T v="label" color={colors.muted}>SERVICE CATEGORIES</T>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
            {cats.map((c) => <Chip key={c} label={c} selected={f.categories.includes(c)} onPress={() => toggleCat(c)} testID={`partner-cat-${c}`} />)}
          </View>
        </View>
        <Card style={{ gap: space.sm }} testID="partner-weekly">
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
        </Card>
        <Input testID="partner-leave-input" label="Leave dates (YYYY-MM-DD, comma separated)" value={f.leave} onChangeText={set("leave")} placeholder="2026-12-25, 2026-12-26" />
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <Switch testID="partner-active-switch" value={f.active} onValueChange={set("active")} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
          <T style={{ flex: 1 }}>{f.active ? "Active — can log in and get jobs" : "Inactive — signed out, gets no jobs"}</T>
        </View>
        <Button testID="partner-save-button" title={isNew ? "Add partner" : "Save changes"} loading={saving} onPress={save} />
        {jobs.length ? (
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
