import React from "react";
import { Linking, ScrollView, View } from "react-native";

import { usePoll } from "@/src/laundry/kit";
import { space, useTheme } from "@/src/theme";
import { Button, Card, T } from "@/src/ui";

const EMAIL = "support@tezhelp.com";

/** Public page for Google Play's "account deletion" link: how to ask for the account and data to be deleted, and what is kept. */
export default function DeleteAccount() {
  const { colors } = useTheme();
  const info = usePoll<any>("/laundry/pilot/info", [], 600);
  const mail = `mailto:${EMAIL}?subject=${encodeURIComponent("Delete my TezHelp account")}&body=${encodeURIComponent("Please delete my TezHelp account and data.\n\nRegistered mobile number: \nName: ")}`;
  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }} contentContainerStyle={{ padding: space.lg, gap: space.lg, maxWidth: 640, width: "100%", alignSelf: "center" }}>
      <T v="h1" testID="delete-title">Delete your TezHelp account</T>
      <T color={colors.muted}>You can ask us to delete your TezHelp account and the personal data linked to it at any time. This applies to customers and Laundry Pros.</T>

      <Card style={{ gap: space.sm }}>
        <T v="h3">How to ask</T>
        <T>1. Send us the request from the mobile number on your account, by email or WhatsApp.</T>
        <T>2. Include your name and the registered mobile number, so we can find the account.</T>
        <T>3. We confirm with you, then delete the account within 7 days.</T>
        <View style={{ gap: space.sm, marginTop: space.sm }}>
          <Button testID="delete-email" title={`Email ${EMAIL}`} onPress={() => Linking.openURL(mail)} />
          {info.data?.whatsapp_url ? <Button testID="delete-wa" variant="outline" title="Message us on WhatsApp" onPress={() => Linking.openURL(info.data.whatsapp_url)} /> : null}
        </View>
      </Card>

      <Card style={{ gap: space.sm }}>
        <T v="h3">What we delete</T>
        <T>Your name, mobile number, email, saved addresses and map location, login PIN, notification tokens and chat messages. Your account can no longer log in.</T>
      </Card>

      <Card style={{ gap: space.sm }}>
        <T v="h3">What we keep, and for how long</T>
        <T>Order, invoice and payment records are kept without your personal details where possible, because tax and accounting rules require us to hold them. Anything a Laundry Pro or a payment provider must keep by law stays with them. Open orders or unpaid dues are settled first.</T>
      </Card>

      <T v="caption" color={colors.muted}>Questions? Write to {EMAIL}.</T>
    </ScrollView>
  );
}
