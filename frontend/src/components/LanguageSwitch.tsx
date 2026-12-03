import React, { useEffect, useRef } from "react";
import { View } from "react-native";

import { api } from "@/src/api";
import { LANGS, Lang, useT } from "@/src/i18n";
import { space, useTheme } from "@/src/theme";
import { Chip, T, toast } from "@/src/ui";

/** Once per visit: if this partner already chose a language on their account (maybe on another phone), use it. */
export function useAccountLanguage(saved?: string | null) {
  const { setLang } = useT();
  const done = useRef(false);
  useEffect(() => {
    if (done.current || !saved) return;
    done.current = true;
    if (saved === "en" || saved === "hi" || saved === "hinglish") setLang(saved);
  }, [saved, setLang]);
}

/** English / हिन्दी / Hinglish. The choice is kept on this phone and saved on the partner's account. The title is always shown in all three so it can be found. */
export default function LanguageSwitch() {
  const { colors } = useTheme();
  const { lang, setLang } = useT();
  const pick = async (l: Lang) => {
    setLang(l);
    try { await api("/partner/language", { method: "PUT", body: { language: l } }); } catch (e: any) { toast(e.message, "error"); }
  };
  return (
    <View style={{ gap: space.sm }} testID="partner-language">
      <T v="label" color={colors.muted}>Language · भाषा · Bhasha</T>
      <View style={{ flexDirection: "row", gap: space.sm, flexWrap: "wrap" }}>
        {LANGS.map((l) => <Chip key={l.key} label={l.label} selected={lang === l.key} onPress={() => pick(l.key)} testID={`partner-lang-${l.key}`} />)}
      </View>
    </View>
  );
}
