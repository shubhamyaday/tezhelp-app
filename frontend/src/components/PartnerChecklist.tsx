import React, { useState } from "react";
import { Pressable, View } from "react-native";

import { space, useTheme } from "@/src/theme";
import { postForm, takePhoto } from "@/src/utils/formPost";
import { Card, Icon, Section, T, toast } from "@/src/ui";

/** Today's checklist for each site you are working at. Tick tasks as you finish them; tasks marked with a camera need a photo. */
export default function PartnerChecklist({ lists, reload }: { lists: any[] | null; reload: () => void }) {
  const { colors } = useTheme();
  const [busy, setBusy] = useState("");
  if (!lists?.length) return null;

  const toggle = async (l: any, it: any) => {
    if (busy) return;
    if (!l.can_tick) return toast("Check in at this site first, then tick tasks off.", "error");
    setBusy(it.task_id);
    try {
      if (it.done) {
        await postForm(`/partner/checklist/${l.id}/items/${it.task_id}`, { done: "false" });
      } else if (it.photo_required) {
        const { photo, denied } = await takePhoto();
        if (denied) return toast("Allow camera access in Settings to take the proof photo.", "error");
        if (!photo) return;
        await postForm(`/partner/checklist/${l.id}/items/${it.task_id}`, { done: "true" }, photo);
      } else {
        await postForm(`/partner/checklist/${l.id}/items/${it.task_id}`, { done: "true" });
      }
      reload();
    } catch (e: any) { toast(e.message, "error"); } finally { setBusy(""); }
  };

  return (
    <Section title="Today's checklist">
      {lists.map((l) => {
        const groups: Record<string, any[]> = {};
        l.items.forEach((i: any) => { (groups[i.area || "Tasks"] ||= []).push(i); });
        return (
          <Card key={l.id} style={{ gap: space.sm }} testID={`checklist-${l.id}`}>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
              <View style={{ flex: 1 }}><T v="h3">{l.client_name}</T><T v="caption" color={colors.muted}>{l.site_name}</T></View>
              <T v="h3" color={l.pct === 100 ? colors.success : colors.brandPrimary}>{l.done}/{l.total}</T>
            </View>
            <View style={{ height: 6, borderRadius: 3, backgroundColor: colors.surfaceTertiary, overflow: "hidden" }}>
              <View style={{ width: `${l.pct}%`, height: 6, backgroundColor: l.pct === 100 ? colors.success : colors.brandPrimary }} />
            </View>
            {!l.can_tick ? <T v="caption" color={colors.warning}>Check in at this site to start ticking tasks.</T> : null}
            {Object.entries(groups).map(([area, items]) => (
              <View key={area} style={{ gap: 2 }}>
                <T v="label" color={colors.muted}>{area}</T>
                {items.map((it) => (
                  <Pressable key={it.task_id} onPress={() => toggle(l, it)} accessibilityRole="checkbox" accessibilityState={{ checked: it.done }} testID={`task-${it.task_id}`} style={{ flexDirection: "row", alignItems: "center", gap: space.md, minHeight: 48, opacity: busy === it.task_id ? 0.5 : 1 }}>
                    <View style={{ width: 26, height: 26, borderRadius: 8, borderWidth: 2, borderColor: it.done ? colors.success : colors.border, backgroundColor: it.done ? colors.success : "transparent", alignItems: "center", justifyContent: "center" }}>
                      {it.done ? <Icon name="check" size={16} color="#fff" /> : null}
                    </View>
                    <View style={{ flex: 1 }}>
                      <T style={it.done ? { textDecorationLine: "line-through" } : undefined} color={it.done ? colors.muted : colors.onSurface}>{it.title}</T>
                      {it.done && it.done_by_name ? <T v="caption" color={colors.muted}>{it.done_by_name}</T> : null}
                    </View>
                    {it.photo_required ? <Icon name="camera" size={18} color={it.photo_url ? colors.success : colors.muted} /> : null}
                  </Pressable>
                ))}
              </View>
            ))}
          </Card>
        );
      })}
    </Section>
  );
}
