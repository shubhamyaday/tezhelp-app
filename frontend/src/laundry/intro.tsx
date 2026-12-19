import React, { useState } from "react";
import { Pressable, View } from "react-native";
import Animated, { FadeInRight } from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useT } from "@/src/i18n";
import { Logo } from "@/src/laundry/kit";
import { radius, space, useTheme } from "@/src/theme";
import { Button, Header, Icon, T } from "@/src/ui";

export type IntroStep = { icon: string; title: string; body: string; points?: string[] };

/** The short cards shown before an account is created: what the service is and how it works. A stack: the card on top, the next ones peeking out behind it. */
export function IntroStack({ steps, cta, onDone, onBack, testID }: { steps: IntroStep[]; cta: string; onDone: () => void; onBack?: () => void; testID: string }) {
  const { colors } = useTheme();
  const { t } = useT();
  const insets = useSafeAreaInsets();
  const [i, setI] = useState(0);
  const last = i === steps.length - 1;
  const s = steps[i];
  const behind = Math.min(2, steps.length - 1 - i);
  return (
    <View style={{ flex: 1, backgroundColor: colors.surface }} testID={testID}>
      <Header title="" onBack={onBack} />
      <View style={{ flex: 1, padding: space.xl, paddingBottom: insets.bottom + space.xl, maxWidth: 520, width: "100%", alignSelf: "center", gap: space.lg }}>
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <Logo size={40} />
          {!last ? <Pressable testID={`${testID}-skip`} accessibilityRole="button" onPress={onDone} hitSlop={12}><T weight="bold" color={colors.muted}>{t("Skip")}</T></Pressable> : null}
        </View>

        <View style={{ flex: 1, justifyContent: "center", minHeight: 360 }}>
          <View>
            {Array.from({ length: behind }).map((_, n) => {
              const depth = behind - n;                                    // the furthest card first
              return <View key={depth} style={{ position: "absolute", left: depth * 10, right: depth * 10, top: depth * 12, bottom: -depth * 12, borderRadius: radius.xl, backgroundColor: colors.surfaceSecondary, borderWidth: 1, borderColor: colors.border, opacity: 1 - depth * 0.25 }} />;
            })}
            <Animated.View key={i} entering={FadeInRight.duration(260)} testID={`${testID}-card-${i}`}
              style={{ borderRadius: radius.xl, borderWidth: 1.5, borderColor: colors.border, backgroundColor: colors.surface, padding: space.xl, gap: space.md, minHeight: 320 }}>
              <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
                <View style={{ width: 64, height: 64, borderRadius: 32, backgroundColor: colors.brandTertiary, alignItems: "center", justifyContent: "center" }}>
                  <Icon name={s.icon as any} size={32} color={colors.brandPrimary} />
                </View>
                <T v="caption" weight="bold" color={colors.muted}>{t("Step {n} of {m}", { n: i + 1, m: steps.length })}</T>
              </View>
              <T v="h1">{t(s.title)}</T>
              <T color={colors.muted} style={{ fontSize: 16, lineHeight: 24 }}>{t(s.body)}</T>
              {s.points ? (
                <View style={{ gap: space.sm, marginTop: space.xs }}>
                  {s.points.map((p) => (
                    <View key={p} style={{ flexDirection: "row", gap: space.sm, alignItems: "flex-start" }}>
                      <Icon name="circle-check" size={18} color={colors.success} style={{ marginTop: 2 }} />
                      <T style={{ flex: 1 }}>{t(p)}</T>
                    </View>
                  ))}
                </View>
              ) : null}
            </Animated.View>
          </View>
        </View>

        <View style={{ flexDirection: "row", justifyContent: "center", gap: 8 }} testID={`${testID}-dots`}>
          {steps.map((_, n) => <View key={n} style={{ width: n === i ? 22 : 8, height: 8, borderRadius: 4, backgroundColor: n === i ? colors.brandPrimary : colors.border }} />)}
        </View>
        <View style={{ flexDirection: "row", gap: space.sm }}>
          {i > 0 ? <View style={{ flex: 1 }}><Button variant="light" title={t("Back")} onPress={() => setI(i - 1)} testID={`${testID}-back`} /></View> : null}
          <View style={{ flex: 2 }}><Button title={last ? t(cta) : t("Next")} onPress={() => (last ? onDone() : setI(i + 1))} testID={`${testID}-${last ? "done" : "next"}`} /></View>
        </View>
      </View>
    </View>
  );
}

export const CUSTOMER_INTRO: IntroStep[] = [
  { icon: "shirt", title: "Laundry done at home, near you", body: "TezHelp connects you with a trusted Laundry Pro from your own neighbourhood. You never leave the house.", points: ["Wash and fold, or wash and iron", "Next-day or same-day express", "Free pickup and delivery"] },
  { icon: "scale", title: "Tell us what to wash", body: "Choose the service and a rough weight. A guess is fine: we weigh your clothes at pickup and charge only for the real weight." },
  { icon: "calendar-days", title: "Pick a day and a time", body: "Choose a 2-hour pickup slot, today or up to 15 days ahead. Planning a busy week? Book it in advance.", points: ["Pay from your wallet or by UPI", "Cancel before pickup if plans change"] },
  { icon: "truck", title: "Your Pro picks up and washes", body: "Your Pro collects the clothes, washes, dries and folds them. Follow every step in the app and chat with your Pro if you need to." },
  { icon: "package-check", title: "Fresh clothes at your door", body: "Share the delivery code only when your clothes arrive. Then rate your Pro. Anything wrong? Report it in the app.", points: ["Delivery code keeps your order safe", "Rate every order"] },
];

export const PRO_INTRO: IntroStep[] = [
  { icon: "house", title: "Earn from home", body: "Wash and iron clothes for customers in your own pincode. No shop, no travel far, and you work when you choose.", points: ["Jobs come only from your area", "Go online when you are free"] },
  { icon: "bell", title: "Get a job offer, say yes", body: "When a customer near you books, you get an offer with the weight and what you will earn. Accept the ones that suit you." },
  { icon: "scale", title: "How a job goes", body: "Weigh the clothes at the customer's door and take a photo of the scale, then wash, dry and fold. Deliver on time and enter the customer's delivery code.", points: ["The scale photo at pickup protects you and the customer", "Chat with the customer inside the app"] },
  { icon: "indian-rupee", title: "You earn a fixed share", body: "You get your declared share of every order, and 100% of any tip. Your earnings are paid to your UPI.", points: ["See what you earn before you accept", "Track earnings and payouts in the app"] },
  { icon: "badge-check", title: "Three quick steps to apply", body: "Your details, your address on the map, and your Aadhaar and PAN photos. TezHelp checks them, then approves you to start taking jobs." },
];
