import React from "react";
import { View } from "react-native";

import { space, useTheme } from "@/src/theme";
import { Chip, Input, T } from "@/src/ui";

/** Single-choice chips used across the setup forms. Tapping the selected chip clears it. */
export function Choice({ label, options, value, onChange, testID }: { label: string; options: string[]; value?: string | null; onChange: (v: string) => void; testID?: string }) {
  const { colors } = useTheme();
  return (
    <View style={{ gap: space.xs }}>
      <T v="label" color={colors.muted}>{label}</T>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm }}>
        {options.map((o) => <Chip key={o} label={o.replace(/_/g, " ")} selected={value === o} onPress={() => onChange(value === o ? "" : o)} testID={testID ? `${testID}-${o}` : undefined} />)}
      </View>
    </View>
  );
}

export const TextField = (p: React.ComponentProps<typeof Input>) => <Input {...p} />;
