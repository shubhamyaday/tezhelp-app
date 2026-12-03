import React from "react";
import { Pressable, View } from "react-native";
import { useRouter } from "expo-router";

import { radius, space, useTheme } from "@/src/theme";
import { Icon, T } from "@/src/ui";

export const GOLD = "#E9C44D";

/** The Tez AI mark: a gold flash on brand green. Used in the tab bar, the banner and the Home card. */
export function TezBadge({ size = 44 }: { size?: number }) {
  const { colors } = useTheme();
  return (
    <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: colors.brandPrimary, borderWidth: Math.max(1.5, size / 22), borderColor: GOLD, alignItems: "center", justifyContent: "center" }}>
      <Icon name="zap" size={Math.round(size * 0.54)} color={GOLD} />
    </View>
  );
}

/** Introduces Tez AI: what it does for the customer, and that it comes with membership. */
export default function TezAiBanner({ member, limit }: { member?: boolean; limit?: number }) {
  const { colors } = useTheme();
  const router = useRouter();
  const points = [
    "Ask about your bookings, plans and home any time",
    "Tell Tez what your home needs, and it keeps track for you",
    limit && limit > 0 ? `Up to ${limit} messages a day with membership` : "Included with your membership",
  ];
  return (
    <Pressable onPress={() => router.push("/tez" as any)} testID="tez-ai-banner" accessibilityRole="button" accessibilityLabel="Open Tez AI"
      style={{ backgroundColor: colors.brandPrimary, borderRadius: radius.lg, padding: space.lg, gap: space.md, borderWidth: 1.5, borderColor: GOLD }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
        <TezBadge size={52} />
        <View style={{ flex: 1 }}>
          <T v="h2" color={GOLD}>Tez AI</T>
          <T v="small" color={colors.onBrand} style={{ opacity: 0.9 }}>Your home&apos;s personal assistant</T>
        </View>
        <View style={{ backgroundColor: GOLD, borderRadius: radius.pill, paddingHorizontal: space.md, paddingVertical: 4 }}>
          <T v="caption" weight="bold" color="#3A2A00">{member ? "INCLUDED" : "MEMBERS"}</T>
        </View>
      </View>
      <View style={{ gap: space.xs }}>
        {points.map((p) => (
          <View key={p} style={{ flexDirection: "row", gap: space.sm, alignItems: "flex-start" }}>
            <Icon name="check" size={16} color={GOLD} style={{ marginTop: 2 }} />
            <T v="small" color={colors.onBrand} style={{ flex: 1 }}>{p}</T>
          </View>
        ))}
      </View>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 4 }}>
        <T v="small" weight="bold" color={GOLD}>{member ? "Ask Tez" : "Try Tez"}</T>
        <Icon name="arrow-right" size={16} color={GOLD} />
      </View>
    </Pressable>
  );
}
