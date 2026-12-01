import React from "react";
import { Linking, View } from "react-native";

import { TeOption } from "@/src/te/types";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, T } from "@/src/ui";

// A provider found on the open web. It is never a quote or a booking: the badge and the line below say so on every card.
export function TeOptionCard({ option, onPick }: { option: TeOption; onPick: (o: TeOption) => void }) {
  const { colors } = useTheme();
  const price = option.price_text ? `${option.price_text}${option.price_unit ? ` ${option.price_unit}` : ""} (as listed by the source)` : "No price listed";
  return (
    <Card style={{ gap: space.xs }} testID={`te-option-${option.option_id}`}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "flex-start", gap: space.sm }}>
        <T weight="bold" style={{ flex: 1 }}>{option.provider_name}</T>
        <Badge label="Found online" />
      </View>
      <T v="small" color={colors.muted}>{option.service}{option.area_served ? ` · ${option.area_served}` : ""}</T>
      <T>{price}</T>
      <T v="caption" color={colors.muted}>Not verified by TezHelp. Not a quote or a booking.</T>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap", marginTop: space.xs }}>
        <Button small variant="secondary" title={`Source: ${option.source_domain || "link"}`} testID={`te-option-src-${option.option_id}`}
          onPress={() => Linking.openURL(option.source_url)} />
        <Button small title={option.shortlisted ? "Sent to TezHelp" : "Ask TezHelp to check this"} disabled={option.shortlisted}
          testID={`te-option-pick-${option.option_id}`} onPress={() => onPick(option)} />
      </View>
    </Card>
  );
}
