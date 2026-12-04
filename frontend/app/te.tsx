import React, { useCallback, useRef, useState } from "react";
import { FlatList, Image, Linking, Platform, Pressable, TextInput, View } from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import * as ImagePicker from "expo-image-picker";
import { useFocusEffect, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { KeyboardStickyView } from "react-native-keyboard-controller";

import { BACKEND_URL, api, loadToken } from "@/src/api";
import { uploadForm } from "@/src/utils/upload";
import { RichText, QuickAction, SuggestedReplies, TypingDots, softShadow, timeLabel } from "@/src/components/TezChatUI";
import { GOLD, TezBadge } from "@/src/components/TezAiBanner";
import { useAuth } from "@/src/auth";
import { TeOptionCard } from "@/src/components/TeOptionCard";
import { TeProposalCard } from "@/src/components/TeProposalCard";
import { TeRequestCard } from "@/src/components/TeRequestCard";
import { usesNativeTabs } from "@/src/navigation";
import { TeBookingProposal, TeChatResponse, TeLink, TeOption, TeRequest, TeTranscriptEntry, newMessageId } from "@/src/te/types";
import { font, radius, space, useTheme } from "@/src/theme";
import { Button, ErrorView, Icon, Loading, Mascot, T, toast } from "@/src/ui";

type Msg = { id: string; role: "user" | "te"; text: string; requests?: TeRequest[]; links?: TeLink[]; options?: TeOption[]; proposals?: TeBookingProposal[]; failed?: boolean; photo?: string; at?: string };


export default function Tez() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const [phase, setPhase] = useState<"loading" | "ready" | "locked" | "unavailable" | "error">("loading");
  const [error, setError] = useState("");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [photo, setPhoto] = useState<{ id: string; uri: string } | null>(null);
  const [attaching, setAttaching] = useState(false);
  const { user } = useAuth() as any;
  const [inputH, setInputH] = useState(40);
  const [focused, setFocused] = useState(false);
  const [atBottom, setAtBottom] = useState(true);
  const conv = useRef<string | null>(null);
  const list = useRef<FlatList<Msg>>(null);

  const load = useCallback(async () => {
    setError("");
    try {
      const cfg = await api("/te/config");
      if (!cfg.ready) return setPhase("unavailable");
      const latest = await api("/te/chat/latest");
      conv.current = latest.conversation_id;
      const history: Msg[] = (latest.transcript as TeTranscriptEntry[]).map((t, i) => ({ id: `h${i}`, role: t.role === "user" ? "user" : "te", text: t.text, at: t.at }));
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

  // A photo for Tez to look at: uploaded privately, attached to the next message only.
  const attach = async (camera: boolean) => {
    try {
      let perm = camera ? await ImagePicker.getCameraPermissionsAsync() : await ImagePicker.getMediaLibraryPermissionsAsync();
      if (!perm.granted && perm.canAskAgain) perm = camera ? await ImagePicker.requestCameraPermissionsAsync() : await ImagePicker.requestMediaLibraryPermissionsAsync();
      if (!perm.granted) return toast("Allow photo access to share a picture with Tez", "error");
      const opts: ImagePicker.ImagePickerOptions = { mediaTypes: ["images"], quality: 0.8 };
      const res = camera ? await ImagePicker.launchCameraAsync(opts) : await ImagePicker.launchImageLibraryAsync(opts);
      if (res.canceled || !res.assets?.[0]) return;
      const a = res.assets[0];
      setAttaching(true);
      const token = await loadToken();
      const r = await uploadForm(`${BACKEND_URL}/api/te/photo`, { headers: { Authorization: `Bearer ${token}` }, files: { file: { uri: a.uri, name: a.fileName ?? "photo.jpg", mimeType: a.mimeType ?? "image/jpeg" } } });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(body.detail || "Couldn't upload the photo");
      setPhoto({ id: body.id, uri: a.uri });
    } catch (e: any) { toast(e.message, "error"); } finally { setAttaching(false); }
  };

  const send = async (body: string, id = newMessageId(), retry = false) => {
    const t = body.trim() || (photo ? "Here's a photo. What do you think is wrong?" : "");
    if (!t || sending) return;
    const pic = retry ? null : photo;
    setSending(true);
    setText("");
    setPhoto(null);
    setMsgs((m) => (retry ? m.map((x) => (x.id === id ? { ...x, failed: false } : x)) : [...m, { id, role: "user", text: t, photo: pic?.uri, at: new Date().toISOString() }]));
    scroll();
    try {
      const r: TeChatResponse = await api("/te/chat", { body: { text: t, conversation_id: conv.current, message_id: id, photo_ids: pic ? [pic.id] : [] } });
      conv.current = r.conversation_id;
      setMsgs((m) => [...m, { id: `${id}-r`, role: "te", at: new Date().toISOString(), text: r.reply, requests: r.requests, links: r.links, options: r.options, proposals: r.proposals }]);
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
  const hdrBtn = { width: 40, height: 40, borderRadius: 20, alignItems: "center" as const, justifyContent: "center" as const };
  const header = (
    <LinearGradient colors={["#145A42", "#0F4734"]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }}
      style={{ paddingTop: insets.top + space.sm, paddingHorizontal: space.md, paddingBottom: space.md, flexDirection: "row", alignItems: "center", gap: space.sm }}>
      <Pressable testID="te-back-button" accessibilityLabel="Back" onPress={() => (router.canGoBack() ? router.back() : router.replace("/(tabs)/home"))} hitSlop={8} style={[hdrBtn, { backgroundColor: "rgba(255,255,255,0.14)" }]}>
        <Icon name="chevron-left" size={22} color="#FFFFFF" />
      </Pressable>
      <View>
        <TezBadge size={42} />
        <View style={{ position: "absolute", right: -1, bottom: -1, width: 13, height: 13, borderRadius: 7, backgroundColor: "#4ADE80", borderWidth: 2, borderColor: "#145A42" }} />
      </View>
      <View style={{ flex: 1, paddingLeft: 2 }}>
        <T v="h3" color="#FFFFFF" numberOfLines={1}>Tez</T>
        <T v="caption" color="rgba(255,255,255,0.78)" numberOfLines={1}>Your home concierge · online</T>
      </View>
      <View style={{ flexDirection: "row", backgroundColor: "rgba(255,255,255,0.14)", borderRadius: 22, padding: 2 }}>
        <Pressable testID="tez-whatsapp-handoff" accessibilityLabel="Talk to a person on WhatsApp" onPress={talkToPerson} hitSlop={6} style={hdrBtn}>
          <Icon name="message-circle" size={19} color="#FFFFFF" />
        </Pressable>
        <Pressable testID="te-autopilot-button" accessibilityLabel="Autopilot and what Tez remembers" onPress={() => router.push("/tez-autopilot")} hitSlop={6} style={hdrBtn}>
          <Icon name="zap" size={19} color={GOLD} />
        </Pressable>
        <Pressable testID="te-requests-button" accessibilityLabel="My requests" onPress={() => router.push("/te-requests")} hitSlop={6} style={hdrBtn}>
          <Icon name="list" size={19} color="#FFFFFF" />
        </Pressable>
      </View>
    </LinearGradient>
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

  const first = String(user?.name || "").trim().split(/\s+/)[0];
  const last = msgs[msgs.length - 1];
  const asksYesNo = !sending && last?.role === "te" && /\?\s*$/.test(last.text.trim()) && /(want me|shall i|would you like|do you want|should i|ready to)/i.test(last.text);
  const needsAttention = !!last?.proposals?.length;

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      {header}
      <View style={{ flex: 1, width: "100%", maxWidth: 680, alignSelf: "center" }}>
      <FlatList
        ref={list}
        testID="te-chat-list"
        data={msgs}
        keyExtractor={(m) => m.id}
        keyboardShouldPersistTaps="handled"
        onContentSizeChange={() => { if (atBottom) list.current?.scrollToEnd({ animated: false }); }}
        onScroll={(e) => { const { contentOffset, contentSize, layoutMeasurement } = e.nativeEvent; setAtBottom(contentSize.height - contentOffset.y - layoutMeasurement.height < 120); }}
        scrollEventThrottle={100}
        contentContainerStyle={{ padding: space.lg, gap: 6, flexGrow: 1 }}
        ListHeaderComponent={msgs.length === 0 ? (
          <View style={{ gap: space.lg, paddingTop: space.xl, alignItems: "center" }}>
            <TezBadge size={76} />
            <View style={{ gap: 4, alignItems: "center" }}>
              <T v="display" testID="te-greeting" style={{ textAlign: "center" }}>{first ? `Hi ${first}, what does your home need?` : "What does your home need today?"}</T>
              <T color={colors.muted} style={{ textAlign: "center" }}>Tell me in your own words, or start with one of these.</T>
            </View>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.md, alignSelf: "stretch" }}>
              <QuickAction testID="te-example-0" icon="calendar" title="Book a visit" sub="Your bathroom or kitchen care, at a time that suits you" onPress={() => send("I'd like to book a visit")} />
              <QuickAction testID="te-example-1" icon="wrench" title="Fix something" sub="Get quotes from verified providers and I'll manage the job" onPress={() => send("Something at home needs fixing")} />
              <QuickAction testID="te-example-2" icon="camera" title="Show me a photo" sub="Send a picture of the problem and I'll tell you what I see" onPress={() => attach(false)} />
              <QuickAction testID="te-example-3" icon="bell" title="Set a reminder" sub="AC service, filter change, anything recurring" onPress={() => send("Remind me to get the AC serviced")} />
            </View>
          </View>
        ) : undefined}
        ListFooterComponent={(
          <View style={{ gap: space.sm, paddingTop: 2 }}>
            {sending ? (
              <View style={{ flexDirection: "row", alignItems: "flex-end", gap: 8 }}>
                <TezBadge size={28} />
                <View style={[{ backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border, borderRadius: 20, borderBottomLeftRadius: 6, paddingHorizontal: 12 }, softShadow]}><TypingDots /></View>
              </View>
            ) : null}
            {asksYesNo && !needsAttention ? <SuggestedReplies options={["Yes, go ahead", "Not now"]} onPick={(o) => send(o)} /> : null}
          </View>
        )}
        renderItem={({ item, index }) => {
          const mine = item.role === "user";
          const prev = msgs[index - 1];
          const next = msgs[index + 1];
          const firstInGroup = !prev || prev.role !== item.role;
          const lastInGroup = !next || next.role !== item.role;
          const showTime = lastInGroup && !!item.at && !item.failed;
          const bubble = {
            borderRadius: 20, paddingHorizontal: 14, paddingVertical: 10,
            ...(mine ? { borderBottomRightRadius: lastInGroup ? 6 : 20 } : { borderBottomLeftRadius: lastInGroup ? 6 : 20 }),
          };
          return (
            <View style={{ marginTop: firstInGroup ? space.sm : 0, gap: space.sm }}>
              <View style={{ flexDirection: "row", justifyContent: mine ? "flex-end" : "flex-start", alignItems: "flex-end", gap: 8 }}>
                {!mine ? (lastInGroup ? <TezBadge size={28} /> : <View style={{ width: 28 }} />) : null}
                <View style={{ maxWidth: "80%", flexShrink: 1 }}>
                  <View style={[bubble, mine ? { backgroundColor: colors.brandPrimary } : [{ backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border }, softShadow]]}>
                    {item.photo ? <Image source={{ uri: item.photo }} style={{ width: 200, height: 160, borderRadius: radius.md, marginBottom: item.text ? space.sm : 0 }} accessibilityLabel="Photo you sent" /> : null}
                    {mine ? <T color={colors.onBrandPrimary} style={{ lineHeight: 22 }}>{item.text}</T> : <RichText text={item.text} color={colors.onSurface} />}
                  </View>
                  {showTime ? <T v="caption" color={colors.muted} style={{ marginTop: 3, alignSelf: mine ? "flex-end" : "flex-start", paddingHorizontal: 4, fontSize: 11 }}>{timeLabel(item.at)}</T> : null}
                </View>
              </View>
              {item.failed ? (
                <Pressable testID={`te-retry-${item.id}`} onPress={() => send(item.text, item.id, true)} style={{ alignSelf: "flex-end", flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: space.md, minHeight: 36, borderRadius: radius.pill, backgroundColor: colors.errorSoft }}>
                  <Icon name="refresh-cw" size={13} color={colors.error} />
                  <T v="small" weight="bold" color={colors.error}>Not sent. Tap to retry</T>
                </Pressable>
              ) : null}
              <View style={{ paddingLeft: mine ? 0 : 36, gap: space.sm, maxWidth: 440 }}>
                {(item.requests || []).map((r) => <TeRequestCard key={r.request_id} request={r} />)}
                {(item.options || []).map((o) => <TeOptionCard key={o.option_id} option={o} onPick={(x) => send(`I'd like to go with ${x.provider_name}. Please ask TezHelp to check it and quote.`)} />)}
                {(item.proposals || []).map((p) => <TeProposalCard key={p.proposal_id} proposal={p} onEdit={(x) => send(x)} />)}
                {(item.links || []).map((l) => (
                  <Pressable key={l.href} testID={`te-link-${l.href.replace(/[^a-z0-9]/gi, "")}`} onPress={() => router.push(l.href as any)} style={{ alignSelf: "flex-start", flexDirection: "row", alignItems: "center", gap: 6, minHeight: 40, paddingHorizontal: space.lg, borderRadius: radius.pill, backgroundColor: colors.brandTertiary }}>
                    <T v="small" weight="bold" color={colors.brandPrimary}>{l.label}</T>
                    <Icon name="arrow-right" size={14} color={colors.brandPrimary} />
                  </Pressable>
                ))}
              </View>
            </View>
          );
        }}
      />
      {!atBottom && msgs.length > 3 ? (
        <Pressable testID="te-scroll-bottom" accessibilityLabel="Scroll to latest" onPress={() => list.current?.scrollToEnd({ animated: true })}
          style={[{ position: "absolute", right: space.lg, bottom: 120 + bottomChrome, width: 40, height: 40, borderRadius: 20, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border, alignItems: "center", justifyContent: "center" }, softShadow]}>
          <Icon name="chevron-down" size={20} color={colors.brandPrimary} />
        </Pressable>
      ) : null}
      <KeyboardStickyView offset={{ opened: bottomChrome }}>
        <View style={{ backgroundColor: colors.surface, paddingTop: space.sm, paddingBottom: bottomChrome + space.sm }}>
          {photo ? (
            <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm, marginHorizontal: space.lg, marginBottom: space.sm, padding: space.sm, borderRadius: radius.md, backgroundColor: colors.brandTertiary }}>
              <Image source={{ uri: photo.uri }} style={{ width: 48, height: 48, borderRadius: radius.sm }} />
              <T v="small" color={colors.onSurface} style={{ flex: 1 }}>Photo ready. Add a line about the problem, or just send it.</T>
              <Pressable testID="te-photo-remove" accessibilityLabel="Remove photo" onPress={() => setPhoto(null)} hitSlop={8}><Icon name="x" size={18} color={colors.muted} /></Pressable>
            </View>
          ) : null}
          <View style={[{ flexDirection: "row", alignItems: "flex-end", gap: 6, marginHorizontal: space.lg, padding: 6, borderRadius: 28, borderWidth: 1.5, borderColor: focused ? colors.brandPrimary : colors.border, backgroundColor: colors.surfaceSecondary }, softShadow]}>
            <Pressable testID="te-photo-button" accessibilityLabel="Attach a photo" disabled={attaching || sending} onPress={() => attach(false)} onLongPress={() => attach(true)} style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center", opacity: attaching ? 0.5 : 1 }}>
              <Icon name="camera" size={19} color={colors.brandPrimary} />
            </Pressable>
            <TextInput
              testID="te-message-input"
              accessibilityLabel="Message Tez"
              value={text}
              onChangeText={setText}
              onFocus={() => setFocused(true)}
              onBlur={() => setFocused(false)}
              placeholder="Message Tez…"
              placeholderTextColor={colors.muted}
              multiline
              {...({ rows: 1 } as any)}
              maxLength={4000}
              onContentSizeChange={(e) => setInputH(Math.min(120, Math.max(40, Math.ceil(e.nativeEvent.contentSize.height))))}
              style={{ flex: 1, height: text ? inputH : 40, minHeight: 40, maxHeight: 120, paddingHorizontal: 6, paddingTop: Platform.OS === "web" ? 9 : 8, paddingBottom: 8, textAlignVertical: "center", fontFamily: font.regular, fontSize: 16, color: colors.onSurface, outlineStyle: "none" as any }}
            />
            <Pressable testID="te-send-button" accessibilityLabel="Send" disabled={(!text.trim() && !photo) || sending} onPress={() => send(text)}
              style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: (!text.trim() && !photo) || sending ? colors.surfaceTertiary : colors.brandPrimary, alignItems: "center", justifyContent: "center" }}>
              <Icon name="send" size={18} color={(!text.trim() && !photo) || sending ? colors.muted : colors.onBrandPrimary} />
            </Pressable>
          </View>
          <T v="caption" color={colors.muted} style={{ textAlign: "center", marginTop: 6, paddingHorizontal: space.lg, fontSize: 11 }}>Tez is AI. Bookings and payments always wait for your approval.</T>
        </View>
      </KeyboardStickyView>
      </View>
    </View>
  );
}
