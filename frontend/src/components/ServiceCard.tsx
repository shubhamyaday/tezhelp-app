import React from "react";
import { Pressable, View } from "react-native";
import { Image } from "expo-image";
import { useRouter } from "expo-router";

import { fileUrl, money, withGst } from "@/src/api";
import { radius, space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Icon, T } from "@/src/ui";

const CATEGORY_ICON: Record<string, string> = { Bathroom: "bath", Kitchen: "cooking-pot", Laundry: "shirt", Home: "house", Cooking: "chef-hat" };

export const serviceIcon = (s: any) => CATEGORY_ICON[s.category] || "sparkles";
export const hasMemberPrice = (s: any) => !!s.member_price && s.member_price < s.price;

// Clear two-line pricing: regular price, then the highlighted member price.
export function ServicePrice({ s, isMember }: { s: any; isMember: boolean }) {
  const { colors } = useTheme();
  const unit = s.unit_label ? ` ${/^per /.test(s.unit_label) ? s.unit_label : `per ${s.unit_label}`}` : "";
  if (!hasMemberPrice(s)) {
    return (
      <View style={{ gap: 2 }}>
        <T v="h2" color={colors.onSurface} testID={`service-price-${s.id}`}>{money(withGst(s))}<T v="small" color={colors.muted}>{unit} · incl. GST</T></T>
      </View>
    );
  }
  return (
    <View style={{ gap: space.sm }}>
      <View style={{ flexDirection: "row", alignItems: "baseline", gap: space.sm }}>
        <T v="small" color={colors.muted} style={{ flex: 1, paddingLeft: space.md + 24 }}>Non-member</T>
        <T v="h3" color={isMember ? colors.muted : colors.onSurface} style={{ paddingRight: space.md }} testID={`service-price-${s.id}`}>{money(withGst(s))}</T>
      </View>
      <View testID={`service-member-price-${s.id}`} style={{ flexDirection: "row", alignItems: "center", gap: space.sm, backgroundColor: colors.surfaceTertiary, borderRadius: radius.md, paddingHorizontal: space.md, paddingVertical: space.sm }}>
        <Icon name="badge-check" size={16} color={colors.brandPrimary} />
        <T v="small" weight="bold" color={colors.brandPrimary} style={{ flex: 1 }}>Member price</T>
        <T v="h2" color={colors.brandPrimary}>{money(withGst(s, "member_price"))}</T>
      </View>
      <T v="caption" color={colors.muted}>{unit ? `${unit.trim()} · ` : ""}incl. GST</T>
    </View>
  );
}

export function ServiceCard({ s, isMember }: { s: any; isMember: boolean }) {
  const { colors } = useTheme();
  const router = useRouter();
  const soon = !!s.coming_soon;
  const book = () => router.push(`/booking/${s.id}`);
  if (!s.image_url) {   // no photo: a compact row instead of a big empty block
    const memberPrice = hasMemberPrice(s);
    const unit = s.unit_label ? ` / ${String(s.unit_label).replace(/^per /, "")}` : "";
    return (
      <Card testID={`service-card-${s.id}`} onPress={soon ? undefined : book} style={{ flexDirection: "row", alignItems: "center", gap: space.md, opacity: soon ? 0.75 : 1 }}>
        <View style={{ width: 56, height: 56, borderRadius: radius.md, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
          <Icon name={serviceIcon(s) as any} size={26} color={colors.brandPrimary} />
        </View>
        <View style={{ flex: 1, gap: 2 }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <T v="h3" style={{ flexShrink: 1 }} numberOfLines={1}>{s.name}</T>
            {soon ? <Badge label="Soon" status="soon" testID={`service-soon-${s.id}`} /> : null}
          </View>
          {s.description ? <T v="small" color={colors.muted} numberOfLines={1}>{s.description}</T> : null}
          {soon ? null : memberPrice ? (
            <View style={{ flexDirection: "row", alignItems: "baseline", gap: space.sm }} testID={`service-member-price-${s.id}`}>
              <T weight="bold" color={colors.brandPrimary}>{money(withGst(s, "member_price"))}</T>
              <T v="caption" color={colors.muted} style={{ textDecorationLine: "line-through" }} testID={`service-price-${s.id}`}>{money(withGst(s))}</T>
              <T v="caption" color={colors.brandPrimary} weight="semibold">member</T>
            </View>
          ) : <T weight="bold" testID={`service-price-${s.id}`}>{money(withGst(s))}<T v="caption" color={colors.muted}>{unit} · incl. GST</T></T>}
        </View>
        {soon ? null : <Button small title="Book" onPress={book} testID={`service-book-${s.id}`} />}
      </Card>
    );
  }
  return (
    <Card testID={`service-card-${s.id}`} onPress={soon ? undefined : book} style={{ padding: 0, overflow: "hidden", borderRadius: radius.lg, opacity: soon ? 0.75 : 1 }}>
      {s.image_url ? (
        <Image source={{ uri: fileUrl(s.image_url) }} style={{ width: "100%", aspectRatio: 16 / 9 }} contentFit="cover" transition={200} />
      ) : (
        <View style={{ ...(soon ? { height: 88 } : { aspectRatio: 16 / 9 }), backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
          <Icon name={serviceIcon(s) as any} size={36} color={colors.brandPrimary} />
        </View>
      )}
      <View style={{ padding: space.lg, gap: space.md }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
          <T v="h2" style={{ flex: 1 }}>{s.name}</T>
          {soon ? <Badge label="Coming soon" status="soon" testID={`service-soon-${s.id}`} /> : null}
        </View>
        <T v="small" color={colors.muted} numberOfLines={1}>{s.description}</T>
        {s.rating_count > 0 ? (
          <View style={{ flexDirection: "row", alignItems: "center", gap: 4 }} testID={`service-rating-${s.id}`}>
            <Icon name="star" size={14} color={colors.warning} />
            <T v="small" weight="bold">{s.rating_avg}</T>
            <T v="small" color={colors.muted}>({s.rating_count} review{s.rating_count > 1 ? "s" : ""})</T>
          </View>
        ) : null}
        {soon ? null : (
          <>
            <ServicePrice s={s} isMember={isMember} />
            {!isMember && hasMemberPrice(s) ? (
              <Pressable testID={`service-save-link-${s.id}`} onPress={() => router.push("/(tabs)/membership")} hitSlop={8}>
                <T v="small" weight="semibold" color={colors.brandPrimary}>Save with TezHelp Membership →</T>
              </Pressable>
            ) : null}
            <Button testID={`service-book-${s.id}`} title="Book Now" onPress={book} />
          </>
        )}
      </View>
    </Card>
  );
}
