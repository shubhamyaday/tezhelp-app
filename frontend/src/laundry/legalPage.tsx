import React, { useEffect, useState } from "react";
import { Linking, ScrollView, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "@/src/api";
import { LEGAL_LABEL, Legal, legalUrl } from "@/src/laundry/links";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Header, Loading, T } from "@/src/ui";

const KEY: Record<Legal, string> = { privacy: "privacy_text", terms: "terms_text", refund: "refund_text" };

/** In-app copy of a policy. It is what shows if someone lands on /privacy, /terms or /refund (without .html), so a policy link never ends in a dead page. */
export function LegalPage({ kind }: { kind: Legal }) {
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const [cfg, setCfg] = useState<any>(null);
  useEffect(() => { api("/app-config", { auth: false }).then(setCfg).catch(() => setCfg({})); }, []);
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }}>
      <Header title={LEGAL_LABEL[kind]} />
      {!cfg ? <Loading /> : (
        <ScrollView contentContainerStyle={{ padding: space.lg, gap: space.lg, paddingBottom: insets.bottom + space.xl, maxWidth: 640, width: "100%", alignSelf: "center" }}>
          <Card style={{ gap: space.sm }} testID="legal-summary"><T>{cfg[KEY[kind]] || "Please read the full policy online."}</T></Card>
          <Button title="Read the full policy" icon="external-link" onPress={() => Linking.openURL(legalUrl(kind))} />
          <View style={{ flexDirection: "row", gap: space.lg, flexWrap: "wrap" }}>
            {(["privacy", "terms", "refund"] as Legal[]).filter((k) => k !== kind).map((k) => <T key={k} weight="bold" color={colors.brandPrimary} onPress={() => Linking.openURL(legalUrl(k))}>{LEGAL_LABEL[k]}</T>)}
          </View>
        </ScrollView>
      )}
    </View>
  );
}
