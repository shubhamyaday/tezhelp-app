import React, { useState } from "react";
import { Linking, View } from "react-native";

import { currentFix } from "@/src/utils/location";
import { space, useTheme } from "@/src/theme";
import { Button, T } from "@/src/ui";

export type Point = { lat: number; lng: number };

/** Phone version: stand at your door and tap the button. (The draggable map is on the website.) */
export default function MapPicker({ value, onChange }: { pincode: string; value: Point | null; onChange: (p: Point) => void }) {
  const { colors } = useTheme();
  const [note, setNote] = useState("");
  const here = async () => {
    setNote("Finding you…");
    const f = await currentFix(15000);
    if (!f) return setNote("Could not read your location. Allow location for TezHelp in your phone settings.");
    setNote(""); onChange({ lat: +f.lat.toFixed(6), lng: +f.lng.toFixed(6) });
  };
  return (
    <View style={{ gap: space.sm }}>
      <Button icon="locate-fixed" variant={value ? "outline" : "primary"} title={value ? "Update my location" : "Pin my current location"} onPress={here} testID="map-here" />
      <T v="caption" color={value ? colors.success : colors.muted}>{value ? `Pinned: ${value.lat}, ${value.lng}` : "Stand at your door and tap the button. Your Pro will use this to find you."}</T>
      {value ? <T v="caption" color={colors.brandPrimary} onPress={() => Linking.openURL(`https://www.google.com/maps?q=${value.lat},${value.lng}`)}>Check on the map</T> : null}
      {note ? <T v="caption" color={colors.error}>{note}</T> : null}
    </View>
  );
}
