import React, { useState } from "react";
import { Pressable, Switch, View } from "react-native";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Header, Icon, Input, PinInput, T, toast } from "@/src/ui";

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
  const [pins, setPins] = useState({ current: "", pin: "", confirm: "" });
  const [pinOpen, setPinOpen] = useState(false);
  const [pinBusy, setPinBusy] = useState(false);

  const changePin = async () => {
    setPinBusy(true);
    try {
      await api("/auth/change-pin", { body: { current_pin: pins.current || null, pin: pins.pin, confirm_pin: pins.confirm } });
      setPins({ current: "", pin: "", confirm: "" });
      await refresh();
      toast("PIN saved");
    } catch (e: any) { toast(e.message, "error"); } finally { setPinBusy(false); }
  };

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
        <Card style={{ gap: space.md }} testID="settings-change-pin-card">
          <Pressable onPress={() => setPinOpen(!pinOpen)} accessibilityRole="button" style={{ flexDirection: "row", alignItems: "center", gap: space.sm }} testID="settings-pin-toggle">
            <T v="h3" style={{ flex: 1 }}>{user?.has_pin === false ? "Create your 4-digit PIN" : "Change PIN"}</T>
            <Icon name={pinOpen ? "chevron-up" : "chevron-down"} size={20} color={colors.muted} />
          </Pressable>
          {pinOpen ? <>
          {user?.has_pin === false ? <T v="small" color={colors.muted}>Set a PIN so you can also log in with your mobile or email.</T> : <PinInput testID="settings-current-pin-input" label="Current PIN" value={pins.current} onChange={(v) => setPins({ ...pins, current: v })} />}
          <PinInput testID="settings-new-pin-input" label="New PIN" value={pins.pin} onChange={(v) => setPins({ ...pins, pin: v })} />
          <PinInput testID="settings-confirm-pin-input" label="Confirm new PIN" value={pins.confirm} onChange={(v) => setPins({ ...pins, confirm: v })} />
          <Button testID="settings-change-pin-button" variant="secondary" title="Update PIN" loading={pinBusy} disabled={pins.pin.length !== 4 || pins.confirm.length !== 4} onPress={changePin} />
        </> : null}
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
