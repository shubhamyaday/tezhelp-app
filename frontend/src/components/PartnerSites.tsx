import React from "react";
import { Linking, View } from "react-native";

import { space, useTheme } from "@/src/theme";
import { Button, Card, Icon, Section, T } from "@/src/ui";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const dayText = (d: number[] = []) => (d.length === 7 ? "Every day" : d.length === 6 && !d.includes(6) ? "Mon to Sat" : d.length === 5 && !d.includes(5) && !d.includes(6) ? "Mon to Fri" : d.map((x) => DAYS[x]).join(", "));

/** The office sites a partner is assigned to: where to go, when, who to call, and who else is on the team. */
export default function PartnerSites({ sites }: { sites: any[] | null }) {
  const { colors } = useTheme();
  if (!sites?.length) return null;
  return (
    <Section title={sites.length === 1 ? "My site" : `My sites · ${sites.length}`}>
      {sites.map((s) => (
        <Card key={s.id} style={{ gap: space.sm }} testID={`partner-site-${s.id}`}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: space.sm }}>
            <Icon name="building" size={20} color={colors.brandPrimary} />
            <View style={{ flex: 1 }}>
              <T v="h3">{s.client_name}</T>
              <T v="caption" color={colors.muted}>{s.name} · you are the {s.my_role}</T>
            </View>
          </View>
          <T v="small" weight="bold">{dayText(s.shift?.days)} · {s.shift?.start} to {s.shift?.end}</T>
          <T>{s.address}{s.city ? `, ${s.city}` : ""}</T>
          {s.access_instructions ? <T v="small" color={colors.muted}>How to get in: {s.access_instructions}</T> : null}
          {s.ac_count || s.washrooms ? <T v="caption" color={colors.muted}>{s.washrooms} washrooms · {s.ac_count} ACs{s.area_sqft ? ` · ${s.area_sqft} sq ft` : ""}</T> : null}
          {s.map_url && !s.map_precise ? <T v="caption" color={colors.warning}>No exact map pin for this office. Check the address and call the contact if the map looks wrong.</T> : null}
          <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
            {s.map_url ? <Button small icon="navigation" title="Navigate" onPress={() => Linking.openURL(s.map_url)} testID={`partner-site-nav-${s.id}`} /> : null}
            {s.on_site?.mobile ? <Button small variant="light" icon="phone" title={`Call ${s.on_site.name || "office"}`} onPress={() => Linking.openURL(`tel:+91${s.on_site.mobile}`)} /> : null}
          </View>
          {s.team?.length ? (
            <View style={{ gap: 2 }}>
              <T v="label">Team</T>
              {s.team.map((m: any, i: number) => (
                <T key={i} v="small" color={colors.muted} onPress={m.mobile ? () => Linking.openURL(`tel:+91${m.mobile}`) : undefined}>{m.name} · {m.role}{m.mobile ? ` · ${m.mobile}` : ""}</T>
              ))}
            </View>
          ) : null}
        </Card>
      ))}
    </Section>
  );
}
