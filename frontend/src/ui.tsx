import React, { useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Platform,
  Modal,
  Pressable,
  ScrollView,
  Text,
  TextInput,
  TextInputProps,
  TextProps,
  View,
  ViewStyle,
  StyleProp,
} from "react-native";
import Animated, { FadeInDown, FadeOutUp } from "react-native-reanimated";
import { Lucide } from "@react-native-vector-icons/lucide";
import { useRouter } from "expo-router";
import { Image, ImageStyle } from "expo-image";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { mascot, MascotPose } from "@/src/mascot";
import { elevation, font, gradient, makeStyles, palette, radius, space, useTheme } from "@/src/theme";

export const Icon = Lucide;

type Variant = "display" | "h1" | "h2" | "h3" | "body" | "small" | "caption" | "label";
const VARIANTS: Record<Variant, { size: number; family: string; line: number }> = {
  display: { size: 30, family: font.extrabold, line: 36 },
  h1: { size: 24, family: font.bold, line: 30 },
  h2: { size: 20, family: font.bold, line: 26 },
  h3: { size: 16, family: font.bold, line: 22 },
  body: { size: 15, family: font.regular, line: 22 },
  small: { size: 14, family: font.medium, line: 18 },
  caption: { size: 12, family: font.medium, line: 16 },
  label: { size: 12, family: font.bold, line: 16 },
};

export function T({ v = "body", color, style, weight, ...rest }: TextProps & { v?: Variant; color?: string; weight?: keyof typeof font }) {
  const { colors } = useTheme();
  const cfg = VARIANTS[v];
  return (
    <Text
      {...rest}
      style={[{ fontSize: cfg.size, lineHeight: cfg.line, fontFamily: weight ? font[weight] : cfg.family, color: color ?? colors.onSurface }, style]}
    />
  );
}

export function Button({
  title, onPress, variant = "primary", loading, disabled, icon, testID, style, small,
}: {
  title: string; onPress?: () => void; variant?: "primary" | "secondary" | "outline" | "ghost" | "danger" | "light";
  loading?: boolean; disabled?: boolean; icon?: any; testID?: string; style?: StyleProp<ViewStyle>; small?: boolean;
}) {
  const { colors } = useTheme();
  const bg = { primary: colors.brandPrimary, secondary: colors.brandTertiary, outline: "transparent", ghost: "transparent", danger: colors.errorSoft, light: colors.surfaceSecondary }[variant];
  const fg = { primary: colors.onBrandPrimary, secondary: colors.onBrandTertiary, outline: colors.brandPrimary, ghost: colors.brandPrimary, danger: colors.error, light: colors.brandPrimary }[variant];
  const off = disabled || loading;
  return (
    <Pressable
      testID={testID}
      disabled={off}
      accessibilityRole="button"
      accessibilityState={{ disabled: off }}
      onPress={off ? undefined : onPress}
      style={({ pressed }) => [
        {
          minHeight: small ? 40 : 52, paddingHorizontal: small ? space.lg : space.xl, borderRadius: radius.pill, backgroundColor: bg,
          alignItems: "center", justifyContent: "center", flexDirection: "row", gap: space.sm,
          borderWidth: variant === "outline" ? 1.5 : 0, borderColor: colors.brandPrimary,
          opacity: off ? 0.5 : pressed ? 0.85 : 1, transform: [{ scale: pressed && !off ? 0.98 : 1 }],
          ...(variant === "primary" && !off ? elevation.sm : null),
        },
        style,
      ]}
    >
      {loading ? <ActivityIndicator color={fg} /> : icon ? <Icon name={icon} size={18} color={fg} /> : null}
      <T v={small ? "small" : "h3"} weight="bold" color={fg}>{title}</T>
    </Pressable>
  );
}

const useCard = makeStyles((c) => ({
  card: { backgroundColor: c.surfaceSecondary, borderRadius: radius.lg, borderWidth: 1, borderColor: c.border, padding: space.lg, ...elevation.sm },
  sage: { backgroundColor: c.surfaceTertiary, borderColor: c.surfaceTertiary },
  brand: { backgroundColor: c.brandPrimary, borderColor: c.brandPrimary, ...gradient(135, palette.raspberry[500], palette.raspberry[700]) },
}));

export function Card({ children, tone = "white", style, onPress, testID }: { children: React.ReactNode; tone?: "white" | "sage" | "brand"; style?: StyleProp<ViewStyle>; onPress?: () => void; testID?: string }) {
  const s = useCard();
  const st = [s.card, tone === "sage" && s.sage, tone === "brand" && s.brand, style];
  if (!onPress) return <View testID={testID} style={st}>{children}</View>;
  return (
    <Pressable testID={testID} onPress={onPress} style={({ pressed }) => [...st, { opacity: pressed ? 0.9 : 1, transform: [{ scale: pressed ? 0.99 : 1 }] }]}>
      {children}
    </Pressable>
  );
}

export function Input({ label, error, testID, style, ...props }: TextInputProps & { label?: string; error?: string }) {
  const { colors } = useTheme();
  const [focus, setFocus] = useState(false);
  return (
    <View style={{ gap: 6 }}>
      {label ? <T v="label" color={colors.onSurfaceTertiary}>{label}</T> : null}
      <TextInput
        testID={testID}
        placeholderTextColor={colors.muted}
        onFocus={() => setFocus(true)}
        onBlur={() => setFocus(false)}
        {...props}
        style={[{
          minHeight: props.multiline ? 88 : 52, borderRadius: radius.md, borderWidth: 1.5, borderColor: error ? colors.error : focus ? colors.brandPrimary : colors.border,
          backgroundColor: colors.surfaceSecondary, paddingHorizontal: space.lg, paddingVertical: space.md, fontFamily: font.medium, fontSize: 15, color: colors.onSurface,
          textAlignVertical: props.multiline ? "top" : "center",
        }, style]}
      />
      {error ? <T v="caption" color={colors.error}>{error}</T> : null}
    </View>
  );
}

export function PhoneInput({ value, onChangeText, testID, label = "Mobile number" }: { value: string; onChangeText: (v: string) => void; testID?: string; label?: string }) {
  const { colors } = useTheme();
  return (
    <View style={{ gap: 6 }}>
      <T v="label" color={colors.onSurfaceTertiary}>{label}</T>
      <View style={{ flexDirection: "row", alignItems: "center", minHeight: 52, borderRadius: radius.md, borderWidth: 1.5, borderColor: colors.border, backgroundColor: colors.surfaceSecondary, paddingHorizontal: space.lg }}>
        {!value.startsWith("+") ? <T v="h3" color={colors.muted} style={{ marginRight: space.sm }}>+91</T> : null}
        <TextInput
          testID={testID}
          value={value}
          onChangeText={(t) => onChangeText(t.replace(/[^\d+]/g, ""))}
          keyboardType="phone-pad"
          autoComplete="tel"
          textContentType="telephoneNumber"
          maxLength={16}
          placeholder="98765 43210"
          placeholderTextColor={colors.muted}
          style={{ flex: 1, fontFamily: font.semibold, fontSize: 16, color: colors.onSurface, paddingVertical: space.md }}
        />
      </View>
    </View>
  );
}

export function PinInput({ value, onChange, testID, label, autoFocus }: { value: string; onChange: (v: string) => void; testID?: string; label?: string; autoFocus?: boolean }) {
  const { colors } = useTheme();
  const ref = useRef<any>(null);
  return (
    <View style={{ gap: 6 }}>
      {label ? <T v="label" color={colors.onSurfaceTertiary}>{label}</T> : null}
      <Pressable onPress={() => ref.current?.focus()} style={{ flexDirection: "row", gap: space.md }}>
        {[0, 1, 2, 3].map((i) => (
          <View key={i} style={{ width: 56, height: 56, borderRadius: radius.md, borderWidth: 1.5, borderColor: value.length === i ? colors.brandPrimary : colors.border, backgroundColor: colors.surfaceSecondary, alignItems: "center", justifyContent: "center" }}>
            {value[i] ? <View style={{ width: 12, height: 12, borderRadius: 6, backgroundColor: colors.onSurface }} /> : null}
          </View>
        ))}
        <TextInput
          ref={ref}
          testID={testID}
          value={value}
          autoFocus={autoFocus}
          onChangeText={(t) => onChange(t.replace(/\D/g, "").slice(0, 4))}
          keyboardType="number-pad"
          secureTextEntry
          maxLength={4}
          style={{ position: "absolute", width: "100%", height: "100%", opacity: 0.02, color: "transparent", borderWidth: 0, ...(Platform.OS === "web" ? ({ outlineStyle: "none" } as any) : {}) }}
        />
      </Pressable>
    </View>
  );
}

export function Chip({ label, selected, onPress, testID }: { label: string; selected?: boolean; onPress?: () => void; testID?: string }) {
  const { colors } = useTheme();
  return (
    <Pressable
      testID={testID}
      onPress={onPress}
      style={{ height: 36, flexShrink: 0, paddingHorizontal: space.lg, borderRadius: radius.pill, alignItems: "center", justifyContent: "center", borderWidth: 1, backgroundColor: selected ? colors.brandPrimary : colors.surfaceSecondary, borderColor: selected ? colors.brandPrimary : colors.border }}
    >
      <T v="small" weight="semibold" color={selected ? colors.onBrandPrimary : colors.onSurface}>{label.charAt(0).toUpperCase() + label.slice(1)}</T>
    </Pressable>
  );
}

const STATUS: Record<string, [string, string]> = {
  confirmed: ["Confirmed", "success"], completed: ["Completed", "info"], cancelled: ["Cancelled", "error"],
  pending_payment: ["Awaiting payment", "warning"], in_progress: ["In progress", "info"], active: ["Active", "success"],
  paused: ["Paused", "warning"], expired: ["Expired", "error"], pending_activation: ["Not activated", "warning"], inactive: ["Inactive", "error"],
};

export function Badge({ status, label, testID }: { status?: string; label?: string; testID?: string }) {
  const { colors } = useTheme();
  const [text, tone] = STATUS[status || ""] || [label || status || "", "info"];
  const c = (colors as any)[tone];
  return (
    <View testID={testID} style={{ alignSelf: "flex-start", maxWidth: "100%", flexShrink: 1, paddingHorizontal: 10, paddingVertical: 4, borderRadius: radius.pill, backgroundColor: colors.surfaceTertiary }}>
      <T v="caption" weight="bold" color={c} numberOfLines={2}>{((label || text) as string).replace(/^./, (ch) => ch.toUpperCase())}</T>
    </View>
  );
}

export function Header({ title, back = true, right, subtitle, onBack }: { title: string; back?: boolean; right?: React.ReactNode; subtitle?: string; onBack?: () => void }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  return (
    <View style={{ paddingTop: insets.top + space.sm, paddingBottom: space.md, paddingHorizontal: space.lg, backgroundColor: colors.surface, borderBottomWidth: 1, borderBottomColor: colors.divider, flexDirection: "row", alignItems: "center", gap: space.md }}>
      {back ? (
        <Pressable testID="header-back-button" onPress={() => (onBack ? onBack() : router.canGoBack() ? router.back() : router.replace("/"))} hitSlop={8} style={{ width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center", backgroundColor: colors.surfaceTertiary }}>
          <Icon name="chevron-left" size={22} color={colors.onSurface} />
        </Pressable>
      ) : null}
      <View style={{ flex: 1 }}>
        <T v="h2" numberOfLines={1}>{title}</T>
        {subtitle ? <T v="caption" color={colors.muted}>{subtitle}</T> : null}
      </View>
      {right}
    </View>
  );
}

export function Footer({ children, bottom }: { children: React.ReactNode; bottom?: number }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <View style={{ paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: bottom ?? insets.bottom + space.md, backgroundColor: colors.surfaceSecondary, borderTopWidth: 1, borderTopColor: colors.border, gap: space.sm }}>
      {children}
    </View>
  );
}

export function Loading({ label }: { label?: string }) {
  const { colors } = useTheme();
  return (
    <View testID="loading-indicator" style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: space.xxl, gap: space.md }}>
      <ActivityIndicator color={colors.brandPrimary} size="large" />
      {label ? <T v="small" color={colors.muted}>{label}</T> : null}
    </View>
  );
}

export function Mascot({ pose, size = 160, style, testID }: { pose: MascotPose; size?: number; style?: StyleProp<ImageStyle>; testID?: string }) {
  return <Image testID={testID ?? `mascot-${pose}`} source={mascot[pose]} style={[{ width: size, height: size }, style]} contentFit="contain" transition={200} />;
}

export function Empty({ icon = "inbox", title, text, action, pose }: { icon?: any; title: string; text?: string; action?: React.ReactNode; pose?: MascotPose }) {
  const { colors } = useTheme();
  return (
    <View testID="empty-state" style={{ alignItems: "center", padding: space.xl, gap: space.sm }}>
      {pose ? <Mascot pose={pose} size={150} /> : (
        <View style={{ width: 56, height: 56, borderRadius: 28, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
          <Icon name={icon} size={24} color={colors.brandPrimary} />
        </View>
      )}
      <T v="h3" style={{ textAlign: "center" }}>{title}</T>
      {text ? <T v="small" color={colors.muted} style={{ textAlign: "center" }}>{text}</T> : null}
      {action}
    </View>
  );
}

export function ErrorView({ message, onRetry }: { message: string; onRetry?: () => void }) {
  const { colors } = useTheme();
  return (
    <View testID="error-state" style={{ alignItems: "center", padding: space.xl, gap: space.md }}>
      <Icon name="triangle-alert" size={28} color={colors.error} />
      <T v="small" color={colors.onSurface} style={{ textAlign: "center" }}>{message}</T>
      {onRetry ? <Button small variant="outline" title="Retry" onPress={onRetry} testID="retry-button" /> : null}
    </View>
  );
}

export function Row({ label, value, bold, testID, color }: { label: string; value: string; bold?: boolean; testID?: string; color?: string }) {
  const { colors } = useTheme();
  return (
    <View style={{ flexDirection: "row", justifyContent: "space-between", gap: space.md, paddingVertical: 4 }}>
      <T v={bold ? "h3" : "small"} color={bold ? colors.onSurface : colors.muted} style={{ flex: 1 }}>{label}</T>
      <T testID={testID} v={bold ? "h3" : "small"} weight={bold ? "bold" : "semibold"} color={color}>{value}</T>
    </View>
  );
}

// ---------------------------------------------------------------- toast
type ToastMsg = { id: number; text: string; tone: "success" | "error" | "info" };
let pushToast: ((m: ToastMsg) => void) | null = null;
export function toast(text: string, tone: ToastMsg["tone"] = "success") {
  pushToast?.({ id: Date.now(), text, tone });
}
export function ToastHost() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const [msg, setMsg] = useState<ToastMsg | null>(null);
  useEffect(() => {
    pushToast = setMsg;
    return () => { pushToast = null; };
  }, []);
  useEffect(() => {
    if (!msg) return;
    const t = setTimeout(() => setMsg(null), 3200);
    return () => clearTimeout(t);
  }, [msg]);
  if (!msg) return null;
  const bg = msg.tone === "error" ? colors.error : msg.tone === "info" ? colors.surfaceInverse : colors.brandPrimary;
  return (
    <Animated.View entering={FadeInDown} exiting={FadeOutUp} pointerEvents="none" style={{ position: "absolute", left: space.lg, right: space.lg, bottom: insets.bottom + 96, zIndex: 100 }}>
      <View testID="toast-message" style={{ backgroundColor: bg, borderRadius: radius.md, padding: space.lg, flexDirection: "row", gap: space.sm, alignItems: "center" }}>
        <Icon name={msg.tone === "error" ? "circle-x" : "circle-check"} size={18} color={colors.onBrand} />
        <T v="small" weight="semibold" color={colors.onBrand} style={{ flex: 1 }}>{msg.text}</T>
      </View>
    </Animated.View>
  );
}

// ---------------------------------------------------------------- bottom sheet
export function Sheet({ visible, onClose, title, children, testID }: { visible: boolean; onClose: () => void; title: string; children: React.ReactNode; testID?: string }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      <View style={{ flex: 1, justifyContent: "flex-end" }}>
        <Pressable style={{ position: "absolute", top: 0, left: 0, right: 0, bottom: 0, backgroundColor: colors.overlay }} onPress={onClose} testID="sheet-backdrop" />
        <View testID={testID} style={{ backgroundColor: colors.surface, borderTopLeftRadius: radius.xl, borderTopRightRadius: radius.xl, padding: space.xl, paddingBottom: insets.bottom + space.xl, gap: space.lg, maxHeight: "88%" }}>
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
            <T v="h2" style={{ flex: 1 }}>{title}</T>
            <Pressable onPress={onClose} testID="sheet-close-button" hitSlop={8} style={{ width: 36, height: 36, borderRadius: 18, alignItems: "center", justifyContent: "center", backgroundColor: colors.surfaceTertiary }}>
              <Icon name="x" size={18} color={colors.onSurface} />
            </Pressable>
          </View>
          <ScrollView style={{ flexShrink: 1 }} contentContainerStyle={{ gap: space.lg, paddingBottom: space.sm }} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator nestedScrollEnabled>
            {children}
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}

export function Section({ title, action, children }: { title: string; action?: React.ReactNode; children: React.ReactNode }) {
  return (
    <View style={{ gap: space.md }}>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <T v="h2">{title}</T>
        {action}
      </View>
      {children}
    </View>
  );
}

export function FadeIn({ children, delay = 0 }: { children: React.ReactNode; delay?: number }) {
  return <Animated.View entering={FadeInDown.delay(delay).duration(350)}>{children}</Animated.View>;
}
