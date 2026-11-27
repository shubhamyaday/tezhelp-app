import { Platform } from "react-native";
import { Tabs } from "expo-router";
import { NativeTabs } from "expo-router/unstable-native-tabs";

import { usesNativeTabs } from "@/src/navigation";
import { font, useTheme } from "@/src/theme";
import { Icon } from "@/src/ui";

const TABS = [
  { name: "home", label: "Home", icon: "house", sf: "house.fill" },
  { name: "book", label: "Book", icon: "calendar-plus", sf: "calendar.badge.plus" },
  { name: "membership", label: "Membership", icon: "badge-check", sf: "checkmark.seal.fill" },
  { name: "tez", label: "Tez", icon: "message-circle", sf: "bubble.left.and.bubble.right.fill" },
  { name: "profile", label: "Profile", icon: "user-round", sf: "person.crop.circle.fill" },
] as const;

export default function TabsLayout() {
  const { colors } = useTheme();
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
        tabBarInactiveTintColor: colors.borderStrong,
        tabBarStyle: { backgroundColor: colors.surfaceSecondary, borderTopColor: colors.border, ...(Platform.OS === "web" ? { height: 64 } : {}) },
        tabBarItemStyle: { alignSelf: "center" },
        tabBarLabelStyle: { fontFamily: font.semibold, fontSize: 11 },
      }}
    >
      {TABS.map((t) => (
        <Tabs.Screen
          key={t.name}
          name={t.name}
          options={{ title: t.label, tabBarButtonTestID: `tab-${t.name}`, tabBarIcon: ({ color }) => <Icon name={t.icon as any} size={22} color={color} /> } as any}
        />
      ))}
    </Tabs>
  );
}
