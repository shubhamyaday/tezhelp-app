import { useFeatures } from "@/src/features";
import React from "react";
import { View } from "react-native";

import { money, unitName } from "@/src/api";
import { space, useTheme } from "@/src/theme";
import { Badge, Button, Card, Icon, T } from "@/src/ui";

const tierLabel = (p: any) => (p.home?.tier ? p.home.tier[0].toUpperCase() + p.home.tier.slice(1) : "");

/** One plan, in full: price, included visits, everything the member gets. Used on the Membership tab and on the choose / compare screen. */
export default function PlanCard({ plan: p, isMember, featured, onChoose, testID }: { plan: any; isMember: boolean; featured?: boolean; onChoose: () => void; testID?: string }) {
  const fx = useFeatures();
  const { colors } = useTheme();
  const ents = p.quote?.entitlements || [];
  const months = Math.max(1, Math.round((p.duration_days || 30) / 30));
  const visits = ents.reduce((a: number, e: any) => a + (e.visits_total || 0), 0);
  const perMonth = Math.round((visits / months) * 10) / 10;
  const key = p.home?.tier || p.id;
  const perks: string[] = [];
  if (p.home?.inspection?.included) perks.push("One-time home inspection by a TezHelp Home Specialist");
  if (fx.home_profile && p.home?.tier) perks.push(p.home.setup_method === "assisted" ? "A TezHelp specialist helps set up your home profile" : "Guided self-setup of your home profile");
  perks.push("Member prices on every booking, with no platform fee");
  if (Number(p.rollover_cap) > 0) perks.push(`Unused visits carry over (up to ${p.rollover_cap} per service)`);
  perks.push("Pause anytime for up to 30 days, and your validity is extended");
  if (fx.tez_ai) perks.push(Number(p.tez_daily_limit) > 0 ? `Tez, your home assistant (${p.tez_daily_limit} messages a day)` : "Tez, your home assistant, whenever you need it");
  (p.benefits || []).forEach((b: string) => perks.push(b));
  const uniq = Array.from(new Set(perks));

  return (
    <Card style={{ gap: space.md, borderWidth: featured ? 2 : 1, borderColor: featured ? colors.brandPrimary : colors.border }} testID={testID || `plan-${key}`}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: space.sm }}>
        <T v="h2" style={{ flex: 1 }}>{p.name}</T>
        {featured ? <Badge label="Best value" /> : tierLabel(p) ? <Badge label={tierLabel(p)} /> : null}
      </View>
      {p.headline ? <T v="small" color={colors.muted}>{p.headline}</T> : null}
      <View>
        {p.build_your_own ? <T v="h2" color={colors.brandPrimary}>Priced by your choices</T> : <T v="display" color={colors.brandPrimary}>{money(p.quote.due_today)}<T v="h3" color={colors.muted}> / {p.billing_label || "month"}</T></T>}
        <T v="caption" color={colors.muted}>{p.quote.billing === "monthly" ? "Billed monthly, cancel as per terms" : `Billed every ${p.quote.commitment_months || 1} month(s)`} · incl. GST</T>
      </View>
      {ents.length ? (
        <View style={{ gap: 6 }}>
          <T v="label" color={colors.onSurfaceTertiary}>INCLUDED EVERY MONTH</T>
          {ents.map((e: any) => (
            <View key={e.service_id} style={{ flexDirection: "row", justifyContent: "space-between", paddingVertical: 4, borderBottomWidth: 1, borderBottomColor: colors.border }}>
              <T v="small" style={{ flex: 1 }}>{e.name}{e.units_per_visit > 1 ? ` · ${e.units_per_visit} ${unitName(e.unit_label)}s` : ""}</T>
              <T v="small" weight="semibold">{e.visits_total} visit{e.visits_total === 1 ? "" : "s"}</T>
            </View>
          ))}
          {perMonth > 0 ? <T v="caption" color={colors.muted}>{perMonth} included visit{perMonth === 1 ? "" : "s"} a month. Extra rooms and extra visits at member rates.</T> : null}
        </View>
      ) : (
        <T v="small" color={colors.muted}>{p.build_your_own ? "Choose your own services and visits to fit your home. The plan price is just the total of your choices." : "No visits included. You get member rates on every booking instead."}</T>
      )}
      <View style={{ gap: 6 }}>
        <T v="label" color={colors.onSurfaceTertiary}>WHAT YOU GET</T>
        {uniq.map((b) => (
          <View key={b} style={{ flexDirection: "row", gap: space.sm }}>
            <Icon name="check" size={16} color={colors.brandPrimary} style={{ marginTop: 2 }} />
            <T v="small" style={{ flex: 1 }}>{b}</T>
          </View>
        ))}
      </View>
      {p.description && !/^draft:/i.test(p.description) ? <T v="small" color={colors.muted}>{p.description}</T> : null}
      <Button title={isMember ? "Already a member" : p.build_your_own ? "Build my plan" : `Choose ${p.name}`} disabled={isMember} onPress={onChoose} testID={`join-${key}`} />
    </Card>
  );
}
