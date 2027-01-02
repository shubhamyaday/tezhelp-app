import React, { useState } from "react";
import { Platform, ScrollView } from "react-native";

import { useAuth } from "@/src/auth";
import { AppLinks } from "@/src/laundry/app-links";
import { usePoll } from "@/src/laundry/kit";
import { PilotForm } from "@/src/laundry/pilot-form";
import { space } from "@/src/theme";
import { Button, Card, Loading, T } from "@/src/ui";

type Me = { pincode: string; flat: string; address: string; landmark: string };

export function BookTab({ tick }: { tick: number; onWallet?: () => void }) {
  const { user } = useAuth();
  const me = usePoll<Me>("/laundry/me", [tick], 600);
  const [done, setDone] = useState<any>(null);
  const [key, setKey] = useState(0);
  if (me.loading && !me.data) return <Loading />;
  return (
    <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: space.lg, gap: space.lg }} keyboardShouldPersistTaps="handled">
      <T v="h2">Book a laundry pickup</T>
      {Platform.OS === "web" ? <AppLinks /> : null}
      {done ? (
        <Card tone="sage" style={{ gap: space.sm }} testID="app-order-done">
          <T v="h3">Order {done.no} placed</T>
          <T>We will assign a Laundry Pro and message you on WhatsApp. You can follow it under Orders.</T>
          <Button title="Book another" variant="outline" onPress={() => { setDone(null); setKey(key + 1); }} testID="app-order-again" />
        </Card>
      ) : <PilotForm key={key} onDone={setDone} account={{ name: (user as any)?.name, mobile: (user as any)?.mobile, flat: me.data?.flat, address: me.data?.address, landmark: me.data?.landmark, pincode: me.data?.pincode }} />}
    </ScrollView>
  );
}

