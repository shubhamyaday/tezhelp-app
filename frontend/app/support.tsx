import React, { useEffect, useState } from "react";
import { Linking, ScrollView, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import { GuestFrame } from "@/src/laundry/guest-shell";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Header, Loading, T } from "@/src/ui";

export default function Support() {
  const { colors } = useTheme();
  const { user } = useAuth();
  const insets = useSafeAreaInsets();
  const { section } = useLocalSearchParams<{ section?: string }>();
  const [cfg, setCfg] = useState<any>(null);
  useEffect(() => { api("/app-config", { auth: false }).then(setCfg).catch(() => setCfg({})); }, []);
  const wa = cfg?.whatsapp_number ? `https://wa.me/${cfg.whatsapp_number.replace(/\D/g, "")}` : "";

  const Wrap = user ? React.Fragment : GuestFrame;
  return (
    <Wrap>
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={section === "legal" ? "Terms & privacy" : "Help & support"} />
      {!cfg ? <Loading /> : (
        <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
          {section !== "legal" ? (
            <Card style={{ gap: space.md }}>
              <T v="h2">We're here to help</T>
              <T color={colors.muted}>Questions about an order or a payment? Reach the TezHelp team.</T>
              {wa ? <Button testID="support-whatsapp-button" icon="message-circle" title="WhatsApp us" onPress={() => Linking.openURL(wa)} /> : null}
              {cfg.support_phone ? <Button testID="support-call-button" variant="outline" icon="phone" title={`Call ${cfg.support_phone}`} onPress={() => Linking.openURL(`tel:${cfg.support_phone}`)} /> : null}
              {cfg.support_email ? <Button testID="support-email-button" variant="secondary" icon="mail" title={cfg.support_email} onPress={() => Linking.openURL(`mailto:${cfg.support_email}`)} /> : null}
              {cfg.concierge_hours ? <T v="caption" color={colors.muted}>Support hours: {cfg.concierge_hours}</T> : null}
            </Card>
          ) : null}
          <Card style={{ gap: space.sm }} testID="support-terms">
            <T v="h3">Terms of service</T>
            <T v="small" color={colors.onSurfaceSecondary}>{cfg.terms_text}</T>
          </Card>
          <Card style={{ gap: space.sm }} testID="support-refund">
            <T v="h3">Refund policy</T>
            <T v="small" color={colors.onSurfaceSecondary}>{cfg.refund_text}</T>
          </Card>
          <Card style={{ gap: space.sm }} testID="support-privacy">
            <T v="h3">Privacy policy</T>
            <T v="small" color={colors.onSurfaceSecondary}>{cfg.privacy_text}</T>
          </Card>
        </ScrollView>
      )}
    </View>
    </Wrap>
  );
}
