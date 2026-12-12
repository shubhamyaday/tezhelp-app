import React, { useEffect, useRef, useState } from "react";
import { Image, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, View } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api, BACKEND_URL, fileUrl, loadToken } from "@/src/api";
import { useT } from "@/src/i18n";
import { istTime, usePoll } from "@/src/laundry/kit";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Header, Icon, Input, Loading, ErrorView, T, toast } from "@/src/ui";
import { Photo, pickPhotos, takePhoto } from "@/src/utils/formPost";
import { uploadForm } from "@/src/utils/upload";

async function sendMessage(id: string, text: string, photos: Photo[]) {
  const token = await loadToken();
  if (!token) throw new Error("Please sign in again.");
  const files: Record<string, Photo> = {};
  photos.forEach((p, i) => { files[`photos#${i}`] = p; });
  const r = await uploadForm(`${BACKEND_URL}/api/laundry/orders/${id}/chat`, { headers: { Authorization: `Bearer ${token}` }, fields: { text }, files });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Could not send. Please try again.");
  return body;
}

const mins = (n: number) => (n >= 60 ? `${Math.floor(n / 60)} h ${n % 60 ? `${n % 60} min` : ""}`.trim() : `${n} min`);

/** The reply promise, shown differently to each side. The Pro gets the loud version: amber while there is time, red once the hour has passed. */
function ReplyBanner({ d }: { d: any }) {
  const { colors } = useTheme();
  const { t } = useT();
  const p = d.pending;
  if (!d.open) return null;
  if (d.me === "pro") {
    if (p && p.waiting_on === "pro") {
      const over = p.overdue;
      return (
        <View testID="reply-banner-pro" style={{ backgroundColor: over ? colors.errorSoft : colors.warningSoft, borderColor: over ? colors.error : colors.warning, borderWidth: 1.5, borderRadius: radius.md, padding: space.md, gap: 2 }}>
          <T weight="extrabold" color={over ? colors.error : colors.onSurface} style={{ fontSize: 17 }}>{over ? t("Reply now. You are {m} late.", { m: mins(-p.minutes_left) }) : t("Reply within {m}", { m: mins(Math.max(0, p.minutes_left)) })}</T>
          <T color={colors.muted}>{t("{name} wrote to you at {time}. Customers expect an answer within 1 hour.", { name: d.other.name, time: istTime(p.since) })}</T>
        </View>
      );
    }
    return <View testID="reply-banner-pro" style={{ backgroundColor: colors.brandTertiary, borderRadius: radius.md, padding: space.md }}><T color={colors.muted}>{t("Always reply to the customer within 1 hour. It counts towards your rating.")}</T></View>;
  }
  if (d.me === "customer") {
    if (p && p.waiting_on === "pro") {
      return (
        <View testID="reply-banner-customer" style={{ backgroundColor: p.overdue ? colors.warningSoft : colors.brandTertiary, borderRadius: radius.md, padding: space.md, gap: 2 }}>
          <T weight="bold">{p.overdue ? t("{name} is taking longer than usual", { name: d.other.name }) : t("{name} will reply by {time}", { name: d.other.name, time: istTime(p.due_at) })}</T>
          <T color={colors.muted}>{p.overdue ? t("TezHelp has been told and will follow up.") : t("Your Laundry Pro replies within 1 hour.")}</T>
        </View>
      );
    }
    return <View testID="reply-banner-customer" style={{ backgroundColor: colors.brandTertiary, borderRadius: radius.md, padding: space.md }}><T color={colors.muted}>{t("{name} replies within 1 hour.", { name: d.other.name })}</T></View>;
  }
  return null;
}

export function ChatScreen({ id }: { id: string }) {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const [bump, setBump] = useState(0);
  const { data: d, error, reload } = usePoll<any>(`/laundry/orders/${id}/chat`, [id, bump], 5);
  const [text, setText] = useState("");
  const [picked, setPicked] = useState<Photo[]>([]);
  const [busy, setBusy] = useState(false);
  const [zoom, setZoom] = useState("");
  const scroller = useRef<any>(null);
  const n = d?.messages?.length || 0;
  useEffect(() => { const h = setTimeout(() => scroller.current?.scrollToEnd({ animated: true }), 120); return () => clearTimeout(h); }, [n]);
  const max = d?.max_photos || 6;

  const camera = async () => {
    if (picked.length >= max) return toast(t("Up to {n} photos at a time", { n: max }), "error");
    const r = await takePhoto();
    if (r.denied) toast(t("Allow the camera in your phone settings"), "error");
    else if (r.photo) setPicked((p) => [...p, r.photo!]);
  };
  const gallery = async () => {
    const room = max - picked.length;
    if (room <= 0) return toast(t("Up to {n} photos at a time", { n: max }), "error");
    const r = await pickPhotos(room);
    if (r.length) setPicked((p) => [...p, ...r].slice(0, max));
  };
  const send = async () => {
    if (!text.trim() && !picked.length) return;
    setBusy(true);
    try { await sendMessage(id, text.trim(), picked); setText(""); setPicked([]); setBump((x) => x + 1); await reload(); } catch (e: any) { toast(e.message, "error"); } finally { setBusy(false); }
  };

  return (
    <KeyboardAvoidingView style={{ flex: 1, backgroundColor: colors.surface }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <Header title={d ? d.other.name || t("Chat") : t("Chat")} subtitle={d ? `${d.order_no} · ${d.me === "admin" ? t("Read only") : d.other.role === "pro" ? t("Your Laundry Pro") : t("Customer")}` : undefined} />
      {!d && !error ? <Loading /> : null}
      {!d && error ? <ErrorView message={error} onRetry={reload} /> : null}
      {d ? (
        <>
          <ScrollView ref={scroller} keyboardShouldPersistTaps="handled" contentContainerStyle={{ padding: space.lg, gap: space.md, maxWidth: 640, width: "100%", alignSelf: "center", flexGrow: 1 }}>
            <ReplyBanner d={d} />
            {!d.open ? <View style={{ backgroundColor: colors.brandTertiary, borderRadius: radius.md, padding: space.md }} testID="chat-closed"><T color={colors.muted}>{t(d.why_closed)}</T></View> : null}
            {!d.messages.length ? <T color={colors.muted} style={{ textAlign: "center", marginTop: space.xl }}>{d.open ? t("No messages yet. Say hello!") : ""}</T> : null}
            {d.messages.map((m: any) => {
              const mine = m.from === d.me;
              const fast = m.from === "pro" && m.replied_in_min != null;
              return (
                <View key={m.id} testID="chat-msg" style={{ alignSelf: mine ? "flex-end" : "flex-start", maxWidth: "86%", gap: 4 }}>
                  <View style={{ padding: space.md, borderRadius: radius.lg, backgroundColor: mine ? colors.brandPrimary : colors.surfaceSecondary, borderWidth: mine ? 0 : 1, borderColor: colors.border, gap: space.sm }}>
                    {m.photos?.length ? (
                      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6 }}>
                        {m.photos.map((u: string) => <Pressable key={u} onPress={() => setZoom(u)}><Image source={{ uri: fileUrl(u) }} style={{ width: m.photos.length === 1 ? 220 : 104, height: m.photos.length === 1 ? 220 : 104, borderRadius: radius.md, backgroundColor: colors.border }} /></Pressable>)}
                      </View>
                    ) : null}
                    {m.text ? <T color={mine ? "#fff" : colors.onSurface}>{m.text}</T> : null}
                  </View>
                  <View style={{ flexDirection: "row", gap: 8, alignItems: "center", alignSelf: mine ? "flex-end" : "flex-start" }}>
                    <T v="caption" color={colors.muted}>{istTime(m.at)}</T>
                    {fast ? <T v="caption" weight="bold" color={m.replied_in_min <= 60 ? colors.success : colors.error}>{m.replied_in_min <= 60 ? t("Replied in {m}", { m: mins(m.replied_in_min) }) : t("Replied after {m}", { m: mins(m.replied_in_min) })}</T> : null}
                  </View>
                </View>
              );
            })}
          </ScrollView>

          {d.open && d.me !== "admin" ? (
            <View style={{ borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors.surfaceSecondary, padding: space.md, paddingBottom: insets.bottom + space.md, gap: space.sm }}>
              {picked.length ? (
                <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>
                  {picked.map((p, i) => (
                    <View key={p.uri + i}>
                      <Image source={{ uri: p.uri }} style={{ width: 72, height: 72, borderRadius: radius.md }} />
                      <Pressable testID={`chat-photo-remove-${i}`} onPress={() => setPicked((x) => x.filter((_, j) => j !== i))} style={{ position: "absolute", top: -6, right: -6, width: 24, height: 24, borderRadius: 12, backgroundColor: colors.onSurface, alignItems: "center", justifyContent: "center" }}><Icon name="x" size={14} color="#fff" /></Pressable>
                    </View>
                  ))}
                </ScrollView>
              ) : null}
              <View style={{ flexDirection: "row", alignItems: "flex-end", gap: space.sm }}>
                <Pressable testID="chat-camera" accessibilityLabel={t("Take a photo")} onPress={camera} style={{ width: 48, height: 48, borderRadius: 24, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center" }}><Icon name="camera" size={22} color={colors.brandPrimary} /></Pressable>
                <Pressable testID="chat-gallery" accessibilityLabel={t("Choose photos")} onPress={gallery} style={{ width: 48, height: 48, borderRadius: 24, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center" }}><Icon name="image" size={22} color={colors.brandPrimary} /></Pressable>
                <View style={{ flex: 1 }}><Input value={text} onChangeText={setText} multiline maxLength={1000} placeholder={t("Write a message")} testID="chat-input" /></View>
                <Pressable testID="chat-send" accessibilityLabel={t("Send")} disabled={busy || (!text.trim() && !picked.length)} onPress={send} style={{ width: 48, height: 48, borderRadius: 24, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center", opacity: busy || (!text.trim() && !picked.length) ? 0.45 : 1 }}><Icon name="send" size={20} color="#fff" /></Pressable>
              </View>
            </View>
          ) : null}
        </>
      ) : null}

      <Modal visible={!!zoom} transparent animationType="fade" onRequestClose={() => setZoom("")}>
        <Pressable onPress={() => setZoom("")} style={{ flex: 1, backgroundColor: "rgba(0,0,0,0.88)", alignItems: "center", justifyContent: "center", padding: space.lg }}>
          {zoom ? <Image source={{ uri: fileUrl(zoom) }} resizeMode="contain" style={{ width: "100%", height: "80%" }} /> : null}
          <T color="#fff" style={{ marginTop: space.md }}>{t("Tap anywhere to close")}</T>
        </Pressable>
      </Modal>
    </KeyboardAvoidingView>
  );
}

/** The Chat button on the order and job screens: shows if it is open, unread messages, and (for the Pro) that a reply is owed. */
export function ChatButton({ orderId }: { orderId: string }) {
  const { colors } = useTheme();
  const { t } = useT();
  const router = useRouter();
  const { data: s } = usePoll<any>(`/laundry/orders/${orderId}/chat/status`, [orderId], 10);
  if (!s) return null;
  const owed = !!s.pending;
  const label = s.open ? t("Chat") : s.total ? t("View chat") : t("Chat");
  return (
    <Pressable testID="open-chat" disabled={!s.open && !s.total} onPress={() => router.push(`/chat/${orderId}` as any)} style={{ minHeight: 56, borderRadius: radius.md, borderWidth: 1.5, borderColor: owed ? colors.warning : colors.brandPrimary, backgroundColor: owed ? colors.warningSoft : colors.surfaceSecondary, flexDirection: "row", alignItems: "center", gap: space.md, paddingHorizontal: space.lg, opacity: !s.open && !s.total ? 0.6 : 1 }}>
      <Icon name="message-circle" size={22} color={colors.brandPrimary} />
      <View style={{ flex: 1 }}>
        <T weight="bold" color={colors.brandPrimary}>{label}</T>
        <T v="caption" color={colors.muted}>{s.open ? (owed ? (s.pending.overdue ? t("Reply now: more than 1 hour") : t("Reply due within {m} min", { m: Math.max(0, s.pending.minutes_left) })) : t("Message your {who}", { who: s.me === "pro" ? t("customer") : t("Laundry Pro") })) : t(s.why_closed)}</T>
      </View>
      {s.unread ? <View testID="chat-unread" style={{ minWidth: 26, height: 26, borderRadius: 13, backgroundColor: colors.error, alignItems: "center", justifyContent: "center", paddingHorizontal: 6 }}><T weight="bold" color="#fff" style={{ fontSize: 13 }}>{s.unread}</T></View> : null}
    </Pressable>
  );
}
