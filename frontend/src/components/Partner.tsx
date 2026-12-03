import React from "react";
import { Image } from "expo-image";
import { View } from "react-native";

import { fileUrl } from "@/src/api";
import { mark, useT } from "@/src/i18n";
import { radius, space, useTheme } from "@/src/theme";
import { Icon, T } from "@/src/ui";

// Kept in English here and translated where shown (progressLabel), so one table serves every language.
export const PROGRESS_LABEL: Record<string, string> = { assigned: mark("Partner assigned"), on_the_way: mark("On the way"), arrived: mark("Arrived"), started: mark("In progress"), completed: mark("Completed") };
const STATUS_LABEL: Record<string, string> = { confirmed: mark("Confirmed"), completed: mark("Completed"), cancelled: mark("Cancelled"), in_progress: mark("In progress"), pending_payment: mark("Waiting for payment") };
export const progressLabel = (t: (s: string) => string, progress?: string, status?: string) => t(PROGRESS_LABEL[progress || ""] || STATUS_LABEL[status || ""] || status || "");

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
  const { t } = useT();
  if (!photos?.length) return null;
  return (
    <View style={{ gap: space.sm }} testID={testID}>
      {(["before", "after"] as const).map((k) => {
        const list = photos.filter((p) => p.kind === k);
        return list.length ? (
          <View key={k} style={{ gap: 4 }}>
            <T v="label" color={colors.muted}>{k === "before" ? t("BEFORE") : t("AFTER")}</T>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
              {list.map((p) => <Image key={p.url} source={{ uri: fileUrl(p.url) }} style={{ width: 96, height: 96, borderRadius: radius.md }} contentFit="cover" />)}
            </View>
          </View>
        ) : null;
      })}
    </View>
  );
}
