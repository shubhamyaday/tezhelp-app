import React, { useState } from "react";
import { Linking, View } from "react-native";
import { useRouter } from "expo-router";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import { LANGS, useT } from "@/src/i18n";
import { SERVICE, Stepper, istTime, qtyText, rupees, usePoll , OptionGrid } from "@/src/laundry/kit";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Chip, Input, Loading, T, toast } from "@/src/ui";

const BIG = { fontSize: 18, lineHeight: 26 } as const;

export function EarningsTab({ me, reloadMe, tick }: { me: any; reloadMe: () => void; tick: number }) {
  const { colors } = useTheme();
  const { t } = useT();
  const { data, reload } = usePoll<any>("/laundry/pro/earnings", [tick], 20);
  const hist = usePoll<any[]>("/laundry/pro/history", [tick], 30);
  const [amt, setAmt] = useState("");
  const [busy, setBusy] = useState(false);
  if (me.status !== "active") return <Card tone="sage"><T style={BIG}>{t("Earnings start after TezHelp approves you.")}</T></Card>;
  if (!data) return <Loading />;
  const withdraw = async (a: number) => {
    setBusy(true);
    try { await api("/laundry/pro/withdraw", { body: { amount: a } }); toast(t("Payout requested")); setAmt(""); reload(); reloadMe(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  return (
    <View style={{ gap: space.lg }}>
      <Card tone="brand" style={{ gap: 4 }}>
        <T style={BIG} color="#FFD9E3">{t("Available to withdraw")}</T>
        <T testID="balance" weight="extrabold" color="#fff" style={{ fontSize: 40, lineHeight: 48 }}>{rupees(data.available)}</T>
        {data.requested ? <T color="#FFD9E3" style={BIG}>{t("{amount} is waiting to be paid to your UPI ID", { amount: rupees(data.requested) })}</T> : <T color="#FFD9E3" style={BIG}>{t("TezHelp pays your requests to your UPI ID")}</T>}
      </Card>
      <View style={{ flexDirection: "row", gap: space.md }}>
        <Card style={{ flex: 1, backgroundColor: colors.aquaSoft, borderColor: colors.aquaMid }}><T color={colors.aquaInk}>{t("Today")}</T><T v="h1" color={colors.aquaInk}>{rupees(data.today)}</T></Card>
        <Card style={{ flex: 1, backgroundColor: colors.sunSoft, borderColor: colors.sunMid }}><T color={colors.sunInk}>{t("This week")}</T><T v="h1" color={colors.sunInk}>{rupees(data.week)}</T></Card>
      </View>
      <Card style={{ gap: space.md }}>
        <T v="h3" style={{ fontSize: 19 }}>{t("Ask for a payout")}</T>
        {data.available >= data.min_withdraw ? (
          <>
            <Button testID="withdraw-all" title={`${t("Ask for")} ${rupees(data.available)}`} loading={busy} onPress={() => withdraw(data.available)} style={{ minHeight: 60 }} />
            <T color={colors.muted}>{t("TezHelp sends the money to your UPI ID and marks it paid here.")}</T>
          </>
        ) : <T style={BIG} color={colors.muted}>{t("You can withdraw once you have {amount}.", { amount: rupees(data.min_withdraw) })}</T>}
      </Card>
      {data.payouts?.length ? (
        <Card style={{ gap: space.sm }}>
          <T v="h3" style={{ fontSize: 19 }}>{t("Your payouts")}</T>
          {data.payouts.map((p: any) => (
            <View key={p.id} style={{ flexDirection: "row", justifyContent: "space-between", gap: space.md }}>
              <T color={colors.muted}>{istTime(p.paid_at || p.requested_at)} · {p.status === "paid" ? t("Paid") : p.status === "rejected" ? t("Not sent") : t("Waiting")}</T>
              <T weight="bold">{rupees(p.amount)}</T>
            </View>
          ))}
        </Card>
      ) : null}
      <T v="h2" style={{ fontSize: 22 }}>{t("Done jobs")}</T>
      {hist.data?.map((j) => (
        <Card key={j.id} style={{ gap: 4 }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between" }}><T weight="bold" style={BIG}>{j.no}</T><T weight="bold" color={colors.success} style={BIG}>{rupees(j.pro_earning + (j.tip || 0))}</T></View>
          <T color={colors.muted}>{SERVICE[j.service]} · {qtyText(j.service, j.final_grams || j.est_grams)} · {istTime(j.delivered_at)}{j.rating ? ` · ★${j.rating}` : ""}</T>
        </Card>
      ))}
      {hist.data && !hist.data.length ? <T color={colors.muted} style={BIG}>{t("No finished jobs yet.")}</T> : null}
    </View>
  );
}

/** Shown only to Pros TezHelp has given special access. She picks how far she will travel for a job. */
function SpecialAccess({ me, reloadMe }: { me: any; reloadMe: () => void }) {
  const { colors } = useTheme();
  const { t } = useT();
  const s = me.special || {};
  const max = s.max_km || 15;
  const [all, setAll] = useState(!!s.all_gurgaon);
  const [km, setKm] = useState<number>(Math.min(s.radius_km || 0, max));
  const save = async () => {
    try { await api("/laundry/pro/special", { method: "PUT", body: { all_gurgaon: all, radius_km: km } }); toast(t("Saved")); reloadMe(); } catch (e: any) { toast(e.message, "error"); }
  };
  return (
    <Card testID="special-access" style={{ gap: space.md, backgroundColor: colors.sunSoft, borderColor: colors.sunMid }}>
      <T v="label" color={colors.sunInk}>{t("SPECIAL ACCESS")}</T>
      <T color={colors.sunInk}>{t("TezHelp lets you take jobs outside your own pincode while we are growing. Choose how far you will go.")}</T>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.md }}>
        <View style={{ flex: 1 }}><T weight="bold">{t("Distance from your home")}</T><T v="caption" color={colors.muted}>{km ? t("Jobs up to {km} km away", { km }) : t("Only your own pincode")}</T></View>
        <Stepper value={km} onChange={setKm} min={0} max={max} step={1} unit="km" />
      </View>
      <Button testID="special-all" variant={all ? "primary" : "outline"} title={all ? t("Taking any job in Gurugram") : t("Take any job in Gurugram")} onPress={() => setAll(!all)} />
      <Button testID="special-save" small variant="secondary" title={t("Save")} onPress={save} />
    </Card>
  );
}

export function MeTab({ me, reloadMe }: { me: any; reloadMe: () => void }) {
  const { colors } = useTheme();
  const { t, lang, setLang } = useT();
  const router = useRouter();
  const { signOut } = useAuth();
  const [upi, setUpi] = useState(me.upi || "");
  const next = me.next_level_points;
  const holiday = async (on: boolean) => {
    const d = new Date(Date.now() + 86400000 * 3).toISOString().slice(0, 10);
    try { await api("/laundry/pro/holiday", { body: { until: on ? d : null } }); toast(on ? t("Holiday mode on for 3 days") : t("Welcome back")); reloadMe(); } catch (e: any) { toast(e.message, "error"); }
  };
  return (
    <View style={{ gap: space.lg }}>
      <View><T v="h1" style={{ fontSize: 26 }}>{me.name}</T><T color={colors.muted} style={BIG}>{me.pincode} · {me.flat}, {me.address}</T></View>
      <Card style={{ gap: space.sm }}>
        <T v="label" color={colors.muted}>{t("YOUR LEVEL")}</T>
        <T v="h1" color={colors.brandPrimary} testID="pro-level">{t(me.level)} · {me.points} {t("points")}</T>
        {next ? <T style={BIG} color={colors.muted}>{t("{n} more points for the next level", { n: next - me.points })}</T> : <T style={BIG} color={colors.muted}>{t("You are at the top level")}</T>}
        <T color={colors.muted}>{me.unlock?.iron ? t("Ironing unlocked") : t("Ironing unlocks at Trusted level")}{" · "}{me.unlock?.express ? t("Express unlocked") : t("Express unlocks at Star level")}</T>
        {me.rating ? <T style={BIG}>★ {me.rating}</T> : null}
      </Card>
      {me.special?.granted ? <SpecialAccess me={me} reloadMe={reloadMe} /> : null}
      <Card style={{ gap: space.md }}>
        <T v="label" color={colors.muted}>{t("UPI ID")}</T>
        <Input value={upi} onChangeText={setUpi} autoCapitalize="none" placeholder="name@upi" />
        <Button small variant="secondary" title={t("Save")} onPress={async () => { try { await api("/laundry/pro/profile", { method: "PUT", body: { upi } }); toast(t("Saved")); reloadMe(); } catch (e: any) { toast(e.message, "error"); } }} />
      </Card>
      {me.status === "active" ? <Button variant="outline" title={me.holiday_until ? t("I am back from holiday") : t("Holiday mode (3 days)")} onPress={() => holiday(!me.holiday_until)} /> : null}
      <Card style={{ gap: space.md }}>
        <T v="label" color={colors.muted}>{t("LANGUAGE")}</T>
        <OptionGrid cols={2} minHeight={48} value={lang} onSelect={(k) => setLang(k as any)} items={LANGS.map((l) => ({ key: l.key, label: l.label }))} />
      </Card>
      <Button variant="outline" icon="phone" title={t("Call TezHelp support")} onPress={() => Linking.openURL("tel:9935556714")} />
      <Button testID="logout" variant="danger" title={t("Log out")} onPress={async () => { await signOut(); router.replace("/"); }} />
    </View>
  );
}
