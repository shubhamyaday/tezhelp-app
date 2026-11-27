import React, { useState } from "react";
import { Switch, View } from "react-native";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Header, Input, T, toast } from "@/src/ui";

const PREFS = [
  { key: "bookings", label: "Booking updates", sub: "Confirmations, changes and cancellations" },
  { key: "reminders", label: "Visit reminders from Tez", sub: "Upcoming visits and unused entitlements" },
  { key: "membership", label: "Membership & renewal", sub: "Activation, renewal and expiry" },
  { key: "push", label: "Phone push notifications", sub: "Also send alerts to this phone" },
];

export default function Settings() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { user, refresh } = useAuth();
  const [name, setName] = useState(user?.name || "");
  const [email, setEmail] = useState(user?.email || "");
  const [prefs, setPrefs] = useState<Record<string, boolean>>({ bookings: true, reminders: true, membership: true, push: true, ...(user?.notif_prefs || {}) });
  const [saving, setSaving] = useState(false);

  const save = async (next = prefs) => {
    setSaving(true);
    try {
      await api("/me", { method: "PATCH", body: { name, email: email || null, notif_prefs: next } });
      await refresh();
      toast("Saved");
    } catch (e: any) { toast(e.message, "error"); } finally { setSaving(false); }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="Account settings" />
      <KeyboardAwareScrollView bottomOffset={24} contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl }}>
        <Card style={{ gap: space.md }}>
          <T v="h3">Your details</T>
          <Input testID="settings-name-input" label="Full name" value={name} onChangeText={setName} />
          <Input testID="settings-email-input" label="Email" value={email} onChangeText={setEmail} keyboardType="email-address" autoCapitalize="none" />
          <T v="caption" color={colors.muted}>Mobile {user?.mobile} is your login. Contact support to change it.</T>
          <Button testID="settings-save-button" title="Save details" loading={saving} onPress={() => save()} />
        </Card>
        <Card style={{ gap: space.md }}>
          <T v="h3">Notifications</T>
          {PREFS.map((p) => (
            <View key={p.key} style={{ flexDirection: "row", alignItems: "center", gap: space.md }}>
              <View style={{ flex: 1 }}>
                <T v="small" weight="bold">{p.label}</T>
                <T v="caption" color={colors.muted}>{p.sub}</T>
              </View>
              <Switch testID={`settings-pref-${p.key}`} value={prefs[p.key] !== false} trackColor={{ true: colors.brandPrimary, false: colors.border }}
                onValueChange={(v) => { const n = { ...prefs, [p.key]: v }; setPrefs(n); save(n); }} />
            </View>
          ))}
          <T v="caption" color={colors.muted}>Payment and account security messages are always sent.</T>
        </Card>
      </KeyboardAwareScrollView>
    </View>
  );
}
