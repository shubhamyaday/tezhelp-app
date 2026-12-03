import React, { useCallback, useRef, useState } from "react";
import { FlatList, Linking, Pressable, TextInput, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { KeyboardStickyView } from "react-native-keyboard-controller";

import { api } from "@/src/api";
import { TeOptionCard } from "@/src/components/TeOptionCard";
import { TeProposalCard } from "@/src/components/TeProposalCard";
import { TeRequestCard } from "@/src/components/TeRequestCard";
import { usesNativeTabs } from "@/src/navigation";
import { TeBookingProposal, TeChatResponse, TeLink, TeOption, TeRequest, TeTranscriptEntry, newMessageId } from "@/src/te/types";
import { font, radius, space, useTheme } from "@/src/theme";
import { Button, ErrorView, Icon, Loading, Mascot, T, toast } from "@/src/ui";

type Msg = { id: string; role: "user" | "te"; text: string; requests?: TeRequest[]; links?: TeLink[]; options?: TeOption[]; proposals?: TeBookingProposal[]; failed?: boolean };

const EXAMPLES = ["My washing machine isn't working", "Get my bathroom cleaned this weekend", "What do you know about my home?", "Remind me to get the AC serviced"];

export default function Tez() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const [phase, setPhase] = useState<"loading" | "ready" | "locked" | "unavailable" | "error">("loading");
  const [error, setError] = useState("");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const conv = useRef<string | null>(null);
  const list = useRef<FlatList<Msg>>(null);

  const load = useCallback(async () => {
    setError("");
    try {
      const cfg = await api("/te/config");
      if (!cfg.ready) return setPhase("unavailable");
      const latest = await api("/te/chat/latest");
      conv.current = latest.conversation_id;
      const history: Msg[] = (latest.transcript as TeTranscriptEntry[]).map((t, i) => ({ id: `h${i}`, role: t.role === "user" ? "user" : "te", text: t.text }));
      const open = await api("/te/proposals").catch(() => ({ proposals: [] }));   // anything Tez prepared that still needs the customer's decision
      if (open.proposals?.length) history.push({ id: "open-proposals", role: "te", text: "These are waiting for your approval:", proposals: open.proposals });
      setMsgs(history);
      setPhase("ready");
    } catch (e: any) {
      if (e.message === "MEMBER_ONLY") setPhase("locked");
      else { setError(e.message); setPhase("error"); }
    }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const scroll = () => setTimeout(() => list.current?.scrollToEnd({ animated: true }), 80);

  const send = async (body: string, id = newMessageId(), retry = false) => {
    const t = body.trim();
    if (!t || sending) return;
    setSending(true);
    setText("");
    setMsgs((m) => (retry ? m.map((x) => (x.id === id ? { ...x, failed: false } : x)) : [...m, { id, role: "user", text: t }]));
    scroll();
    try {
      const r: TeChatResponse = await api("/te/chat", { body: { text: t, conversation_id: conv.current, message_id: id } });
      conv.current = r.conversation_id;
      setMsgs((m) => [...m, { id: `${id}-r`, role: "te", text: r.reply, requests: r.requests, links: r.links, options: r.options, proposals: r.proposals }]);
    } catch (e: any) {
      if (e.message === "MEMBER_ONLY") return setPhase("locked");
      setMsgs((m) => m.map((x) => (x.id === id ? { ...x, failed: true } : x)));
      toast(e.message, "error");
    } finally {
      setSending(false);
      scroll();
    }
  };

  const bottomChrome = usesNativeTabs ? insets.bottom : 0;
  // Merged concierge: a real TezHelp care specialist on WhatsApp, with your plan and next booking attached (members only).
  const talkToPerson = async () => {
    const last = [...msgs].reverse().find((m) => m.role === "user")?.text;
    try {
      const r = await api("/tez/message", { body: { text: last ? `Please help me with: ${last}` : "I'd like to talk to a person." } });
      const url = r.messages?.[1]?.whatsapp_url;
      if (url) Linking.openURL(url); else toast(r.messages?.[1]?.text || "WhatsApp isn't set up yet. Use Profile > Help & support.", "error");
    } catch (e: any) { toast(e.message === "MEMBER_ONLY" ? "Talking to a person on WhatsApp is for members." : e.message, "error"); }
  };
  const header = (
    <View style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.lg, paddingBottom: space.md, flexDirection: "row", alignItems: "center", gap: space.md, borderBottomWidth: 1, borderBottomColor: colors.divider }}>
      <Pressable testID="te-back-button" onPress={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)/home"))} hitSlop={8} style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
        <Icon name="chevron-left" size={22} color={colors.onSurface} />
      </Pressable>
      <View style={{ flex: 1 }}>
        <T v="h2">Tez</T>
        <T v="caption" color={colors.muted}>Your home has Tez now</T>
      </View>
      <Pressable testID="tez-whatsapp-handoff" accessibilityLabel="Talk to a person on WhatsApp" onPress={talkToPerson} hitSlop={8} style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
        <Icon name="message-circle" size={20} color={colors.brandPrimary} />
      </Pressable>
      <Pressable testID="te-autopilot-button" accessibilityLabel="Autopilot and what Tez remembers" onPress={() => router.push("/tez-autopilot")} hitSlop={8} style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
        <Icon name="zap" size={20} color={colors.brandPrimary} />
      </Pressable>
      <Pressable testID="te-requests-button" accessibilityLabel="My requests" onPress={() => router.push("/te-requests")} hitSlop={8} style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
        <Icon name="list" size={20} color={colors.brandPrimary} />
      </Pressable>
    </View>
  );

  if (phase === "loading") return <View style={{ flex: 1, backgroundColor: colors.surface }}>{header}<Loading /></View>;
  if (phase === "error") return <View style={{ flex: 1, backgroundColor: colors.surface }}>{header}<ErrorView message={error} onRetry={load} /></View>;
  if (phase === "unavailable" || phase === "locked") {
    return (
      <View style={{ flex: 1, backgroundColor: colors.surface }}>
        {header}
        <View style={{ padding: space.xl, gap: space.lg, alignItems: "center" }}>
          <Mascot pose="concierge" size={160} />
          <T v="h2" testID="te-unavailable-title">{phase === "locked" ? "Tez is available to members" : "Tez isn't available right now"}</T>
          <T color={colors.muted} style={{ textAlign: "center" }}>
            {phase === "locked" ? "Join TezHelp membership to talk to Tez about your home." : "Please try again in a little while. Your bookings and services still work as usual."}
          </T>
          {phase === "locked" ? <Button title="Explore membership" onPress={() => router.push("/(tabs)/membership")} testID="te-locked-membership-button" /> : <Button variant="secondary" title="Try again" onPress={load} testID="te-retry-button" />}
        </View>
      </View>
    );
  }

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      {header}
      <FlatList
        ref={list}
        testID="te-chat-list"
        data={msgs}
        keyExtractor={(m) => m.id}
        keyboardShouldPersistTaps="handled"
        onContentSizeChange={() => list.current?.scrollToEnd({ animated: false })}
        contentContainerStyle={{ padding: space.lg, gap: space.md, flexGrow: 1 }}
        ListHeaderComponent={msgs.length === 0 ? (
          <View style={{ gap: space.md, paddingTop: space.lg }}>
            <T v="display" testID="te-greeting">What does your home need today?</T>
            <T color={colors.muted}>Tell me in your own words. I can look up your home, raise a request with the TezHelp team, check on one, or set a reminder.</T>
            <View style={{ gap: space.sm, marginTop: space.sm }}>
              {EXAMPLES.map((ex, i) => (
                <Pressable key={ex} testID={`te-example-${i}`} onPress={() => send(ex)} style={{ minHeight: 48, justifyContent: "center", paddingHorizontal: space.lg, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary }}>
                  <T weight="semibold">{ex}</T>
                </Pressable>
              ))}
            </View>
          </View>
        ) : undefined}
        ListFooterComponent={sending ? <T v="small" color={colors.muted} testID="te-typing" style={{ paddingTop: space.sm }}>Tez is thinking…</T> : undefined}
        renderItem={({ item }) => {
          const mine = item.role === "user";
          return (
            <View style={{ alignSelf: mine ? "flex-end" : "flex-start", maxWidth: "92%", gap: space.sm, width: mine ? undefined : "92%" }}>
              <View style={{ alignSelf: mine ? "flex-end" : "flex-start", backgroundColor: mine ? colors.brandPrimary : colors.surfaceSecondary, borderWidth: mine ? 0 : 1, borderColor: colors.border, borderRadius: radius.lg, borderBottomRightRadius: mine ? 6 : radius.lg, borderBottomLeftRadius: mine ? radius.lg : 6, padding: space.md, maxWidth: "100%" }}>
                <T color={mine ? colors.onBrandPrimary : colors.onSurface}>{item.text}</T>
              </View>
              {item.failed ? (
                <Pressable testID={`te-retry-${item.id}`} onPress={() => send(item.text, item.id, true)} style={{ alignSelf: "flex-end", minHeight: 36, justifyContent: "center" }}>
                  <T v="small" weight="bold" color={colors.error}>Couldn&apos;t send. Tap to retry</T>
                </Pressable>
              ) : null}
              {(item.requests || []).map((r) => <TeRequestCard key={r.request_id} request={r} />)}
              {(item.options || []).map((o) => <TeOptionCard key={o.option_id} option={o} onPick={(x) => send(`I'd like to go with ${x.provider_name}. Please ask TezHelp to check it and quote.`)} />)}
              {(item.proposals || []).map((p) => <TeProposalCard key={p.proposal_id} proposal={p} />)}
              {(item.links || []).map((l) => (
                <Pressable key={l.href} testID={`te-link-${l.href.replace(/[^a-z0-9]/gi, "")}`} onPress={() => router.push(l.href as any)} style={{ alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: space.md, minHeight: 44, borderRadius: radius.pill, backgroundColor: colors.brandTertiary }}>
                  <T v="small" weight="bold" color={colors.brandPrimary}>{l.label}</T>
                  <Icon name="arrow-right" size={14} color={colors.brandPrimary} />
                </Pressable>
              ))}
            </View>
          );
        }}
      />
      <KeyboardStickyView offset={{ opened: bottomChrome }}>
        <View style={{ backgroundColor: colors.surface, borderTopWidth: 1, borderTopColor: colors.divider, paddingTop: space.sm, paddingBottom: bottomChrome + space.sm }}>
          <View style={{ flexDirection: "row", gap: space.sm, paddingHorizontal: space.lg, alignItems: "flex-end" }}>
            <TextInput
              testID="te-message-input"
              accessibilityLabel="Message Tez"
              value={text}
              onChangeText={setText}
              placeholder="Tell Tez what you need…"
              placeholderTextColor={colors.muted}
              multiline
              maxLength={4000}
              style={{ flex: 1, minHeight: 48, maxHeight: 120, borderRadius: radius.lg, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, paddingHorizontal: space.lg, paddingTop: 13, paddingBottom: 13, fontFamily: font.medium, fontSize: 15, color: colors.onSurface }}
            />
            <Pressable testID="te-send-button" accessibilityLabel="Send" disabled={!text.trim() || sending} onPress={() => send(text)} style={{ width: 48, height: 48, borderRadius: 24, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center", opacity: !text.trim() || sending ? 0.5 : 1 }}>
              <Icon name="send" size={20} color={colors.onBrandPrimary} />
            </Pressable>
          </View>
          <T v="caption" color={colors.muted} style={{ textAlign: "center", marginTop: 6, paddingHorizontal: space.lg }}>Tez is an AI assistant. It can&apos;t book or take payments. Tap the chat icon to talk to a person on WhatsApp.</T>
        </View>
      </KeyboardStickyView>
    </View>
  );
}
