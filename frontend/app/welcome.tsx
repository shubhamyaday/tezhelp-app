import React from "react";
import { ScrollView, View } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useT } from "@/src/i18n";
import { Logo } from "@/src/laundry/kit";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Icon, T } from "@/src/ui";

/** The first screen for someone who is not signed in. */
export default function Welcome() {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const pts: [string, string][] = [["truck", "Free pickup and delivery"], ["wallet", "₹69 a kg, wash and fold"], ["clock", "Back by 8 pm next day"], ["heart-handshake", "Washed by a neighbour you can rate"]];
  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }} contentContainerStyle={{ padding: space.xl, paddingTop: insets.top + space.xl, paddingBottom: insets.bottom + space.xl, gap: space.xl, maxWidth: 520, width: "100%", alignSelf: "center" }}>
      <Logo size={52} />
      <View style={{ gap: space.sm }}>
        <T v="display" style={{ fontSize: 34, lineHeight: 40 }}>{t("Laundry, done by a neighbour.")}</T>
        <T color={colors.muted} style={{ fontSize: 17, lineHeight: 25 }}>{t("A woman in your own society washes and irons your clothes. You see who, you rate her, you pay by the kilo.")}</T>
      </View>
      <Card style={{ gap: space.md }}>
        {pts.map(([i, l]) => <View key={l} style={{ flexDirection: "row", gap: space.md, alignItems: "center" }}><Icon name={i as any} size={22} color={colors.brandPrimary} /><T weight="semibold">{t(l)}</T></View>)}
      </Card>
      <Button testID="welcome-start" title={t("Book your first wash")} onPress={() => router.push("/auth/register")} />
      <Button testID="welcome-login" variant="outline" title={t("I have an account")} onPress={() => router.push("/auth/login")} />
      <Button testID="welcome-pro" variant="ghost" title={t("Earn as a Laundry Pro")} onPress={() => router.push("/auth/pro")} />
    </ScrollView>
  );
}
