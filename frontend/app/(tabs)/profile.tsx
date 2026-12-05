import React from "react";
import { useFeatures } from "@/src/features";
import { Pressable, ScrollView, View } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useAuth } from "@/src/auth";
import { useTabBarSpace } from "@/src/navigation";
import { radius, space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Icon, T } from "@/src/ui";

function Item({ icon, label, onPress, testID, sub }: { icon: any; label: string; onPress: () => void; testID: string; sub?: string }) {
  const { colors } = useTheme();
  return (
    <Pressable testID={testID} onPress={onPress} style={({ pressed }) => ({ flexDirection: "row", alignItems: "center", gap: space.md, paddingVertical: space.md, opacity: pressed ? 0.7 : 1 })}>
      <View style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: colors.surfaceTertiary, alignItems: "center", justifyContent: "center" }}>
        <Icon name={icon} size={18} color={colors.brandPrimary} />
      </View>
      <View style={{ flex: 1 }}>
        <T v="h3">{label}</T>
        {sub ? <T v="caption" color={colors.muted}>{sub}</T> : null}
      </View>
      <Icon name="chevron-right" size={18} color={colors.muted} />
    </Pressable>
  );
}

export default function Profile() {
  const fx = useFeatures();
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const tabSpace = useTabBarSpace();
  const router = useRouter();
  const { user, membership, signOut } = useAuth();

  return (
    <ScrollView style={{ flex: 1, backgroundColor: colors.surface }} contentContainerStyle={{ padding: space.lg, paddingTop: insets.top + space.md, gap: space.xl, paddingBottom: tabSpace + space.lg }}>
      <T v="display">Profile</T>
      {user ? (
        <Card tone="sage" style={{ flexDirection: "row", alignItems: "center", gap: space.lg, borderRadius: radius.xl }}>
          <View style={{ width: 56, height: 56, borderRadius: 28, backgroundColor: colors.brandPrimary, alignItems: "center", justifyContent: "center" }}>
            <T v="h1" color={colors.onBrand}>{user.name[0]?.toUpperCase()}</T>
          </View>
          <View style={{ flex: 1, gap: 2 }}>
            <T v="h2" testID="profile-name">{user.name}</T>
            <T v="small" color={colors.muted} testID="profile-mobile">{user.mobile}</T>
            {user.email ? <T v="small" color={colors.muted}>{user.email}</T> : null}
            {membership ? <Badge label={`${membership.plan_name} · ${membership.status}`} status={membership.status} /> : <Badge label="One-time customer" />}
          </View>
        </Card>
      ) : (
        <Card style={{ gap: space.md, borderRadius: radius.xl }}>
          <T v="h2">Your home, taken care of</T>
          <T color={colors.muted}>Log in or create an account to book services, manage your membership and access Tez.</T>
          <Button testID="profile-login-button" title="Log in" onPress={() => router.push("/auth/login")} />
          <Button testID="profile-register-button" variant="outline" title="Create account" onPress={() => router.push("/auth/register")} />
          <Button testID="profile-activate-button" variant="ghost" title="Activate account created by TezHelp" onPress={() => router.push({ pathname: "/auth/verify", params: { purpose: "activate" } })} />
        </Card>
      )}
      {user ? (
        <Card style={{ paddingVertical: space.sm }}>
          {user.role === "admin" ? <Item testID="profile-admin-link" icon="layout-dashboard" label="Admin dashboard" onPress={() => router.push("/admin")} /> : null}
          <Item testID="profile-households-link" icon="house" label="My households" sub="Addresses & access instructions" onPress={() => router.push("/households")} />
          <Item testID="profile-bookings-link" icon="calendar-check" label="My bookings" onPress={() => router.push("/(tabs)/bookings")} />
          {fx.tez_ai && membership?.status === "active" ? <Item testID="profile-tez-link" icon="message-circle" label="Chat with Tez" sub="Your AI home agent, with a person on WhatsApp" onPress={() => router.push("/tez")} /> : null}
          <Item testID="profile-membership-link" icon="badge-check" label="Membership" onPress={() => router.push("/(tabs)/membership")} />
          <Item testID="profile-payments-link" icon="receipt" label="Payment history" sub="Charges & GST invoices" onPress={() => router.push("/payments")} />
          <Item testID="profile-notifications-link" icon="bell" label="Notifications" onPress={() => router.push("/notifications")} />
          <Item testID="profile-settings-link" icon="settings" label="Account & notification settings" onPress={() => router.push("/settings")} />
          <Item testID="profile-reset-pin-link" icon="key-round" label="Change PIN" sub="Use your current PIN" onPress={() => router.push("/settings")} />
        </Card>
      ) : null}
      <Card style={{ paddingVertical: space.sm }}>
        <Item testID="profile-support-link" icon="circle-help" label="Help & support" onPress={() => router.push("/support")} />
        <Item testID="profile-terms-link" icon="file-text" label="Terms & privacy" onPress={() => router.push("/support?section=legal")} />
      </Card>
      {user ? <Button testID="profile-logout-button" variant="danger" icon="log-out" title="Log out" onPress={async () => { await signOut(); router.replace("/(tabs)/home"); }} /> : null}
      <T v="caption" color={colors.muted} style={{ textAlign: "center" }}>Tez by TezHelp · v1.0</T>
    </ScrollView>
  );
}
