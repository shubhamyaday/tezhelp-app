import React, { useState } from "react";
import { Linking, Platform, View } from "react-native";
import { Image } from "expo-image";
import * as ImagePicker from "expo-image-picker";

import { BACKEND_URL, fileUrl, loadToken } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Icon, T, toast } from "@/src/ui";
import { uploadForm } from "@/src/utils/upload";

// Admin poster picker: crops to 16:9 on the phone, and the server crops again so every poster is 1600x900.
export default function ImageField({ label, value, onChange, testID, shape = "poster" }: { label: string; value: string; onChange: (url: string) => void; testID?: string; shape?: "poster" | "square" }) {
  const square = shape === "square";
  const { colors } = useTheme();
  const [busy, setBusy] = useState(false);
  const [blocked, setBlocked] = useState(false);

  const pick = async () => {
    if (Platform.OS !== "web") {
      let perm = await ImagePicker.getMediaLibraryPermissionsAsync();
      if (!perm.granted && perm.canAskAgain) perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
      if (!perm.granted) {
        setBlocked(!perm.canAskAgain);
        toast("Allow photo access to upload a poster.", "error");
        return;
      }
    }
    const res = await ImagePicker.launchImageLibraryAsync({ mediaTypes: ["images"], allowsEditing: true, aspect: square ? [1, 1] : [16, 9], quality: 0.85 });
    if (res.canceled || !res.assets?.[0]) return;
    const a = res.assets[0];
    setBusy(true);
    try {
      const token = await loadToken();
      const r = await uploadForm(`${BACKEND_URL}/api/admin/uploads?shape=${shape}`, {
        headers: { Authorization: `Bearer ${token}` },
        files: { file: { uri: a.uri, name: a.fileName ?? "poster.jpg", mimeType: a.mimeType ?? "image/jpeg" } },
      });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(body.detail || "Upload failed");
      onChange(body.url);
      toast("Image uploaded");
    } catch (e: any) {
      toast(e.message, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ gap: space.sm }} testID={testID}>
      <T v="label" color={colors.onSurfaceTertiary}>{label}</T>
      <View style={{ width: square ? 120 : "100%", aspectRatio: square ? 1 : 16 / 9, borderRadius: radius.md, overflow: "hidden", backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
        {value ? <Image source={{ uri: fileUrl(value) }} style={{ width: "100%", height: "100%" }} contentFit="cover" /> : (
          <View style={{ alignItems: "center", gap: 4 }}>
            <Icon name="image" size={28} color={colors.brandPrimary} />
            <T v="caption" color={colors.muted}>{square ? "Square photo" : "Landscape 16:9 · auto-cropped"}</T>
          </View>
        )}
      </View>
      <View style={{ flexDirection: "row", gap: space.sm }}>
        <Button icon="upload" title={value ? "Replace image" : "Upload image"} loading={busy} onPress={pick} style={{ flex: 1 }} testID={`${testID}-upload`} />
        {value ? <Button variant="secondary" title="Remove" onPress={() => onChange("")} testID={`${testID}-remove`} /> : null}
      </View>
      {blocked ? <Button small variant="outline" title="Open Settings" onPress={() => Linking.openSettings()} testID={`${testID}-settings`} /> : null}
    </View>
  );
}
