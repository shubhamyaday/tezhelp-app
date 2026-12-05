import React, { useCallback, useState } from "react";
import { View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";

import { api, money, unitName } from "@/src/api";
import { useAuth } from "@/src/auth";
import { space, useTheme } from "@/src/theme";
import { Button, Card, Icon, T } from "@/src/ui";

/** "Your home has 3 bathrooms" prompt: prices keeping every bathroom/kitchen looked after, fortnightly by default.
 *  Shown on the Membership tab, and after a first completed job. Renders nothing if we do not know the home yet. */
export default function CoverHomeCard({ testID = "cover-home-card" }: { testID?: string }) {
  const { colors } = useTheme();
  const router = useRouter();
  const { user, isMember } = useAuth();
  const [data, setData] = useState<any>(null);
  const [freq, setFreq] = useState<string | null>(null);

  useFocusEffect(useCallback(() => {
    if (!user) { setData(null); return; }
    api("/home-plan/suggestion").then(setData).catch(() => setData(null));
  }, [user?.id])); // eslint-disable-line react-hooks/exhaustive-deps

  // the biggest gap first (a home with 3 bathrooms before a home with 1 kitchen); a single unit needs no top-up pitch
  const s = (data?.suggestions || []).filter((x: any) => x.gap > 0 && (x.home_units > 1 || isMember)).sort((a: any, b: any) => b.gap - a.gap)[0];
  if (!s) return null;
  const key = freq || data.default_frequency;
  const opt = s.options.find((o: any) => o.frequency === key) || s.options[0];
  const plural = (n: number) => (n === 1 ? unitName(s.unit_label) : `${unitName(s.unit_label)}s`);
  const pack = !isMember ? s.pack : null;
  const go = () => router.push((pack
    ? { pathname: "/membership/choose", params: { plan: pack.id, units: String(s.home_units), freq: opt.frequency } }
    : isMember
      ? "/customize-plan"
      : { pathname: "/membership/custom", params: { svc: s.service_id, units: String(s.gap), freq: opt.frequency } }) as any);

  return (
    <Card testID={testID} style={{ gap: space.sm }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
        <Icon name="sparkles" size={20} color={colors.brandPrimary} />
        <T v="h3" style={{ flex: 1 }}>{`Your home has ${s.home_units} ${plural(s.home_units)}`}</T>
      </View>
      <T color={colors.muted}>
        {pack
          ? `${pack.name} covers ${s.covered_units}. Add the other ${s.gap} at member rates, and pick how often you want them cleaned.`
          : isMember && s.covered_units > 0
            ? `Your plan covers ${s.covered_units} of your ${s.home_units} ${plural(s.home_units)}. Add the rest at member rates.`
            : `Pick how often you want your ${plural(s.gap)} cleaned, at member rates.`}
      </T>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        {s.options.map((o: any) => (
          <Button key={o.frequency} small variant={o.frequency === opt.frequency ? "primary" : "outline"} title={o.label} onPress={() => setFreq(o.frequency)} testID={`${testID}-${o.frequency}`} />
        ))}
      </View>
      {pack ? (
        <>
          <T v="h2">{money(opt.with_pack_total)}<T v="small" color={colors.muted}> /month · incl. GST</T></T>
          <T v="caption" color={colors.muted}>{`${pack.name} + ${s.gap} extra ${plural(s.gap)} (${money(opt.monthly_total)} incl. GST). Pay it all together, then customise any time.`}</T>
        </>
      ) : (
        <>
          <T v="h2">{money(opt.monthly_total)}<T v="small" color={colors.muted}> /month · incl. GST</T></T>
          <T v="caption" color={colors.muted}>{`${money(opt.per_unit_visit_incl_gst ?? opt.per_unit_visit_ex_gst)} incl. GST per ${unitName(s.unit_label)} per visit. Cancel anytime before the next billing date.`}</T>
        </>
      )}
      <Button title={pack ? `Choose ${pack.name}` : isMember ? "Customise my plan" : "See my plan"} onPress={go} testID={`${testID}-go`} />
    </Card>
  );
}
