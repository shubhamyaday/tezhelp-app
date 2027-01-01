import React from "react";
import { View } from "react-native";

import { useT } from "@/src/i18n";
import { SERVICE, isPiece } from "@/src/laundry/kit";
import { radius, space, useTheme } from "@/src/theme";
import { Icon, T } from "@/src/ui";

/** "We weigh at your doorstep": how weighing works, and the minimum load of each service picked, shown as small tiles. Used by the app booking and the /order form. */
export function WeighNote({ services, minText, testID }: { services: string[]; minText: (sv: string) => string; testID?: string }) {
  const { colors } = useTheme();
  const { t } = useT();
  const counted = services.every((s) => isPiece(s));
  const points: [string, string][] = [
    ["scale", counted ? t("Counted with you at your door") : t("Weighed at your door by your Laundry Pro")],
    ["receipt", counted ? t("You pay for the actual number of pieces") : t("You pay for the actual weight, never less than the minimum")],
    ["replace", t("Change services at pickup if you need to")],
  ];
  return (
    <View testID={testID} style={{ backgroundColor: colors.brandTertiary, borderRadius: radius.lg ?? 16, padding: space.md, gap: space.md }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <View style={{ width: 36, height: 36, borderRadius: 18, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" }}>
          <Icon name="scale" size={20} color="#fff" />
        </View>
        <View style={{ flex: 1 }}>
          <T weight="extrabold" style={{ fontSize: 17 }}>{t("We weigh at your doorstep")}</T>
          <T v="caption" color={colors.muted}>{t("No need to guess the weight")}</T>
        </View>
      </View>
      <View style={{ gap: 8 }}>
        {points.map(([ic, text]) => (
          <View key={ic} style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <Icon name={ic as any} size={16} color={colors.brandPrimary} />
            <T style={{ flex: 1 }}>{text}</T>
          </View>
        ))}
      </View>
      <View style={{ gap: 6 }}>
        <T v="label" color={colors.muted}>{t("MINIMUM LOAD")}</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
          {services.map((sv) => (
            <View key={sv} style={{ flexGrow: 1, minWidth: 100, backgroundColor: colors.surfaceSecondary, borderRadius: radius.md, paddingVertical: 8, paddingHorizontal: space.md }}>
              <T weight="extrabold" style={{ fontSize: 17 }} color={colors.brandPrimary}>{minText(sv)}</T>
              <T v="caption" color={colors.muted}>{SERVICE[sv]}</T>
            </View>
          ))}
        </View>
        {services.filter((s) => !isPiece(s)).length > 1 ? <T v="caption" color={colors.muted}>{t("Washing services share one minimum load.")}</T> : null}
      </View>
    </View>
  );
}
