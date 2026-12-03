import React from "react";
import { Image } from "expo-image";
import { View } from "react-native";

import { fileUrl } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Icon, T } from "@/src/ui";

export const PROGRESS_LABEL: Record<string, string> = { assigned: "Partner assigned", on_the_way: "On the way", arrived: "Arrived", started: "In progress", completed: "Completed" };

export function Avatar({ url, size = 44 }: { url?: string; size?: number }) {
  const { colors } = useTheme();
  return url ? <Image source={{ uri: fileUrl(url) }} style={{ width: size, height: size, borderRadius: size / 2 }} contentFit="cover" /> : (
    <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
      <Icon name="user-round" size={size / 2} color={colors.brandPrimary} />
    </View>
  );
}

// Before/after photo strip shared by customer, admin and partner screens.
export function PhotoStrip({ photos, testID }: { photos?: any[]; testID?: string }) {
  const { colors } = useTheme();
  if (!photos?.length) return null;
  return (
    <View style={{ gap: space.sm }} testID={testID}>
      {(["before", "after"] as const).map((k) => {
        const list = photos.filter((p) => p.kind === k);
        return list.length ? (
          <View key={k} style={{ gap: 4 }}>
            <T v="label" color={colors.muted}>{k.toUpperCase()}</T>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
              {list.map((p) => <Image key={p.url} source={{ uri: fileUrl(p.url) }} style={{ width: 96, height: 96, borderRadius: radius.md }} contentFit="cover" />)}
            </View>
          </View>
        ) : null;
      })}
    </View>
  );
}
