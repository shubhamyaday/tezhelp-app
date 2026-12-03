import React, { useEffect, useRef } from "react";
import { Animated, Easing, Platform, Pressable, View } from "react-native";

import { radius, space, useTheme } from "@/src/theme";
import { Icon, T } from "@/src/ui";

export const softShadow = Platform.select({
  web: { boxShadow: "0 1px 3px rgba(20,90,66,0.10), 0 6px 16px rgba(20,90,66,0.06)" } as any,
  default: { shadowColor: "#145A42", shadowOpacity: 0.1, shadowRadius: 10, shadowOffset: { width: 0, height: 3 }, elevation: 2 },
});

/** Short time for a message: "11:42 AM", or "Yesterday" / "4 Dec" for older ones. */
export function timeLabel(iso?: string) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "";
  const now = new Date();
  const time = d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", hour12: true }).toUpperCase();
  if (d.toDateString() === now.toDateString()) return time;
  const y = new Date(now.getTime() - 86400000);
  if (d.toDateString() === y.toDateString()) return `Yesterday, ${time}`;
  return `${d.toLocaleDateString("en-IN", { day: "numeric", month: "short" })}, ${time}`;
}

const INLINE = /(\*\*[^*]+\*\*)/g;
function Inline({ text, color }: { text: string; color: string }) {
  return (
    <T color={color} style={{ lineHeight: 22 }}>
      {text.split(INLINE).map((p, i) => (p.startsWith("**") && p.endsWith("**") && p.length > 4
        ? <T key={i} weight="bold" color={color}>{p.slice(2, -2)}</T>
        : <React.Fragment key={i}>{p}</React.Fragment>))}
    </T>
  );
}

/** Light formatting for Tez's replies: paragraphs, **bold**, "- " bullets and "1." lists. Nothing else is interpreted. */
export function RichText({ text, color }: { text: string; color: string }) {
  const lines = (text || "").split("\n");
  const out: React.ReactNode[] = [];
  lines.forEach((raw, i) => {
    const line = raw.trimEnd();
    if (!line.trim()) { out.push(<View key={i} style={{ height: 4 }} />); return; }
    const b = line.match(/^\s*[-•*]\s+(.*)$/);
    const n = line.match(/^\s*(\d+)[.)]\s+(.*)$/);
    if (b || n) {
      out.push(
        <View key={i} style={{ flexDirection: "row", gap: 8, paddingLeft: 2 }}>
          {b ? <View style={{ width: 5, height: 5, borderRadius: 3, backgroundColor: color, opacity: 0.7, marginTop: 9 }} /> : <T color={color} weight="bold" style={{ width: 18, lineHeight: 22 }}>{n![1]}.</T>}
          <View style={{ flex: 1 }}><Inline text={(b ? b[1] : n![2])} color={color} /></View>
        </View>,
      );
    } else out.push(<Inline key={i} text={line} color={color} />);
  });
  return <View style={{ gap: 2 }}>{out}</View>;
}

/** Three bouncing dots inside a Tez bubble, shown while Tez is working. */
export function TypingDots() {
  const { colors } = useTheme();
  const vals = useRef([0, 1, 2].map(() => new Animated.Value(0))).current;
  useEffect(() => {
    const loops = vals.map((v, i) => Animated.loop(Animated.sequence([
      Animated.delay(i * 140),
      Animated.timing(v, { toValue: 1, duration: 320, easing: Easing.out(Easing.quad), useNativeDriver: true }),
      Animated.timing(v, { toValue: 0, duration: 320, easing: Easing.in(Easing.quad), useNativeDriver: true }),
      Animated.delay(280 - i * 140 + 140),
    ])));
    loops.forEach((l) => l.start());
    return () => loops.forEach((l) => l.stop());
  }, [vals]);
  return (
    <View testID="te-typing" accessibilityLabel="Tez is thinking" style={{ flexDirection: "row", gap: 5, paddingVertical: 10, paddingHorizontal: 4 }}>
      {vals.map((v, i) => (
        <Animated.View key={i} style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: colors.brandPrimary, opacity: v.interpolate({ inputRange: [0, 1], outputRange: [0.25, 1] }), transform: [{ translateY: v.interpolate({ inputRange: [0, 1], outputRange: [0, -4] }) }] }} />
      ))}
    </View>
  );
}

/** A tappable starting point on the empty chat screen. */
export function QuickAction({ icon, title, sub, onPress, testID }: { icon: string; title: string; sub: string; onPress: () => void; testID?: string }) {
  const { colors } = useTheme();
  return (
    <Pressable testID={testID} onPress={onPress} accessibilityRole="button" accessibilityLabel={title}
      style={({ pressed }) => [{ flexBasis: "47%", flexGrow: 1, minHeight: 104, padding: space.md, borderRadius: radius.lg, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border, gap: 6, transform: [{ scale: pressed ? 0.98 : 1 }] }, softShadow]}>
      <View style={{ width: 36, height: 36, borderRadius: 18, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center" }}>
        <Icon name={icon as any} size={18} color={colors.brandPrimary} />
      </View>
      <T weight="bold">{title}</T>
      <T v="caption" color={colors.muted} numberOfLines={2}>{sub}</T>
    </Pressable>
  );
}

/** Quick answers under a Tez question. */
export function SuggestedReplies({ options, onPick }: { options: string[]; onPick: (t: string) => void }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space.sm, paddingLeft: 36 }}>
      {options.map((o, i) => (
        <Pressable key={o} testID={`te-suggest-${i}`} onPress={() => onPick(o)} style={({ pressed }) => ({ paddingHorizontal: space.lg, paddingVertical: 10, borderRadius: radius.pill, borderWidth: 1.5, borderColor: colors.brandPrimary, backgroundColor: pressed ? colors.brandTertiary : "transparent" })}>
          <T weight="semibold" color={colors.brandPrimary}>{o}</T>
        </Pressable>
      ))}
    </View>
  );
}
