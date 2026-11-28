import React, { useCallback, useRef, useState } from "react";
import { FlatList, Linking, Pressable, ScrollView, TextInput, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { KeyboardStickyView } from "react-native-keyboard-controller";

import { api, money } from "@/src/api";
import { useAuth } from "@/src/auth";
import { usesNativeTabs } from "@/src/navigation";
import { font, radius, space, useTheme } from "@/src/theme";
import { Button, Card, ErrorView, Icon, Loading, Mascot, T, toast } from "@/src/ui";

type Msg = { id: string; role: "user" | "tez"; text: string; links?: { label: string; href: string }[]; whatsapp_url?: string };

function Locked() {
  const { colors } = useTheme();
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const { user } = useAuth();
  const [plan, setPlan] = useState<any>(null);
  useFocusEffect(useCallback(() => { api("/catalog/plans", { auth: false }).then((p) => setPlan(p[0])).catch(() => {}); }, []));
  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }} contentContainerStyle={{ padding: space.xl, paddingTop: insets.top + space.xxl, gap: space.lg, paddingBottom: (usesNativeTabs ? insets.bottom : 0) + space.xl }}>
      <Mascot pose="concierge" size={200} style={{ alignSelf: "center" }} />
      <T v="display" testID="tez-locked-title">Meet Tez, your personal household concierge</T>
      <T color={colors.muted}>Tez is included with every TezHelp membership. It knows your plan, visits and bookings, and connects you to a real care specialist whenever you need one.</T>
      <Card tone="sage" style={{ gap: space.sm }}>
        {["Instant answers about your visits and benefits", "Reminders when a visit is due", "A care specialist on WhatsApp"].map((t) => (
          <View key={t} style={{ flexDirection: "row", gap: space.sm }}>
            <Icon name="check" size={16} color={colors.brandPrimary} />
            <T v="small" style={{ flex: 1 }}>{t}</T>
          </View>
        ))}
      </Card>
      <Button testID="tez-explore-membership-button" title={plan ? `Explore membership · ${money(plan.price)}/${plan.billing_label || "month"}` : "Explore membership"} onPress={() => router.push("/(tabs)/membership")} />
      {!user ? <Button variant="ghost" title="Already a member? Log in" onPress={() => router.push("/auth/login")} testID="tez-login-button" /> : null}
    </ScrollView>
  );
}

export default function Tez() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const { isMember } = useAuth();
  const [ctx, setCtx] = useState<any>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const list = useRef<FlatList>(null);

  const load = useCallback(async () => {
    if (!isMember) return;
    setError("");
    try {
      const c = await api("/tez/context");
      setCtx(c);
      setMsgs(c.messages);
    } catch (e: any) {
      setError(e.message === "MEMBER_ONLY" ? "Tez is available to active members." : e.message);
    }
  }, [isMember]);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  if (!isMember) return <Locked />;

  const send = async (body: { topic?: string; text?: string }) => {
    if (sending) return;
    setSending(true);
    try {
      const r = await api("/tez/message", { body });
      setMsgs((m) => [...m, ...r.messages]);
      setText("");
      setTimeout(() => list.current?.scrollToEnd({ animated: true }), 100);
    } catch (e: any) {
      toast(e.message, "error");
    } finally {
      setSending(false);
    }
  };

  const clear = async () => {
    await api("/tez/messages", { method: "DELETE" }).catch(() => {});
    load();
  };

  const bottomChrome = usesNativeTabs ? insets.bottom : 0;

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <View style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.lg, paddingBottom: space.md, flexDirection: "row", alignItems: "center", gap: space.md, borderBottomWidth: 1, borderBottomColor: colors.divider }}>
        <Pressable testID="tez-back-button" onPress={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)/membership"))} hitSlop={8} style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
          <Icon name="chevron-left" size={22} color={colors.onSurface} />
        </Pressable>
        <View style={{ flex: 1 }}>
          <T v="h2">Tez</T>
          <T v="caption" color={colors.muted} testID="tez-context-summary">
            {ctx ? (ctx.membership.visits_total > 0 ? `${ctx.membership.plan_name} · ${ctx.membership.visits_remaining} visit(s) left` : `${ctx.membership.plan_name} · member`) : "Your personal concierge"}
          </T>
        </View>
        <Pressable testID="tez-clear-button" onPress={clear} hitSlop={8} style={{ padding: space.sm }}>
          <Icon name="refresh-cw" size={18} color={colors.muted} />
        </Pressable>
      </View>
      {error ? <ErrorView message={error} onRetry={load} /> : !ctx ? <Loading /> : (
        <FlatList
          ref={list}
          testID="tez-chat-list"
          data={msgs}
          keyExtractor={(m) => m.id}
          onContentSizeChange={() => list.current?.scrollToEnd({ animated: false })}
          contentContainerStyle={{ padding: space.lg, gap: space.md }}
          renderItem={({ item }) => {
            const mine = item.role === "user";
            return (
              <View style={{ alignSelf: mine ? "flex-end" : "flex-start", maxWidth: "86%", gap: space.sm }}>
                <View style={{ backgroundColor: mine ? colors.brandPrimary : colors.surfaceSecondary, borderWidth: mine ? 0 : 1, borderColor: colors.border, borderRadius: radius.lg, borderBottomRightRadius: mine ? 6 : radius.lg, borderBottomLeftRadius: mine ? radius.lg : 6, padding: space.md }}>
                  <T color={mine ? colors.onBrandPrimary : colors.onSurface}>{item.text}</T>
                </View>
                {item.links?.map((l: { label: string; href: string }) => (
                  <Pressable key={l.href} testID={`tez-link-${l.href.replace(/[^a-z]/gi, "")}`} onPress={() => router.push(l.href as any)} style={{ alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: space.md, minHeight: 44, borderRadius: radius.pill, backgroundColor: colors.brandTertiary }}>
                    <T v="small" weight="bold" color={colors.brandPrimary}>{l.label}</T>
                    <Icon name="arrow-right" size={14} color={colors.brandPrimary} />
                  </Pressable>
                ))}
                {item.whatsapp_url ? (
                  <Button small testID="tez-whatsapp-button" title="Continue on WhatsApp" icon="message-circle" onPress={() => Linking.openURL(item.whatsapp_url!)} style={{ alignSelf: "flex-start" }} />
                ) : null}
              </View>
            );
          }}
        />
      )}
      <KeyboardStickyView offset={{ opened: bottomChrome }}>
        <View style={{ backgroundColor: colors.surface, borderTopWidth: 1, borderTopColor: colors.divider, paddingTop: space.sm, paddingBottom: bottomChrome + space.sm }}>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} keyboardShouldPersistTaps="handled" style={{ height: 52, flexGrow: 0 }} contentContainerStyle={{ gap: space.sm, paddingHorizontal: space.lg, alignItems: "center" }}>
            {(ctx?.topics || []).map((t: any) => (
              <Pressable key={t.id} testID={`tez-topic-${t.id}`} onPress={() => send({ topic: t.id })} style={{ minHeight: 44, flexShrink: 0, paddingHorizontal: space.md, borderRadius: radius.pill, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, justifyContent: "center" }}>
                <T v="small" weight="semibold">{t.label}</T>
              </Pressable>
            ))}
          </ScrollView>
          <View style={{ flexDirection: "row", gap: space.sm, paddingHorizontal: space.lg, alignItems: "flex-end" }}>
            <TextInput
              testID="tez-message-input"
              value={text}
              onChangeText={setText}
              placeholder="Message a TezHelp care specialist…"
              placeholderTextColor={colors.muted}
              multiline
              maxLength={1000}
              style={{ flex: 1, minHeight: 48, maxHeight: 120, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, paddingHorizontal: space.lg, paddingTop: 13, paddingBottom: 13, fontFamily: font.medium, fontSize: 15, color: colors.onSurface }}
            />
            <Pressable testID="tez-send-button" disabled={!text.trim() || sending} onPress={() => send({ text })} style={{ width: 48, height: 48, borderRadius: 24, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center", opacity: !text.trim() || sending ? 0.5 : 1 }}>
              <Icon name="send" size={20} color={colors.onBrandPrimary} />
            </Pressable>
          </View>
          <T v="caption" color={colors.muted} style={{ textAlign: "center", marginTop: 6 }}>Tez answers from your account. Messages go to our team on WhatsApp{ctx?.concierge_hours ? ` · ${ctx.concierge_hours}` : ""}.</T>
        </View>
      </KeyboardStickyView>
    </View>
  );
}
