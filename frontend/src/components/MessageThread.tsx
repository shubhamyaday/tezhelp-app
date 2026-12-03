import React, { useCallback, useEffect, useRef, useState } from "react";
import { View } from "react-native";

import { api, fmtDateTime } from "@/src/api";
import { useT } from "@/src/i18n";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Card, Input, T, toast } from "@/src/ui";

type Msg = { id: string; from: "tez" | "customer" | "vendor" | "admin"; name: string; text: string; at: string };

/** A short conversation between a vendor and the customer's side (Tez speaks for the customer). Polls while open; pushes and in-app notifications cover the rest. */
export default function MessageThread({ path, me, title, hint }: { path: string; me: "vendor" | "customer"; title?: string; hint?: string }) {
  const { colors } = useTheme();
  const { t } = useT();
  const [msgs, setMsgs] = useState<Msg[] | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const alive = useRef(true);
  const load = useCallback(async () => {
    try { const r = await api(path); if (alive.current) setMsgs(r.messages || []); } catch { if (alive.current) setMsgs((m) => m || []); }
  }, [path]);
  useEffect(() => { alive.current = true; load(); const i = setInterval(load, 20000); return () => { alive.current = false; clearInterval(i); }; }, [load]);

  const send = async () => {
    const v = text.trim();
    if (!v) return;
    setBusy(true);
    try { await api(path, { method: "POST", body: { text: v } }); setText(""); await load(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };
  const who = (m: Msg) => (m.from === me ? t("You") : m.from === "tez" ? t("Tez (for the customer)") : m.from === "vendor" ? (m.name || t("Provider")) : m.from === "admin" ? t("TezHelp") : (m.name || t("Customer")));
  return (
    <Card style={{ gap: space.sm }} testID="message-thread">
      <T v="h3">{title || t("Messages")}</T>
      {hint ? <T v="caption" color={colors.muted}>{hint}</T> : null}
      {msgs === null ? null : msgs.length === 0 ? <T v="small" color={colors.muted}>{t("No messages yet.")}</T> : msgs.map((m) => {
        const mine = m.from === me;
        return (
          <View key={m.id} style={{ alignSelf: mine ? "flex-end" : "flex-start", maxWidth: "88%", padding: space.sm, borderRadius: radius.md, backgroundColor: mine ? colors.brandTertiary : colors.surfaceTertiary, gap: 2 }}>
            <T v="caption" weight="bold" color={colors.muted}>{who(m)}</T>
            <T>{m.text}</T>
            <T v="caption" color={colors.muted}>{fmtDateTime(m.at)}</T>
          </View>
        );
      })}
      <Input value={text} onChangeText={setText} multiline placeholder={t("Write a message")} testID="message-input" />
      <Button small title={t("Send")} disabled={!text.trim()} loading={busy} onPress={send} testID="message-send" style={{ alignSelf: "flex-start" }} />
    </Card>
  );
}
