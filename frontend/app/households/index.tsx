import React, { useCallback, useState } from "react";
import { ScrollView, View } from "react-native";
import { useFocusEffect } from "expo-router";
import { KeyboardAwareScrollView } from "react-native-keyboard-controller";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { useAuth } from "@/src/auth";
import { Household, HouseholdForm, hasMapPin, householdLine } from "@/src/components/Household";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Empty, ErrorView, Header, Loading, Row, Sheet, T, toast } from "@/src/ui";

export default function Households() {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { user } = useAuth();
  const [items, setItems] = useState<Household[] | null>(null);
  const [error, setError] = useState("");
  const [edit, setEdit] = useState<Partial<Household> | null>(null);
  const load = useCallback(async () => {
    setError("");
    try { setItems(await api("/households")); } catch (e: any) { setError(e.message); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const remove = async (id: string) => {
    try { await api(`/households/${id}`, { method: "DELETE" }); toast("Household removed"); load(); } catch (e: any) { toast(e.message, "error"); }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title="My households" right={<Button small title="Add" icon="plus" onPress={() => setEdit({})} testID="households-add-button" />} />
      <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.md, paddingBottom: insets.bottom + space.xl }}>
        {user ? <Card tone="sage"><Row label="Account holder" value={user.name} /><Row label="Mobile" value={user.mobile} /></Card> : null}
        {error ? <ErrorView message={error} onRetry={load} /> : !items ? <Loading /> : !items.length ? (
          <Empty pose="emptyState" title="No household yet" text="Add your home so we know where to come." />
        ) : items.map((h) => (
          <Card key={h.id} testID={`household-card-${h.id}`} style={{ gap: space.sm }}>
            <T v="h3">{h.name}</T>
            <T v="small" color={colors.muted}>{householdLine(h)}{h.pincode ? ` – ${h.pincode}` : ""}</T>
            {hasMapPin(h) ? <T v="caption" color={colors.success}>Map pin saved. Your partner can navigate straight to you.</T>
              : <T v="caption" color={colors.muted}>No map pin yet. Add one so your partner finds you without calling.</T>}
            <Row label="Bathrooms" value={String(h.bathrooms)} />
            {h.access_instructions ? <T v="small">Access: {h.access_instructions}</T> : null}
            {h.pending_change ? <Badge label="Address change awaiting approval" status="paused" /> : null}
            <View style={{ flexDirection: "row", gap: space.sm }}>
              <Button small variant="secondary" icon="pencil" title="Edit" onPress={() => setEdit(h)} testID={`household-edit-${h.id}`} />
              <Button small variant="ghost" title="Remove" onPress={() => remove(h.id)} testID={`household-remove-${h.id}`} />
            </View>
          </Card>
        ))}
        <T v="caption" color={colors.muted}>Address changes for a household with an active membership are reviewed by TezHelp before they apply.</T>
      </ScrollView>
      <Sheet visible={!!edit} onClose={() => setEdit(null)} title={edit?.id ? "Edit household" : "Add household"} testID="household-sheet">
        <KeyboardAwareScrollView bottomOffset={24} keyboardShouldPersistTaps="handled">
          {edit ? <HouseholdForm initial={edit} onSaved={() => { setEdit(null); load(); }} /> : null}
        </KeyboardAwareScrollView>
      </Sheet>
    </View>
  );
}
