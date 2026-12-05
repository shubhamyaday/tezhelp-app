import { Text } from "react-native";
import { Tabs } from "expo-router";
import { NativeTabs } from "expo-router/unstable-native-tabs";

import { usesNativeTabs } from "@/src/navigation";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { font, radius, space, useTheme } from "@/src/theme";
import { TezBadge } from "@/src/components/TezAiBanner";
import { useFeatures } from "@/src/features";
import { Icon } from "@/src/ui";

// The membership tab is branded as Tez AI: a gold flash on brand green and a gold label, so it stands out from the other tabs.
const GOLD = "#9A6B00";

const ALL_TABS = [
  { name: "home", label: "Home", icon: "house", sf: "house.fill" },
  { name: "book", label: "Services", icon: "sparkles", sf: "sparkles" },
  { name: "membership", label: "Tez AI", icon: "badge-check", sf: "bolt.fill", brand: true },
  { name: "bookings", label: "Bookings", icon: "calendar-check", sf: "calendar" },
  { name: "profile", label: "Account", icon: "user-round", sf: "person.crop.circle.fill" },
] as { name: string; label: string; icon: string; sf: string; brand?: boolean }[];

export default function TabsLayout() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const fx = useFeatures();
  const TABS = ALL_TABS.map((t) => (t.name === "membership" && !fx.tez_ai ? { ...t, label: "Membership", brand: false } : t));
  if (usesNativeTabs) {
    return (
      <NativeTabs tintColor={colors.brandPrimary}>
        {TABS.map((t) => (
          <NativeTabs.Trigger key={t.name} name={t.name}>
            <NativeTabs.Trigger.Icon sf={t.sf as any} />
            <NativeTabs.Trigger.Label>{t.label}</NativeTabs.Trigger.Label>
          </NativeTabs.Trigger>
        ))}
      </NativeTabs>
    );
  }
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.brandPrimary,
        // Floating bar: inset from the sides and lifted above the bottom edge / home indicator.
        tabBarStyle: {
          position: "absolute", left: 0, right: 0, marginHorizontal: space.md, bottom: Math.max(insets.bottom, space.md),
          height: 64, paddingTop: 6, paddingBottom: 8, borderRadius: radius.lg, borderTopWidth: 0,
          backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border,
          shadowColor: colors.onSurface, shadowOpacity: 0.12, shadowRadius: 16, shadowOffset: { width: 0, height: 6 }, elevation: 8,
        },
        tabBarInactiveTintColor: colors.muted,
        tabBarItemStyle: { alignSelf: "center", paddingLeft: 0, paddingRight: 0 },
        tabBarLabelStyle: { fontFamily: font.semibold, fontSize: 10, letterSpacing: -0.2 },
      }}
    >
      {TABS.map((t) => (
        <Tabs.Screen
          key={t.name}
          name={t.name}
          options={(t.brand ? {
            title: t.label, tabBarButtonTestID: `tab-${t.name}`,
            // the label is drawn here rather than through the bar's tint, which belongs to the whole bar and would recolour every tab
            tabBarLabel: () => <Text style={{ fontFamily: font.extrabold, fontSize: 11, letterSpacing: 0.2, color: GOLD }}>{t.label}</Text>,
            tabBarIcon: () => <TezBadge size={30} />,
          } : { title: t.label, tabBarButtonTestID: `tab-${t.name}`, tabBarIcon: ({ color }: { color: string }) => <Icon name={t.icon as any} size={22} color={color} /> }) as any}
        />
      ))}
    </Tabs>
  );
}
