import React, { useState } from "react";
import { Linking, Platform, ScrollView, View } from "react-native";
import { useLocalSearchParams } from "expo-router";

import { AppLinks } from "@/src/laundry/app-links";
import { GuestFrame } from "@/src/laundry/guest-shell";
import { PilotForm } from "@/src/laundry/pilot-form";
import { space, useTheme } from "@/src/theme";
import { Button, Card, T } from "@/src/ui";

/** Public order form, no login. The customer gets a tracking link when it is placed. */
export default function OrderPage() {
  const { colors } = useTheme();
  const [done, setDone] = useState<any>(null);
  const { code } = useLocalSearchParams<{ code?: string }>();
  const open = (u: string) => (Platform.OS === "web" ? (window.location.href = u) : Linking.openURL(u));
  return (
    <GuestFrame>
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }} contentContainerStyle={{ padding: space.lg, gap: space.lg, maxWidth: 560, width: "100%", alignSelf: "center" }}>
      <T v="h2">Book a laundry pickup</T>
      <T color={colors.muted}>No account needed to book. Free pickup and delivery. We will message you on WhatsApp and share a link to track your order.</T>
      {done ? (
        <Card tone="sage" style={{ gap: space.sm }} testID="order-done">
          <T v="h3">Order {done.no} placed</T>
          <T>We will assign a Laundry Pro and message you on WhatsApp. Save your tracking link to see progress and pay by UPI.</T>
          <Button title="Track my order" onPress={() => open(done.track_url)} testID="order-track" />
          {Platform.OS === "web" ? <AppLinks /> : null}
        </Card>
      ) : <PilotForm onDone={setDone} initialCode={typeof code === "string" ? code : undefined} />}
    </ScrollView>
    </GuestFrame>
  );
}
