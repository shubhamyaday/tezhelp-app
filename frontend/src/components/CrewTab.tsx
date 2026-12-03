import React, { useCallback, useState } from "react";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { Switch, View } from "react-native";
import { useFocusEffect } from "expo-router";

import { api } from "@/src/api";
import ImageField from "@/src/components/ImageField";
import { Avatar } from "@/src/components/Partner";
import { mark, useT } from "@/src/i18n";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Chip, Empty, ErrorView, Input, Loading, PhoneInput, Sheet, T, toast } from "@/src/ui";

const EMP: Record<string, string> = { full_time: mark("Full-time"), part_time: mark("Part-time") };
const blank = { id: "", name: "", mobile: "", pin: "", employment: "full_time", photo_url: "", active: true };

/** The vendor's own employees. They sign in to the same TezHelp partner app with their mobile number and PIN. */
export default function CrewTab({ verified }: { verified: boolean }) {
  const { colors } = useTheme();
  const { t } = useT();
  const [list, setList] = useState<any[] | null>(null);
  const [error, setError] = useState("");
  const [f, setF] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => { setError(""); try { setList(await api("/vendor/crew")); } catch (e: any) { setError(e.message); } }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  const set = (k: string) => (v: any) => setF((x: any) => ({ ...x, [k]: v }));
  const save = async () => {
    setBusy(true);
    try {
      const body = { name: f.name, mobile: f.mobile, pin: f.pin || null, employment: f.employment, photo_url: f.photo_url, active: f.active };
      await api(f.id ? `/vendor/crew/${f.id}` : "/vendor/crew", { method: f.id ? "PUT" : "POST", body });
      toast(f.id ? t("Crew member updated") : t("Crew member added")); setF(null); load();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  if (error) return <ErrorView message={error} onRetry={load} />;
  if (!list) return <Loading />;
  const bad = !f || f.name.trim().length < 2 || f.mobile.replace(/\D/g, "").length < 10 || (!f.id && f.pin.length !== 4) || (!!f.pin && f.pin.length !== 4);
  return (
    <View style={{ gap: space.md }} testID="vendor-crew">
      <T v="small" color={colors.muted}>{t("Add your employees here. They sign in to the TezHelp partner app with their mobile number and PIN, and see only the jobs you assign to them.")}</T>
      <Button small icon="plus" title={t("Add crew member")} disabled={!verified} onPress={() => setF({ ...blank })} testID="vendor-crew-add" style={{ alignSelf: "flex-start" }} />
      {!verified ? <T v="caption" color={colors.warning}>{t("You can add crew once TezHelp has verified your business.")}</T> : null}
      {list.length ? list.map((c) => (
        <Card key={c.id} testID={`vendor-crew-${c.id}`} onPress={c.status === "banned" ? undefined : () => setF({ ...c, pin: "", active: c.status === "active" })} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
          <Avatar url={c.photo_url} />
          <View style={{ flex: 1, gap: 2 }}>
            <T v="h3">{c.name}</T>
            <T v="small" color={colors.muted}>{t(EMP[c.employment] || "Full-time")} · {c.mobile}</T>
            <T v="caption" color={colors.muted}>{c.open_jobs} open job(s)</T>
            {c.status === "banned" ? <T v="caption" color={colors.error}>{t("Suspended by TezHelp. Contact TezHelp for details.")}</T> : null}
          </View>
          <Badge label={c.status === "banned" ? "suspended" : c.status === "active" ? "active" : "inactive"} status={c.status === "active" ? "active" : "paused"} />
        </Card>
      )) : <Empty icon="users" title={t("No crew yet")} text={t("Add the people who work for you. You can then give each booked job to one of them.")} />}
      <Sheet visible={!!f} onClose={() => setF(null)} title={f?.id ? t("Edit crew member") : t("Add crew member")} testID="vendor-crew-sheet">
        {f ? (
          <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled">
          <View style={{ gap: space.md }}>
            <ImageField label={t("Photo (customers see this)")} shape="square" value={f.photo_url} onChange={set("photo_url")} testID="vendor-crew-photo" />
            <Input label={t("Full name")} value={f.name} onChangeText={set("name")} maxLength={80} testID="vendor-crew-name" />
            <PhoneInput label={t("Mobile number")} value={f.mobile} onChangeText={set("mobile")} testID="vendor-crew-mobile" />
            <Input label={f.id ? t("New PIN (leave empty to keep)") : t("Login PIN (4 digits)")} value={f.pin} onChangeText={(v: string) => set("pin")(v.replace(/\D/g, "").slice(0, 4))} keyboardType="number-pad" secureTextEntry maxLength={4} testID="vendor-crew-pin" />
            <View style={{ flexDirection: "row", gap: space.sm }}>
              {Object.entries(EMP).map(([k, v]) => <Chip key={k} label={t(v)} selected={f.employment === k} onPress={() => set("employment")(k)} />)}
            </View>
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <T style={{ flex: 1 }}>{t("Active (can sign in and get jobs)")}</T>
              <Switch value={f.active} onValueChange={set("active")} trackColor={{ true: colors.brandPrimary, false: colors.border }} />
            </View>
            <Button title={f.id ? t("Save") : t("Add crew member")} disabled={bad} loading={busy} onPress={save} testID="vendor-crew-save" />
          </View>
          </KeyboardAwareScrollView>
        ) : null}
      </Sheet>
    </View>
  );
}
