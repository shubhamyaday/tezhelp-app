import React, { useState } from "react";
import { Pressable, View } from "react-native";

import { api } from "@/src/api";
import { useT } from "@/src/i18n";
import { istTime, rupees, usePoll } from "@/src/laundry/kit";
import { radius, space, useTheme } from "@/src/theme";
import { openCheckout } from "@/src/utils/razorpay";
import { Button, Card, ErrorView, Icon, Input, Loading, T, toast } from "@/src/ui";

/** Take `amount` paise through Razorpay and add it to the wallet. Resolves to the new balance, or null if the person closed the window. */
export async function addMoney(amount: number, purpose = "topup"): Promise<number | null> {
  const paise = Math.ceil(amount / 100) * 100;
  const o = await api("/laundry/wallet/topup", { body: { amount: paise, purpose } });
  try {
    const proof = await openCheckout(o);
    const r = await api("/laundry/wallet/verify", { body: proof });
    return r.balance;
  } catch (e: any) {
    if (e.message === "CANCELLED") return null;
    throw e;
  }
}

export function WalletTab({ tick }: { tick: number }) {
  const { colors } = useTheme();
  const { t } = useT();
  const [bump, setBump] = useState(0);
  const { data, error, reload } = usePoll<any>("/laundry/wallet", [tick, bump], 30);
  const [custom, setCustom] = useState("");
  const [busy, setBusy] = useState<number | null>(null);
  if (!data && !error) return <Loading />;
  if (!data) return <ErrorView message={error} onRetry={reload} />;
  const add = async (paise: number) => {
    setBusy(paise);
    try {
      const b = await addMoney(paise);
      if (b != null) { toast(t("Added {amount} to your wallet", { amount: rupees(paise) })); setCustom(""); setBump((x) => x + 1); }
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(null); }
  };
  const customPaise = Math.round((Number(custom) || 0) * 100);
  const customOk = customPaise >= data.min && customPaise <= data.max;
  return (
    <View style={{ gap: space.lg }}>
      <Card tone="sage" style={{ gap: 4 }}>
        <T v="label" color={colors.muted}>{t("WALLET BALANCE")}</T>
        <T v="h1" color={colors.success} testID="wallet-balance">{rupees(data.balance)}</T>
        <T color={colors.muted}>{t("Orders, extra payments and tips are paid from your wallet. If your clothes weigh less than you booked, the difference comes back here.")}</T>
      </Card>

      <View style={{ gap: space.sm }}>
        <T v="h3">{t("Add money")}</T>
        {!data.ready ? <Card tone="sage"><T>{t("Online payments are not switched on yet.")}</T></Card> : null}
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
          {data.presets.map((a: number) => (
            <Pressable key={a} testID={`topup-${a / 100}`} disabled={busy !== null || !data.ready} onPress={() => add(a)}
              style={{ minWidth: 96, minHeight: 52, paddingHorizontal: space.lg, borderRadius: radius.md, borderWidth: 1.5, borderColor: colors.brandPrimary, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center", opacity: busy !== null && busy !== a ? 0.5 : 1 }}>
              <T weight="bold" color={colors.brandPrimary}>{busy === a ? "…" : `+ ${rupees(a)}`}</T>
            </Pressable>
          ))}
        </View>
        <View style={{ flexDirection: "row", gap: space.sm, alignItems: "flex-end" }}>
          <View style={{ flex: 1 }}><Input label={t("Other amount (₹)")} value={custom} onChangeText={(v) => setCustom(v.replace(/\D/g, "").slice(0, 5))} keyboardType="number-pad" placeholder="750" testID="topup-custom" /></View>
          <Button small testID="topup-custom-go" title={t("Add")} disabled={!customOk || !data.ready || busy !== null} loading={busy === customPaise} onPress={() => add(customPaise)} />
        </View>
        <T v="caption" color={colors.muted}>{t("From {min} to {max} at a time. Paid securely through Razorpay.", { min: rupees(data.min), max: rupees(data.max) })}</T>
      </View>

      <View style={{ gap: space.sm }}>
        <T v="h3">{t("Wallet ledger")}</T>
        {!data.entries.length ? <T color={colors.muted}>{t("Nothing here yet. Money you add and spend will show up here.")}</T> : null}
        {data.entries.map((e: any) => (
          <Card key={e.id} testID="wallet-entry" style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
            <View style={{ width: 36, height: 36, borderRadius: 18, alignItems: "center", justifyContent: "center", backgroundColor: e.amount >= 0 ? colors.brandTertiary : colors.surface }}>
              <Icon name={e.amount >= 0 ? "arrow-down-left" : "arrow-up-right"} size={18} color={e.amount >= 0 ? colors.success : colors.muted} />
            </View>
            <View style={{ flex: 1 }}>
              <T weight="semibold">{e.label}</T>
              <T v="caption" color={colors.muted}>{istTime(e.at)}</T>
            </View>
            <View style={{ alignItems: "flex-end" }}>
              <T weight="bold" color={e.amount >= 0 ? colors.success : colors.onSurface}>{e.amount >= 0 ? "+" : "−"} {rupees(Math.abs(e.amount))}</T>
              <T v="caption" color={colors.muted}>{t("Balance")} {rupees(e.balance)}</T>
            </View>
          </Card>
        ))}
      </View>
    </View>
  );
}
