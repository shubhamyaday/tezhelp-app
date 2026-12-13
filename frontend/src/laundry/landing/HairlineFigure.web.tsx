import React, { useEffect, useRef } from "react";
import { View } from "react-native";
import * as hairline from "@lucasmarkes/hairline";

import { useTheme } from "@/src/theme";

/** A Hairline line figure (https://github.com/lucasmarkes/hairline) drawn in the page's own colours. It answers the pointer and rests when the person has asked for reduced motion. */
export function HairlineFigure({ figure = "basket", label }: { figure?: string; label?: string }) {
  const { colors } = useTheme();
  const ref = useRef<any>(null);
  useEffect(() => {
    const el = ref.current as HTMLElement | null;
    const draw = (hairline as any)[figure];
    if (!el || typeof draw !== "function") return;
    el.style.setProperty("--hairline-plate", colors.surface);       // plates are filled, so this must be the colour the figure sits on
    el.style.setProperty("--hairline-hi", colors.onSurface);
    el.style.setProperty("--hairline-edge", colors.onSurface + "B3");
    el.style.setProperty("--hairline-mid", colors.onSurface + "73");
    el.style.setProperty("--hairline-lo", colors.onSurface + "2E");
    el.style.setProperty("--hairline-stroke", "1");
    const f = draw(el, { theme: "light", play: true, intensity: 0.6, label });
    return () => f?.destroy?.();
  }, [figure, label, colors]);
  return <View ref={ref} testID="hairline-figure" style={{ width: "100%" }} />;
}
